"""A venda assinada que chega depois do fechamento entra no turno dela (`payments/caixa_do_recebimento.py`)."""
# ruff: noqa: F811  (fixtures importadas de test_venda_assinada: o pytest as injeta pelo nome)
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model

from apps.orders.tests.test_venda_assinada import TERMINAL, URL, _assinar, _eventos, _venda, caixa  # noqa: F401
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


# ── Turno de OUTRO operador, aberto neste mesmo terminal: quem está logado manda a fila ──────────────────────────────

OUTRO_TERMINAL = "0d6f1c2a-7b3e-4c5d-8e9f-a0b1c2d3e4f5"


def _turno_do_outro(account, restaurant, branch, *, contado=None, instalacao=TERMINAL):
    from apps.accounts.models import UserProfile
    from apps.accounts.role_catalog import ensure_system_roles
    from apps.payments.terminals import resolve_terminal

    dono = get_user_model().objects.create_user(username="dono-do-turno", password="x", email="dono@t.com")
    UserProfile.objects.create(account=account, user=dono, role=ensure_system_roles(account)["cashier"],
                               restaurant=restaurant, branch=branch)
    maquina = resolve_terminal(account=account, installation_id=instalacao, restaurant=restaurant)
    turno = open_cash_register(restaurant=restaurant, user=dono, opening_amount=Decimal("100.00"), terminal=maquina)
    if contado is not None:
        close_cash_register(cash_register=turno, user=dono, actual_amount=contado, terminal=maquina)
    turno.refresh_from_db()
    return dono, turno


def test_venda_assinada_de_outro_operador_entra_no_turno_fechado_dele(caixa, contexto_tenant, account, restaurant, branch, produto, dinheiro):
    dono, turno = _turno_do_outro(account, restaurant, branch, contado=Decimal("150.00"))
    assert turno.difference_amount == Decimal("50.00")

    resposta = caixa.post(URL, _assinar(_no_caixa(_venda(restaurant, produto, dinheiro), turno)), format="json")

    assert resposta.status_code == 201, resposta.content
    turno.refresh_from_db()
    assert (turno.expected_amount, turno.difference_amount) == (Decimal("150.00"), Decimal("0.00"))
    venda = CashMovement.all_objects.get(cash_register=turno, movement_type=CashMovement.TYPE_SALE)
    assert venda.operator_id == dono.pk, "o movimento é do dono do turno"
    evento = _eventos("late_sale_sent_by_other_operator").get()
    assert evento.metadata["owner"] == str(dono.pk)
    assert not CashRegister.all_objects.filter(opened_by__username="operador").exists(), "nenhum turno do operador logado foi usado"


def test_venda_assinada_de_outro_operador_entra_no_turno_dele_ainda_aberto(caixa, contexto_tenant, account, restaurant, branch, produto, dinheiro):
    # o fechamento dele ainda está na fila do PDV: lá o turno continua aberto
    dono, turno = _turno_do_outro(account, restaurant, branch)

    resposta = caixa.post(URL, _assinar(_no_caixa(_venda(restaurant, produto, dinheiro), turno)), format="json")

    assert resposta.status_code == 201, resposta.content
    assert CashMovement.all_objects.get(cash_register=turno, movement_type=CashMovement.TYPE_SALE).operator_id == dono.pk


def test_sem_assinatura_o_turno_de_outro_operador_continua_recusando(caixa, contexto_tenant, account, restaurant, branch, produto, dinheiro):
    _dono, turno = _turno_do_outro(account, restaurant, branch, contado=Decimal("100.00"))

    resposta = caixa.post(URL, _no_caixa(_venda(restaurant, produto, dinheiro), turno), format="json")

    assert resposta.status_code == 400
    assert "não está mais aberta" in resposta.content.decode()
    assert not CashMovement.all_objects.filter(cash_register=turno, movement_type=CashMovement.TYPE_SALE).exists()


def test_turno_de_outro_operador_em_outro_terminal_continua_recusando(caixa, contexto_tenant, account, restaurant, branch, produto, dinheiro):
    # a assinatura é desta máquina: não leva venda para a gaveta de outra
    _dono, turno = _turno_do_outro(account, restaurant, branch, contado=Decimal("100.00"), instalacao=OUTRO_TERMINAL)

    resposta = caixa.post(URL, _assinar(_no_caixa(_venda(restaurant, produto, dinheiro), turno)), format="json")

    assert resposta.status_code == 400
    assert "não está mais aberta" in resposta.content.decode()
    assert not CashMovement.all_objects.filter(cash_register=turno, movement_type=CashMovement.TYPE_SALE).exists()
