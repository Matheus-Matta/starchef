"""Prazos da nota de entrada, ciência vencida (596), avisos e consumo da SEFAZ."""
import datetime
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest
from django.utils import timezone

from apps.inbound_nfe.models import DFeSyncState, InboundNFe, InboundNFeSettings, NFeEvent, NFeManifestation
from apps.inbound_nfe.services.dados_do_xml import ler_dados_fiscais
from apps.inbound_nfe.services.event_processor import apply_pending_events
from apps.inbound_nfe.services.manifestation import fetch_full_xml
from apps.inbound_nfe.services.prazos import prazo_obrigatorio, prazos_da_nota
from apps.inbound_nfe.tests.manifestacao_de_teste import erro, ha, resposta
from apps.inbound_nfe.tests.notas_de_teste import LOJA, chave, nota
from apps.notifications.models import Notification

pytestmark = pytest.mark.django_db

CLIENTE = "apps.inbound_nfe.services.sefaz_client.NFeDistribuicaoClient.fetch_by_access_key"


def test_ciencia_vencida_nao_vai_para_a_sefaz_e_a_nota_segue_pendente(api_client, criar, sefaz):
    nf = criar(dias=14)
    resp = api_client.post(f"/api/v1/inbound-nfe/{nf.pk}/register-science/")
    assert resp.status_code == 409 and erro(resp)["code"] == "science_deadline_expired"
    sefaz.enviar.assert_not_called()
    detalhe = api_client.get(f"/api/v1/inbound-nfe/{nf.pk}/").json()
    assert (detalhe["science_status"], detalhe["manifestation_situation"]) == ("deadline_expired", "pending")


def test_596_da_sefaz_encerra_as_tentativas_de_ciencia(api_client, criar, sefaz):
    """Só com a data de emissão o prazo é estimado: a primeira tentativa vai."""
    nf = criar(dias=14, exata=False)
    sefaz.enviar.return_value = resposta("596", "Rejeicao: prazo")
    for _ in range(2):
        resp = api_client.post(f"/api/v1/inbound-nfe/{nf.pk}/register-science/")
        assert erro(resp)["code"] == "science_deadline_expired"
    assert sefaz.enviar.call_count == 1
    nf.refresh_from_db()
    assert nf.manifestation_status == InboundNFe.MANIFEST_NONE
    assert NFeManifestation.all_objects.get(invoice=nf).sefaz_event_status == "596"


def test_656_suspende_a_busca_por_chave_e_a_sincronizacao(criar):
    nf = criar()
    estado = DFeSyncState.all_objects.create(account=nf.account, restaurant=nf.restaurant, cnpj=LOJA)
    negado = MagicMock(cstat="656", reason="Consumo indevido", documents=[], dh_resp=None)
    with patch(CLIENTE, return_value=negado) as consultar:
        assert fetch_full_xml(nf) is False
        assert fetch_full_xml(nf) is False
    consultar.assert_called_once()
    estado.refresh_from_db()
    assert estado.next_allowed_at > timezone.now() + datetime.timedelta(minutes=55)


def test_opcoes_da_unidade_e_ciencia_automatica_so_quando_ligada(api_client, criar):
    from apps.inbound_nfe.tasks_manifestacao import dar_ciencia_se_a_loja_quiser

    nf = criar(dias=1)
    with patch("apps.inbound_nfe.tasks_manifestacao.registrar_ciencia_task.delay") as enfileirar:
        dar_ciencia_se_a_loja_quiser(nf)
        enfileirar.assert_not_called()
        assert api_client.get("/api/v1/inbound-nfe/settings/").json()["auto_science"] is False
        resp = api_client.put("/api/v1/inbound-nfe/settings/", {"auto_science": True}, format="json")
        assert resp.status_code == 200, resp.content
        dar_ciencia_se_a_loja_quiser(nf)
        enfileirar.assert_called_once_with(str(nf.pk))
    assert InboundNFeSettings.all_objects.count() == 1


def test_aviso_diario_so_do_que_esta_para_vencer(criar, manager_user):
    from apps.inbound_nfe.tasks_manifestacao import avisar_prazos_de_manifestacao

    criar(dias=8)
    criar(dias=30, access_key=chave(2))
    criar(dias=85, access_key=chave(3))
    criar(dias=85, access_key=chave(4), manifestation_status=InboundNFe.MANIFEST_CONFIRMED)
    avisar_prazos_de_manifestacao()
    aviso = Notification.all_objects.get(recipient=manager_user)
    assert aviso.body.startswith("1 nota(s) com o prazo de ciência") and "1 nota(s) com o prazo de confirmação" in aviso.body


def test_prazo_conta_do_protocolo_e_nao_da_emissao(criar):
    nf = criar(dias=5.5, issue_date=ha(20))
    prazos = prazos_da_nota(nf)
    assert not prazos["estimated"] and prazos["science"]["days_left"] == 4


def test_prazo_legal_menor_e_parcelas_do_xml(criar):
    cobranca = "<cobr><dup><nDup>001</nDup><dVenc>2027-01-15</dVenc><vDup>2283.28</vDup></dup></cobr>"
    dados = ler_dados_fiscais(nota(cobranca=cobranca))
    assert dados.duplicatas == [{"number": "001", "due_date": "2027-01-15", "amount": "2283.28"}]
    assert prazo_obrigatorio(criar(total_invoice=Decimal("600")), dados) is None
    alta = criar(dias=14.5, access_key=chave(2), total_invoice=Decimal("100000.01"))
    regra = prazo_obrigatorio(alta, dados)
    assert regra["events"]["confirm"]["days_left"] == 5  # 20 dias dentro do RJ, 14 já passados


@pytest.mark.parametrize("cstat, situacao", [("135", "CANCELLED"), ("573", "AUTHORIZED")])
def test_cancelamento_que_chegou_antes_da_nota_e_aplicado(criar, cstat, situacao):
    """A SEFAZ entrega o evento antes do resumo; isso estourava AttributeError."""
    nf = criar(fiscal_status="AUTHORIZED")
    evento = NFeEvent.all_objects.create(
        account=nf.account, restaurant=nf.restaurant, access_key=nf.access_key, event_code=NFeEvent.EVENT_CANCEL,
        event_datetime=ha(1), sefaz_cstat=cstat, sefaz_reason="Erro no pedido", xml="<x/>")
    apply_pending_events(nf)
    nf.refresh_from_db()
    evento.refresh_from_db()
    assert (nf.fiscal_status, evento.nfe_id) == (situacao, nf.pk)
