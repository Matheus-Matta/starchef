"""A venda assinada pelo terminal entra como o caixa a concluiu (`venda_assinada.py`)."""
import base64
import uuid
from decimal import Decimal

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import UserProfile
from apps.accounts.role_catalog import ensure_system_roles
from apps.core.models import AuditLog
from apps.orders.models import Order
from apps.orders.venda_assinada import canonico
from apps.payments.models import PdvTerminal
from apps.promotions.models import Coupon

pytestmark = pytest.mark.django_db
URL = "/api/v1/orders/submit/"
TERMINAL = "8b0c5a3e-0f5d-4d8e-9a51-6f0e2b7c1d11"
CHAVE = Ed25519PrivateKey.generate()


@pytest.fixture
def caixa(account, restaurant, branch):
    user = get_user_model().objects.create_user(username="operador", password="x", email="op@t.com")
    UserProfile.objects.create(account=account, user=user, role=ensure_system_roles(account)["cashier"],
                               restaurant=restaurant, branch=branch)
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {RefreshToken.for_user(user).access_token}",
                       HTTP_X_TERMINAL_ID=TERMINAL)
    return client


def _venda(restaurant, produto, dinheiro, *, total="50.00", desconto="0.00", cupom=None):
    fechar = {"discount": desconto, "service_fee_enabled": False}
    if cupom:
        fechar.update(coupon_code=cupom[0], coupon_cents=cupom[1])
    return {
        "id": str(uuid.uuid4()), "order_type": "counter", "restaurant": str(restaurant.pk), "precos_do_terminal": True,
        "items": [{"id": str(uuid.uuid4()), "product": str(produto.pk), "quantity": 2, "unit_price": "25.00"}],
        "close": fechar, "expected_total": total,
        "payments": [{"id": str(uuid.uuid4()), "payment_method": str(dinheiro.pk), "amount": total,
                      "client_updated_at": "2026-12-06T12:00:00Z"}],
    }


def _assinar(corpo, chave=CHAVE):
    publica = chave.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    corpo["assinatura"] = {"chave": base64.b64encode(publica).decode(),
                           "valor": base64.b64encode(chave.sign(canonico(corpo))).decode()}
    return corpo


def _eventos(nome):
    return AuditLog.all_objects.filter(metadata__event=nome)


def test_desconto_do_caixa_vale_na_venda_assinada_e_a_chave_fica_no_terminal(
    caixa, contexto_tenant, sem_caixa_obrigatorio, restaurant, produto, dinheiro
):
    corpo = _assinar(_venda(restaurant, produto, dinheiro, total="40.00", desconto="10.00"))

    resposta = caixa.post(URL, corpo, format="json")

    assert resposta.status_code == 201, resposta.content
    pedido = Order.all_objects.get(pk=corpo["id"])
    assert (pedido.total, pedido.discount_authorization) == (Decimal("40.00"), Order.AUTHORIZATION_TERMINAL)
    assert PdvTerminal.all_objects.get(installation_id=TERMINAL).public_key == corpo["assinatura"]["chave"]
    assert _eventos("pdv_terminal_key_registered").count() == 1


def test_sem_assinatura_o_desconto_do_caixa_continua_pedindo_aprovacao(
    caixa, contexto_tenant, sem_caixa_obrigatorio, restaurant, produto, dinheiro
):
    corpo = _venda(restaurant, produto, dinheiro, total="40.00", desconto="10.00")

    assert caixa.post(URL, corpo, format="json").status_code == 403


def test_assinatura_que_nao_confere_vale_como_sem_assinatura(
    caixa, contexto_tenant, sem_caixa_obrigatorio, restaurant, produto, dinheiro
):
    corpo = _assinar(_venda(restaurant, produto, dinheiro, total="40.00", desconto="10.00"))
    corpo["close"]["discount"] = "20.00"  # mexido depois de assinado

    assert caixa.post(URL, corpo, format="json").status_code == 403
    assert PdvTerminal.all_objects.get(installation_id=TERMINAL).public_key == ""


