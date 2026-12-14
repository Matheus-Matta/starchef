"""A venda assinada que chega depois do fechamento entra no turno dela (`payments/caixa_do_recebimento.py`)."""
# ruff: noqa: F811  (fixtures importadas de test_venda_assinada: o pytest as injeta pelo nome)
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model

from apps.orders.tests.test_venda_assinada import URL, _assinar, _eventos, _venda, caixa  # noqa: F401
from apps.payments.models import CashMovement, CashRegister
from apps.payments.services import close_cash_register, open_cash_register

pytestmark = pytest.mark.django_db


def _turno_fechado(restaurant, contado):
    operador = get_user_model().objects.get(username="operador")
    turno = open_cash_register(restaurant=restaurant, user=operador, opening_amount=Decimal("100.00"))
    close_cash_register(cash_register=turno, user=operador, actual_amount=contado)
    turno.refresh_from_db()
    return turno


def _no_caixa(corpo, turno):
    for pagamento in corpo["payments"]:
        pagamento["cash_register"] = str(turno.pk)
    return corpo


def test_venda_assinada_entra_no_turno_fechado_e_refaz_o_esperado(caixa, contexto_tenant, restaurant, produto, dinheiro):
    # a gaveta tinha os R$ 50,00 da venda quando foi contada: fechou "sobrando"
    turno = _turno_fechado(restaurant, Decimal("150.00"))
    assert (turno.expected_amount, turno.difference_amount) == (Decimal("100.00"), Decimal("50.00"))

    resposta = caixa.post(URL, _assinar(_no_caixa(_venda(restaurant, produto, dinheiro), turno)), format="json")

    assert resposta.status_code == 201, resposta.content
    turno.refresh_from_db()
    assert (turno.expected_amount, turno.actual_amount, turno.difference_amount) == (
        Decimal("150.00"), Decimal("150.00"), Decimal("0.00"))
    assert CashMovement.all_objects.filter(cash_register=turno, movement_type=CashMovement.TYPE_SALE).count() == 1
    assert _eventos("late_sale_on_closed_register").count() == 1
    assert not CashRegister.all_objects.filter(status=CashRegister.STATUS_OPEN).exists(), "nenhum turno aberto foi usado"


def test_sem_assinatura_o_turno_fechado_continua_recusando(caixa, contexto_tenant, restaurant, produto, dinheiro):
    turno = _turno_fechado(restaurant, Decimal("100.00"))

    resposta = caixa.post(URL, _no_caixa(_venda(restaurant, produto, dinheiro), turno), format="json")

    assert resposta.status_code == 400
    assert "não está mais aberta" in str(resposta.content.decode())
    turno.refresh_from_db()
    assert turno.expected_amount == Decimal("100.00")
