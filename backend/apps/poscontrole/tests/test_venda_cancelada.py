"""Venda cancelada na POS Controle (`GET /canceledSales`): o pedido daqui
cancela e estorna, e a venda nunca mais é importada."""
from decimal import Decimal

import pytest

from apps.orders.models import Order
from apps.payments.models import Payment
from apps.poscontrole.busca import buscar_vendas
from apps.poscontrole.models import VendaRecebida
from apps.poscontrole.tests.conftest import ClienteFalso, venda_pos
from apps.poscontrole.venda_recebida import receber_corpo, reprocessar

pytestmark = pytest.mark.django_db
CANCELADA = VendaRecebida.SITUACAO_CANCELADA


def test_importada_e_depois_cancelada_na_pos_estorna_o_pedido(integracao, lanche, refri):
    """Sem isso, a venda desfeita na POS seguia como faturamento no StarChef."""
    [registro] = receber_corpo(integracao, [venda_pos("C1")], VendaRecebida.ORIGEM_WEBHOOK)
    buscar_vendas(integracao, cliente=ClienteFalso().com_canceladas(venda_pos("C1")))

    registro.refresh_from_db()
    pedido = Order.all_objects.get(pk=registro.pedido_id)
    assert registro.situacao == CANCELADA
    assert (pedido.status, pedido.payment_status) == (Order.STATUS_CANCELLED, Order.PAYMENT_REFUNDED)
    assert set(Payment.all_objects.filter(order=pedido).values_list("status", flat=True)) == {Payment.STATUS_REFUNDED}


def test_cancelada_antes_de_importar_nunca_vira_pedido(integracao, lanche, refri):
    """A mesma rodada traz a venda em /sales e em /canceledSales: ela não pode
    nascer paga para morrer em seguida (e o estoque baixar e voltar)."""
    cliente = ClienteFalso(vendas=[venda_pos("C2")]).com_canceladas(venda_pos("C2"))
    resumo = buscar_vendas(integracao, cliente=cliente)

    assert resumo["importadas"] == 0 and resumo["canceladas"] == 1
    assert VendaRecebida.all_objects.get(venda_id="C2").situacao == CANCELADA
    assert not Order.all_objects.exists()
    # E chegar de novo depois, pelo webhook, também não importa.
    [registro] = receber_corpo(integracao, [venda_pos("C2")], VendaRecebida.ORIGEM_WEBHOOK)
    assert registro.situacao == CANCELADA and not Order.all_objects.exists()


def test_venda_com_erro_cancelada_sai_da_fila_de_erros(integracao, lanche):
    venda = venda_pos("C3", itens=[{"InternalCode": "NAO-EXISTE", "Quantity": "1"}])
    [registro] = receber_corpo(integracao, [venda], VendaRecebida.ORIGEM_WEBHOOK)
    assert registro.situacao == VendaRecebida.SITUACAO_ERRO

    buscar_vendas(integracao, cliente=ClienteFalso().com_canceladas(venda))
    registro.refresh_from_db()
    assert registro.situacao == CANCELADA and registro.erro == ""
    assert reprocessar(registro).situacao == CANCELADA  # e o Reprocessar não a ressuscita


def test_cancelamento_repetido_nao_estorna_duas_vezes(integracao, lanche, refri):
    receber_corpo(integracao, [venda_pos("C4")], VendaRecebida.ORIGEM_WEBHOOK)
    cliente = ClienteFalso().com_canceladas(venda_pos("C4"))
    buscar_vendas(integracao, cliente=cliente)
    resumo = buscar_vendas(integracao, cliente=cliente)

    assert resumo["canceladas"] == 0
    assert Payment.all_objects.filter(status=Payment.STATUS_REFUNDED).count() == 1
    assert Order.all_objects.get().total == Decimal("38.00")