def test_cupom_recusado_aqui_vira_desconto_do_mesmo_valor(
    caixa, account, contexto_tenant, sem_caixa_obrigatorio, restaurant, produto, dinheiro
):
    # Valia a partir de R$ 40 quando o caixa aplicou; o gerente subiu para R$ 100 antes de a venda chegar.
    Coupon.objects.create(account=account, code="CEM", discount_kind=Coupon.KIND_AMOUNT,
                          discount_value=Decimal("5.00"), minimum_order_value=Decimal("100.00"))
    corpo = _assinar(_venda(restaurant, produto, dinheiro, total="45.00", cupom=("CEM", "5.00")))

    resposta = caixa.post(URL, corpo, format="json")

    assert resposta.status_code == 201, resposta.content
    pedido = Order.all_objects.get(pk=corpo["id"])
    assert (pedido.total, pedido.discount, pedido.coupon_code) == (Decimal("45.00"), Decimal("5.00"), "")
    assert pedido.payment_status == Order.PAYMENT_PAID
    assert _eventos("order_coupon_from_terminal").get().metadata["codigo"] == "CEM"


def test_total_diferente_e_acertado_no_desconto_e_registrado(
    caixa, contexto_tenant, sem_caixa_obrigatorio, restaurant, produto, dinheiro
):
    corpo = _assinar(_venda(restaurant, produto, dinheiro, total="48.00"))

    resposta = caixa.post(URL, corpo, format="json")

    assert resposta.status_code == 201, resposta.content
    pedido = Order.all_objects.get(pk=corpo["id"])
    assert (pedido.total, pedido.discount, pedido.payment_status) == (Decimal("48.00"), Decimal("2.00"), Order.PAYMENT_PAID)
    registro = _eventos("order_total_from_terminal").get().metadata
    assert (registro["cobrado"], registro["conta"]) == ("48.00", "50.00")


def test_item_que_o_caixa_nao_viu_nao_vira_desconto(
    caixa, manager_user, contexto_tenant, sem_caixa_obrigatorio, restaurant, produto, dinheiro
):
    from apps.orders.services import add_order_item

    # A mesa aberta aqui; o garçom lançou mais um no mesmo pedido, e o caixa cobrou sem ele.
    corpo = _venda(restaurant, produto, dinheiro)
    aberto = {**corpo, "payments": []}
    aberto.pop("expected_total")
    assert caixa.post(URL, aberto, format="json").status_code == 201
    add_order_item(order=Order.all_objects.get(pk=corpo["id"]), product=produto, quantity=1, user=manager_user)

    resposta = caixa.post(URL, _assinar(corpo), format="json")

    assert resposta.status_code == 409, resposta.content
    assert not _eventos("order_total_from_terminal").exists()


def test_item_que_o_caixa_cobrou_e_nao_esta_mais_aqui_nao_vira_troco(
    caixa, contexto_tenant, sem_caixa_obrigatorio, restaurant, produto, dinheiro
):
    from apps.orders.models import OrderItem

    # O caixa cobrou dois itens; lá um deles saiu (cancelado pelo garçom, ou cobrado em outra conta).
    corpo = _venda(restaurant, produto, dinheiro, total="75.00")
    corpo["items"].append({"id": str(uuid.uuid4()), "product": str(produto.pk), "quantity": 1, "unit_price": "25.00"})
    aberto = {**corpo, "payments": []}
    aberto.pop("expected_total")
    assert caixa.post(URL, aberto, format="json").status_code == 201
    OrderItem.all_objects.filter(pk=corpo["items"][1]["id"]).update(status=OrderItem.STATUS_CANCELLED)

    resposta = caixa.post(URL, _assinar(corpo), format="json")

    assert resposta.status_code == 409, resposta.content
    assert not _eventos("order_total_from_terminal").exists()


def test_desconto_liberado_com_a_senha_fica_registrado_como_senha(
    caixa, contexto_tenant, sem_caixa_obrigatorio, restaurant, produto, dinheiro
):
    from django.contrib.auth.hashers import make_password

    restaurant.cash_action_password = make_password("senha-operacao")
    restaurant.save(update_fields=["cash_action_password"])
    corpo = _assinar(_venda(restaurant, produto, dinheiro, total="40.00", desconto="10.00"))
    corpo["cash_password"] = "senha-operacao"  # fora da assinatura, como o desktop manda

    assert caixa.post(URL, corpo, format="json").status_code == 201
    assert Order.all_objects.get(pk=corpo["id"]).discount_authorization == Order.AUTHORIZATION_CASH_PASSWORD
