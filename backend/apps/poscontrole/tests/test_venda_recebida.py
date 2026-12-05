"""A venda da POS Controle vira pedido pago no StarChef — uma vez só.

Ver `apps/poscontrole/venda_recebida.py`.
"""
from decimal import Decimal

import pytest

from apps.orders.models import Order, OrderItem
from apps.payments.models import CashMovement, CashRegister, Payment
from apps.poscontrole.models import VendaRecebida
from apps.poscontrole.tests.conftest import venda_pos
from apps.poscontrole.venda_recebida import receber_corpo, reprocessar

pytestmark = pytest.mark.django_db
WEBHOOK = VendaRecebida.ORIGEM_WEBHOOK


def _receber(integracao, corpo, origem=WEBHOOK):
    return receber_corpo(integracao, corpo, origem)


def test_venda_vira_pedido_pago_com_itens_e_recebimento(integracao, lanche, refri):
    [registro] = _receber(integracao, [venda_pos()])

    assert registro.situacao == VendaRecebida.SITUACAO_IMPORTADA, registro.erro
    pedido = Order.all_objects.get(pk=registro.pedido_id)
    assert pedido.payment_status == Order.PAYMENT_PAID and pedido.total == Decimal("38.00")
    assert sorted(OrderItem.all_objects.filter(order=pedido).values_list("quantity", flat=True)) == [1, 2]
    assert Payment.all_objects.get(order=pedido).amount == Decimal("38.00")
    assert pedido.metafields["poscontrole_venda"] == "V1"


def test_o_starchef_nao_emite_a_nota_que_a_pos_ja_emitiu(integracao, lanche, refri):
    """A POS Controle emitiu a NFC-e: emitir aqui seria a segunda nota da venda."""
    [registro] = _receber(integracao, [venda_pos()])
    assert Order.all_objects.get(pk=registro.pedido_id).fiscal_by_terminal is True


def test_webhook_e_busca_com_a_mesma_venda_dao_um_pedido_so(integracao, lanche, refri):
    _receber(integracao, [venda_pos()])
    [de_novo] = _receber(integracao, venda_pos(), VendaRecebida.ORIGEM_BUSCA)

    assert de_novo.situacao == VendaRecebida.SITUACAO_IMPORTADA
    assert Order.all_objects.filter(metafields__poscontrole_venda="V1").count() == 1
    assert Payment.all_objects.count() == 1
    assert de_novo.tentativas == 1


def test_importa_sem_caixa_aberto_mesmo_quando_o_restaurante_exige(integracao, restaurant, lanche, refri):
    """O dinheiro foi recebido na maquininha da POS, não numa gaveta daqui.
    Sem `sem_gaveta`, toda venda parava em "É necessário ter um caixa aberto"."""
    assert restaurant.require_open_cash_register is True
    [registro] = _receber(integracao, [venda_pos()])
    assert registro.situacao == VendaRecebida.SITUACAO_IMPORTADA, registro.erro


def test_o_recebimento_nao_entra_na_gaveta_do_operador(integracao, restaurant, manager_user, lanche, refri):
    """O operador da integração com o caixa aberto: a venda da POS somaria ao
    saldo da gaveta dele, e o fechamento acusaria sobra."""
    CashRegister.objects.create(
        account=restaurant.account, restaurant=restaurant, opened_by=manager_user,
        status=CashRegister.STATUS_OPEN, opening_amount="0", expected_amount="0")
    [registro] = _receber(integracao, [venda_pos()])
    assert registro.situacao == VendaRecebida.SITUACAO_IMPORTADA, registro.erro
    assert not CashMovement.all_objects.exists()
    assert "cash_register" not in Payment.all_objects.get().metadata


def test_produto_desconhecido_fica_registrado_e_reprocessa_depois_do_cadastro(integracao, lanche, refri):
    itens = [{"ProductID": "999", "InternalCode": "SUCO", "Quantity": "1"}]
    pagamentos = [{"PaymentTypeID": "1", "PaidAmount": "25.00"}]
    [registro] = _receber(integracao, [venda_pos(itens=itens, pagamentos=pagamentos)])

    assert registro.situacao == VendaRecebida.SITUACAO_ERRO
    assert "SUCO" in registro.erro and not Order.all_objects.exists()

    lanche.internal_code = "SUCO"
    lanche.save(update_fields=["internal_code"])
    registro = reprocessar(registro)
    assert registro.situacao == VendaRecebida.SITUACAO_IMPORTADA, registro.erro
    assert registro.tentativas == 2


def test_preco_diferente_do_starchef_para_com_o_motivo(integracao, lanche, refri):
    """A POS cobrou 30 por um X-Burger que aqui custa 25: entrar com o total
    daqui inventaria um recebimento diferente do que o cliente pagou."""
    venda = venda_pos(itens=[{"InternalCode": "XB1", "Quantity": "1"}],
                      pagamentos=[{"PaymentTypeID": "1", "PaidAmount": "30.00"}])
    [registro] = _receber(integracao, [venda])

    assert registro.situacao == VendaRecebida.SITUACAO_ERRO
    assert "R$ 30.00" in registro.erro and "R$ 25.00" in registro.erro
    assert not Order.all_objects.exists() and not Payment.all_objects.exists()


def test_forma_de_pagamento_sem_mapa_nao_entra(integracao, lanche):
    venda = venda_pos(itens=[{"InternalCode": "XB1", "Quantity": "1"}],
                      pagamentos=[{"PaymentTypeID": "7", "Name": "Vale", "PaidAmount": "25.00"}])
    [registro] = _receber(integracao, [venda])
    assert registro.situacao == VendaRecebida.SITUACAO_ERRO
    assert "Vale" in registro.erro and "7" in registro.erro


def test_cartao_de_debito_pelo_nome_e_tef_na_metadata(integracao, lanche):
    pagamento = {"PaymentTypeID": "3", "Name": "Cartão Débito", "PaidAmount": "25.00",
                 "TEFAutorizacao": "A1B2", "TEFNSUHost": "123456"}
    # `SaleItems` e `SalePaymentType` como objeto solto: é o formato do exemplo da API.
    venda = venda_pos(itens={"InternalCode": "XB1", "Quantity": "1"}, pagamentos=pagamento)
    [registro] = _receber(integracao, venda)

    assert registro.situacao == VendaRecebida.SITUACAO_IMPORTADA, registro.erro
    recebimento = Payment.all_objects.get()
    assert recebimento.card_subtype == Payment.CARD_DEBIT
    assert recebimento.metadata["autorizacao"] == "A1B2" and recebimento.metadata["nsu"] == "123456"


def test_sem_operador_a_venda_espera_com_o_motivo(integracao, lanche):
    integracao.operador = None
    integracao.save(update_fields=["operador"])
    [registro] = _receber(integracao, [venda_pos(itens=[{"InternalCode": "XB1", "Quantity": "1"}],
                                                 pagamentos=[{"PaymentTypeID": "1", "PaidAmount": "25"}])])
    assert registro.situacao == VendaRecebida.SITUACAO_ERRO and "operador" in registro.erro
