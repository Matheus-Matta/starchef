"""Resposta atrasada, aviso estranho e Smart TEF fora do ar."""
import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.payments.models import Payment
from apps.poscontrole import smarttef_cobranca as cobranca
from apps.poscontrole import tasks
from apps.poscontrole.smarttef_cliente import SmartTefErro
from apps.poscontrole.smarttef_status import aplicar


@pytest.fixture
def card(integracao, pedido, manager_user, smarttef):
    return cobranca.cobrar(integracao=integracao, pedido=pedido, usuario=manager_user, cliente=smarttef,
                           forma="CREDIT")


def test_consulta_atrasada_nao_reabre_a_cobranca_paga(card, smarttef):
    """A consulta feita antes da aprovação e gravada depois dela voltava o card para "aguardando"."""
    aplicar(card, smarttef.concluir(card.identificador), cliente=smarttef)
    smarttef.estados[card.identificador] = {"payment_status": "PROC_PAG"}
    assert aplicar(card, cliente=smarttef).status == "CNC"


def test_conclusao_atrasada_nao_desfaz_o_estorno(card, smarttef):
    aplicar(card, smarttef.concluir(card.identificador), cliente=smarttef)
    aplicar(card, smarttef.concluir(card.identificador, payment_status="EST"), cliente=smarttef)
    smarttef.concluir(card.identificador)
    card = aplicar(card, cliente=smarttef)
    assert card.status == "EST" and card.pagamento.status == Payment.STATUS_CANCELLED


def test_authorization_com_acento_e_404_e_nao_500(integracao):
    url = reverse("smarttef-webhook", kwargs={"segredo": integracao.smarttef_segredo})
    resposta = APIClient().post(url, {}, format="json", HTTP_AUTHORIZATION="Bearer ação")
    assert resposta.status_code == 404


def test_smart_tef_fora_do_ar_nao_espera_card_por_card(integracao, restaurant, account, monkeypatch, card):
    """20s de espera por card: 15 cards parados tomavam os 5 minutos da rodada, e as outras lojas ficavam sem consulta."""
    from apps.poscontrole.models import CardSmartTef

    CardSmartTef.objects.create(account=account, restaurant=restaurant, integracao=integracao,
                                tipo=CardSmartTef.TIPO_IMPRESSAO, identificador="I-1", status="PDT")
    tentados = []

    def caiu(card):
        tentados.append(card.pk)
        raise SmartTefErro("Sem resposta do Smart TEF")

    monkeypatch.setattr("apps.poscontrole.smarttef_status.aplicar", caiu)
    tasks.consultar_cards_da_maquininha()
    assert len(tentados) == 1


def test_card_que_o_smart_tef_nao_conhece_nao_para_os_outros(integracao, restaurant, account, monkeypatch, card):
    from apps.poscontrole.models import CardSmartTef

    CardSmartTef.objects.create(account=account, restaurant=restaurant, integracao=integracao,
                                tipo=CardSmartTef.TIPO_IMPRESSAO, identificador="I-1", status="PDT")
    tentados = []

    def desconhecido(card):
        tentados.append(card.pk)
        raise SmartTefErro("payment order not found", http=400)

    monkeypatch.setattr("apps.poscontrole.smarttef_status.aplicar", desconhecido)
    tasks.consultar_cards_da_maquininha()
    assert len(tentados) == 2


def test_estorno_parcial_de_cobranca_paga_atualiza_o_card(card, smarttef):
    aplicar(card, smarttef.concluir(card.identificador), cliente=smarttef)
    smarttef.concluir(card.identificador, payment_status="PARTIAL_EST")
    assert aplicar(card, cliente=smarttef).status == "PARTIAL_EST"
