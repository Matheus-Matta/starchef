"""O pagamento só emite a NFC-e quando o restaurante está no modo "sempre".

`Restaurant.nfce_emission_mode` (`apps/restaurants/emissao_da_nota.py`):
"ao confirmar a impressão" deixa a emissão para o "sim" do PDV, e "nunca" não
emite nada sozinho. O defeito que estes testes impedem é a loja escolher não
emitir no pagamento e a nota sair mesmo assim — pelo sinal ou pela varredura.
"""
import uuid
from decimal import Decimal

import pytest

from apps.invoices.models import FiscalConfig, Invoice
from apps.invoices.tests.test_auto_issue_on_payment import _AutoIssueProvider
from apps.menu.models import Product
from apps.orders.models import Order
from apps.orders.services import add_order_item, create_order
from apps.payments.models import PaymentMethod
from apps.payments.services import register_payment
from apps.printers.models import PrintJob, Printer
from apps.restaurants.emissao_da_nota import AO_IMPRIMIR, NUNCA, SEMPRE

pytestmark = pytest.mark.django_db


def _loja(account, restaurant, branch, user, modo):
    restaurant.require_open_cash_register = False
    restaurant.nfce_emission_mode = modo
    restaurant.save(update_fields=["require_open_cash_register", "nfce_emission_mode"])
    account.enabled_modules = ["financeiro"]
    account.save(update_fields=["enabled_modules"])
    FiscalConfig.objects.create(
        account=account, restaurant=restaurant, branch=branch, provider=_AutoIssueProvider.name,
        cnpj="11222333000181", uf="SP", environment=FiscalConfig.ENV_HOMOLOGATION,
        series=1, next_number=1,
    )
    Printer.objects.create(account=account, restaurant=restaurant, branch=branch, name="Caixa",
                           auto_print=True, created_by=user, updated_by=user)


def _pedido_pago(account, restaurant, branch, user, capture):
    produto = Product.objects.create(
        account=account, restaurant=restaurant, branch=branch, name="X-Burger",
        internal_code=f"P{uuid.uuid4().hex[:6]}", sale_price=Decimal("25.00"),
    )
    # `all_objects`: fora do contexto da conta `objects` não acha nada, e a
    # emissão em lote monta vários pedidos na mesma filial.
    forma, _ = PaymentMethod.all_objects.get_or_create(
        account=account, restaurant=restaurant, branch=branch, name="Dinheiro",
        defaults={"method_type": PaymentMethod.TYPE_CASH, "created_by": user, "updated_by": user},
    )
    pedido = create_order(restaurant=restaurant, branch=branch, order_type=Order.TYPE_COUNTER, user=user)
    add_order_item(order=pedido, product=produto, quantity=1, user=user)
    pedido.refresh_from_db()
    with capture(execute=True):
        register_payment(order=pedido, user=user, payment_method_id=forma.id, amount=pedido.total)
    return pedido


@pytest.mark.parametrize("modo", [AO_IMPRIMIR, NUNCA])
def test_pagamento_nao_emite_a_nota_fora_do_modo_sempre_mas_o_recibo_sai(
    django_capture_on_commit_callbacks, account, restaurant, branch, manager_user, modo
):
    """A loja que não emite no pagamento não pode ver a nota nascer sozinha."""
    _loja(account, restaurant, branch, manager_user, modo)

    pedido = _pedido_pago(account, restaurant, branch, manager_user, django_capture_on_commit_callbacks)

    assert not Invoice.all_objects.filter(order=pedido).exists()
    tipos = [job.job_type for job in PrintJob.all_objects.filter(order=pedido)]
    assert tipos == [PrintJob.TYPE_RECEIPT]


def test_modo_sempre_e_o_padrao_e_continua_emitindo_no_pagamento(
    django_capture_on_commit_callbacks, account, restaurant, branch, manager_user
):
    """Nenhuma loja pode parar de emitir no dia do deploy."""
    assert restaurant.nfce_emission_mode == SEMPRE
    _loja(account, restaurant, branch, manager_user, SEMPRE)

    pedido = _pedido_pago(account, restaurant, branch, manager_user, django_capture_on_commit_callbacks)

    assert Invoice.all_objects.get(order=pedido).status == Invoice.STATUS_ISSUED


def test_no_modo_ao_imprimir_o_sim_do_pdv_emite_pela_rota_da_nota(
    django_capture_on_commit_callbacks, admin_client, account, restaurant, branch, manager_user
):
    """O modo só vale para o automático: o "sim" do PDV chama `/invoices/emit/`."""
    _loja(account, restaurant, branch, manager_user, AO_IMPRIMIR)
    pedido = _pedido_pago(account, restaurant, branch, manager_user, django_capture_on_commit_callbacks)

    resposta = admin_client.post("/api/v1/invoices/emit/", {"order": str(pedido.pk)}, format="json")

    assert resposta.status_code == 201, resposta.data
    assert Invoice.all_objects.get(order=pedido).status == Invoice.STATUS_ISSUED


def test_varredura_da_loja_pula_o_restaurante_que_nao_emite_no_pagamento(
    settings, monkeypatch, account, restaurant, branch, manager_user
):
    """Sem o filtro, a loja emitia sozinha a venda que o operador recusou."""
    from apps.invoices.emissao_da_loja import emitir_pagos_sem_nota

    settings.SYNC_ENABLED = True
    settings.SYNC_NODE_TYPE = "local"
    restaurant.nfce_emission_mode = AO_IMPRIMIR
    restaurant.save(update_fields=["nfce_emission_mode"])
    FiscalConfig.objects.create(account=account, restaurant=restaurant, branch=branch,
                                provider=FiscalConfig.PROVIDER_ACBRLIB, cnpj="11222333000181")
    pedido = create_order(restaurant=restaurant, branch=branch, order_type=Order.TYPE_COUNTER,
                          user=manager_user)
    Order.all_objects.filter(pk=pedido.pk).update(status=Order.STATUS_PAID)
    monkeypatch.setattr("apps.invoices.pedido_completo.motivo_do_pedido_incompleto", lambda _p: None)
    emitidos = []
    monkeypatch.setattr("apps.invoices.services.issue_invoice_for_paid_order",
                        lambda pedido, **_k: emitidos.append(pedido.pk) or object())

    assert emitir_pagos_sem_nota() == 0
    assert emitidos == []
