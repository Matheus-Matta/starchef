"""O preço cobrado no terminal vale para a venda paga e assinada lá (`preco_do_terminal.py`)."""
import base64
import uuid
from decimal import Decimal

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from apps.core.models import AuditLog
from apps.orders.models import Order, OrderItem
from apps.orders.venda_assinada import canonico

pytestmark = pytest.mark.django_db
URL = "/api/v1/orders/submit/"
CHAVE = Ed25519PrivateKey.generate()


@pytest.fixture(autouse=True)
def com_terminal(api_client):
    api_client.credentials(HTTP_AUTHORIZATION=api_client._credentials["HTTP_AUTHORIZATION"],
                           HTTP_X_TERMINAL_ID="5d3c1b2a-0f5d-4d8e-9a51-6f0e2b7c1d22")


def _assinar(corpo):
    publica = CHAVE.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    corpo["assinatura"] = {"chave": base64.b64encode(publica).decode(),
                           "valor": base64.b64encode(CHAVE.sign(canonico(corpo))).decode()}
    return corpo


def _venda(restaurant, produto, dinheiro, *, preco, total, quantidade=2, marca=True, pagar=True, assinar=True):
    corpo = {
        "id": str(uuid.uuid4()), "order_type": "counter", "restaurant": str(restaurant.pk),
        "items": [{"id": str(uuid.uuid4()), "product": str(produto.pk), "quantity": quantidade, "unit_price": preco}],
        "close": {"discount": "0.00", "service_fee_enabled": False},
        "expected_total": total,
        "payments": [{"id": str(uuid.uuid4()), "payment_method": str(dinheiro.pk), "amount": total,
                      "client_updated_at": "2026-12-06T12:00:00Z"}] if pagar else [],
    }
    if marca:
        corpo["precos_do_terminal"] = True
    return _assinar(corpo) if assinar else corpo


def test_preco_mudou_no_caminho_a_venda_entra_com_o_preco_cobrado_e_fica_registrado(
    api_client, contexto_tenant, sem_caixa_obrigatorio, restaurant, produto, dinheiro
):
    # Cadastro agora: R$ 25,00. O terminal vendeu a R$ 22,00 antes do reajuste.
    corpo = _venda(restaurant, produto, dinheiro, preco="22.00", total="44.00")

    resposta = api_client.post(URL, corpo, format="json")

    assert resposta.status_code == 201, resposta.content
    pedido = Order.all_objects.get(pk=corpo["id"])
    assert (pedido.total, pedido.payment_status) == (Decimal("44.00"), Order.PAYMENT_PAID)
    item = OrderItem.all_objects.get(order=pedido)
    assert (item.unit_price, item.total_price) == (Decimal("22.00"), Decimal("44.00"))
    assert item.metafields["preco_do_terminal"] == {"cobrado": "22.00", "cadastro": "25.00"}
    registro = AuditLog.all_objects.filter(metadata__event="order_price_from_terminal").get()
    assert registro.metadata["itens"][0]["cadastro"] == "25.00"


def test_mais_caro_no_terminal_tambem_vale(api_client, contexto_tenant, sem_caixa_obrigatorio, restaurant, produto, dinheiro):
    corpo = _venda(restaurant, produto, dinheiro, preco="27.50", total="55.00")

    assert api_client.post(URL, corpo, format="json").status_code == 201
    assert Order.all_objects.get(pk=corpo["id"]).total == Decimal("55.00")


def test_preco_igual_nao_marca_nada(api_client, contexto_tenant, sem_caixa_obrigatorio, restaurant, produto, dinheiro):
    corpo = _venda(restaurant, produto, dinheiro, preco="25.00", total="50.00")

    assert api_client.post(URL, corpo, format="json").status_code == 201
    assert "preco_do_terminal" not in (OrderItem.all_objects.get(order_id=corpo["id"]).metafields or {})
    assert not AuditLog.all_objects.filter(metadata__event="order_price_from_terminal").exists()


def test_sem_a_marca_ou_sem_pagamento_vale_o_cadastro(
    api_client, contexto_tenant, sem_caixa_obrigatorio, restaurant, produto, dinheiro
):
    # Cliente antigo (sem a marca, sem assinatura): o total que não bate continua recusado.
    antigo = _venda(restaurant, produto, dinheiro, preco="22.00", total="44.00", marca=False, assinar=False)
    assert api_client.post(URL, antigo, format="json").status_code == 409
    # Com a marca mas SEM assinatura: o preço do corpo não vale (senão qualquer cliente da API escolheria o preço).
    forjado = _venda(restaurant, produto, dinheiro, preco="0.01", total="0.02", assinar=False)
    assert api_client.post(URL, forjado, format="json").status_code == 409
    assert not OrderItem.all_objects.filter(order_id=forjado["id"]).exists()
    # Pedido aberto (sem recebimento): o preço é o do cadastro, não o que veio no corpo.
    aberto = _venda(restaurant, produto, dinheiro, preco="1.00", total="50.00", pagar=False, assinar=False)
    aberto.pop("expected_total")
    _assinar(aberto)
    assert api_client.post(URL, aberto, format="json").status_code == 201, "pedido aberto entra"
    assert OrderItem.all_objects.get(order_id=aberto["id"]).unit_price == Decimal("25.00")
