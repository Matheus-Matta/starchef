"""Cobrar na maquininha: o card nasce pendente e só o estado CONSULTADO lança dinheiro."""
from decimal import Decimal

import pytest

from apps.orders.models import Order
from apps.payments.models import Payment
from apps.poscontrole import smarttef_cobranca as cobranca
from apps.poscontrole.models import CardSmartTef
from apps.poscontrole.smarttef_status import aplicar


def _cobrar(integracao, pedido, usuario, smarttef, **kwargs):
    return cobranca.cobrar(integracao=integracao, pedido=pedido, usuario=usuario, cliente=smarttef, **kwargs)


def test_cobra_o_que_falta_e_usa_o_id_do_card_como_charge_id(integracao, pedido, manager_user, smarttef):
    card = _cobrar(integracao, pedido, manager_user, smarttef, forma="CREDIT")
    assert card.status == "PDT" and card.valor == pedido.total == Decimal("25.00")
    assert smarttef.criadas[0]["charge_id"] == str(card.pk) and smarttef.criadas[0]["valor"] == Decimal("25.00")


def test_segunda_cobranca_com_a_primeira_na_maquininha_e_conflito(integracao, pedido, manager_user, smarttef):
    """Dois caixas apertando Cobrar no mesmo pedido cobrariam o cliente duas vezes."""
    _cobrar(integracao, pedido, manager_user, smarttef)
    with pytest.raises(cobranca.SmartTefConflito, match="aguardando"):
        _cobrar(integracao, pedido, manager_user, smarttef)
    assert len(smarttef.criadas) == 1


def test_valor_acima_do_que_falta_e_recusado(integracao, pedido, manager_user, smarttef):
    with pytest.raises(cobranca.CobrancaInvalida, match="falta"):
        _cobrar(integracao, pedido, manager_user, smarttef, valor=Decimal("30.00"))


def test_concluida_lanca_o_recebimento_uma_vez_so(integracao, pedido, manager_user, smarttef, cartao):
    """O webhook pode chegar repetido: o mesmo card não vira dois pagamentos."""
    card = _cobrar(integracao, pedido, manager_user, smarttef, forma="CREDIT")
    corpo = smarttef.concluir(card.identificador)
    aplicar(card, corpo, cliente=smarttef)
    aplicar(card, corpo, cliente=smarttef)

    pagamento = Payment.all_objects.get(order=pedido)
    assert pagamento.payment_method_id == cartao.pk and pagamento.card_subtype == "credit"
    assert pagamento.amount == Decimal("25.00") and pagamento.metadata["nsu"] == "123456"
    pedido.refresh_from_db()
    assert pedido.payment_status == Order.PAYMENT_PAID
    card.refresh_from_db()
    assert card.status == "CNC" and card.pagamento_id == pagamento.pk


def test_aviso_forjado_de_concluida_nao_lanca_nada(integracao, pedido, manager_user, smarttef):
    """O corpo diz CNC, a consulta ao Smart TEF diz PDT: vale a consulta."""
    card = _cobrar(integracao, pedido, manager_user, smarttef)
    aplicar(card, {"payment_identifier": card.identificador, "payment_status": "CNC", "payment_value": 25},
            cliente=smarttef)
    assert not Payment.all_objects.filter(order=pedido).exists()
    card.refresh_from_db()
    assert card.status == "PDT"


def test_estorno_feito_na_maquininha_cancela_o_recebimento(integracao, pedido, manager_user, smarttef):
    card = _cobrar(integracao, pedido, manager_user, smarttef, forma="CREDIT")
    aplicar(card, smarttef.concluir(card.identificador), cliente=smarttef)
    cobranca.estornar(card, cliente=smarttef)
    assert smarttef.estornos == [card.identificador]
    aplicar(card, smarttef.concluir(card.identificador, payment_status="EST"), cliente=smarttef)

    card.refresh_from_db()
    assert card.status == "EST" and card.pagamento.status == Payment.STATUS_CANCELLED
    pedido.refresh_from_db()
    assert pedido.payment_status != Order.PAYMENT_PAID


def test_concluida_com_pedido_ja_pago_fica_com_o_motivo(integracao, pedido, manager_user, smarttef, dinheiro):
    from apps.payments.services import register_payment

    card = _cobrar(integracao, pedido, manager_user, smarttef, forma="CREDIT")
    register_payment(order=pedido, user=manager_user, payment_method_id=dinheiro.pk, amount="25.00",
                     sem_gaveta=True)
    aplicar(card, smarttef.concluir(card.identificador), cliente=smarttef)

    card.refresh_from_db()
    assert card.status == "CNC" and card.pagamento_id is None
    assert "já foi pago" in card.motivo and "estorne" in card.motivo


def test_cancelar_so_enquanto_pendente(integracao, pedido, manager_user, smarttef):
    card = _cobrar(integracao, pedido, manager_user, smarttef)
    cobranca.cancelar(card, cliente=smarttef)
    card.refresh_from_db()
    assert card.status == "CAN_ERP" and smarttef.cancelados == [card.identificador]
    with pytest.raises(cobranca.SmartTefConflito):
        cobranca.cancelar(card, cliente=smarttef)


def test_estorno_de_pix_recusado_vira_motivo_legivel(integracao, pedido, manager_user, smarttef):
    card = _cobrar(integracao, pedido, manager_user, smarttef)
    aplicar(card, smarttef.concluir(card.identificador), cliente=smarttef)
    smarttef.recusar_estorno = "Estorno de PIX não suportado"
    with pytest.raises(cobranca.SmartTefRecusou, match="PIX"):
        cobranca.estornar(card, cliente=smarttef)
    assert CardSmartTef.all_objects.get(pk=card.pk).status == "CNC"


def test_consulta_agendada_lanca_sem_conta_no_contexto(integracao, pedido, manager_user, smarttef, monkeypatch):
    """O Celery roda sem tenant: o webhook que não chegou é recuperado por aqui."""
    from apps.core.tenant import get_current_account, tenant_context
    from apps.poscontrole import smarttef_status, tasks

    card = _cobrar(integracao, pedido, manager_user, smarttef, forma="CREDIT")
    smarttef.concluir(card.identificador)
    monkeypatch.setattr(smarttef_status, "ClienteSmartTef", lambda integracao: smarttef)
    with tenant_context(None):
        assert get_current_account() is None
        tasks.consultar_cards_da_maquininha()
    card.refresh_from_db()
    assert card.status == "CNC" and card.pagamento_id is not None
