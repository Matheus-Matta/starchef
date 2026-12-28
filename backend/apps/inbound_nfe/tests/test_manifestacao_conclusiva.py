"""A manifestação conclusiva: confirmar, corrigir e o que a SEFAZ responde."""
import pytest
from django.utils import timezone

from apps.inbound_nfe.models import InboundNFe, NFeEvent, NFeIssue, NFeManifestation
from apps.inbound_nfe.tests.manifestacao_de_teste import erro, ha, manifestar, resposta

pytestmark = pytest.mark.django_db


def test_confirmar_exige_dizer_que_recebeu_a_mercadoria(api_client, criar, sefaz):
    resp = manifestar(api_client, criar(), event="confirm")
    assert resp.status_code == 400 and erro(resp)["code"] == "receipt_not_confirmed"
    sefaz.enviar.assert_not_called()


def test_confirmar_grava_protocolo_e_busca_o_xml(api_client, criar, sefaz):
    nf = criar()
    resp = manifestar(api_client, nf, event="confirm", goods_received=True)
    assert resp.status_code == 200, resp.content
    nf.refresh_from_db()
    assert nf.manifestation_status == InboundNFe.MANIFEST_CONFIRMED
    registro = NFeManifestation.all_objects.get(invoice=nf)
    assert (registro.event_code, registro.protocol) == ("210200", "891260000000001")
    assert sefaz.enviar.call_args.kwargs["environment"] == "production"
    sefaz.buscar.assert_called_once()


def test_136_espera_o_vinculo_em_vez_de_pedir_o_xml_na_hora(api_client, criar, sefaz):
    sefaz.enviar.return_value = resposta("136")
    assert manifestar(api_client, criar(), event="confirm", goods_received=True).status_code == 200
    sefaz.buscar.assert_not_called()
    sefaz.enfileirar.assert_called_once()


def test_lote_processado_com_evento_recusado_nao_e_sucesso(api_client, criar, sefaz):
    nf = criar()
    sefaz.enviar.return_value = resposta("596")
    resp = manifestar(api_client, nf, event="confirm", goods_received=True)
    assert resp.status_code == 409 and erro(resp)["code"] == "conclusive_deadline_expired"
    nf.refresh_from_db()
    assert nf.manifestation_status == InboundNFe.MANIFEST_NONE


def test_passados_90_dias_nao_envia_e_a_confirmacao_e_presumida(api_client, criar, sefaz):
    nf = criar(dias=91)
    assert erro(manifestar(api_client, nf, event="confirm", goods_received=True))["code"] == "conclusive_deadline_expired"
    sefaz.enviar.assert_not_called()
    detalhe = api_client.get(f"/api/v1/inbound-nfe/{nf.pk}/").json()
    assert detalhe["manifestation_situation"] == "confirmed_by_deadline"
    assert detalhe["fiscal_details"]["fiscal_period_review"] is True
    assert not NFeManifestation.all_objects.filter(invoice=nf).exists()  # nada de protocolo inventado


def test_correcao_usa_a_sequencia_seguinte_e_para_na_segunda(api_client, criar, sefaz):
    nf = criar()
    voltas = [("confirm", 1), ("unknown", 1), ("confirm", 2), ("unknown", 2)]
    for evento, sequencia in voltas:
        assert manifestar(api_client, nf, event=evento, goods_received=True).status_code == 200
        assert sefaz.enviar.call_args.kwargs["seq"] == sequencia
    assert erro(manifestar(api_client, nf, event="confirm", goods_received=True))["code"] == "too_many_events"


def test_correcao_so_ate_30_dias_da_primeira_mesmo_feita_no_portal(api_client, criar, sefaz):
    nf = criar(dias=60)
    NFeEvent.all_objects.create(account=nf.account, restaurant=nf.restaurant, access_key=nf.access_key,
                                event_code="210200", event_datetime=ha(31), sefaz_cstat="135", xml="<x/>")
    assert erro(manifestar(api_client, nf, event="unknown"))["code"] == "rectification_expired"


def test_operacao_nao_realizada_pede_motivo(api_client, criar):
    assert erro(manifestar(api_client, criar(), event="not_performed", reason="curto"))["code"] == "reason_required"


def test_corrigir_nota_que_ja_deu_entrada_abre_pendencia_sem_estornar(api_client, criar):
    nf = criar(status=InboundNFe.STATUS_RECEIVED)
    assert manifestar(api_client, nf, event="unknown").status_code == 200
    nf.refresh_from_db()
    assert nf.status == InboundNFe.STATUS_RECEIVED
    assert NFeIssue.all_objects.filter(nfe=nf, status=NFeIssue.STATUS_OPEN).count() == 1


def test_envio_em_andamento_nao_sai_duas_vezes(api_client, criar, sefaz):
    nf = criar()
    NFeManifestation.all_objects.create(
        account=nf.account, restaurant=nf.restaurant, invoice=nf, access_key=nf.access_key, event_type="confirm",
        event_code="210200", event_datetime=timezone.now())
    assert erro(manifestar(api_client, nf, event="confirm", goods_received=True))["code"] == "event_in_flight"
    sefaz.enviar.assert_not_called()


def test_caixa_nao_manifesta(api_client, criar, manager_user, sefaz):
    perfil = manager_user.profile
    perfil.role = type(perfil.role).objects.get(account=perfil.account, code="cashier")
    perfil.save()
    nf = criar(dias=1)
    assert manifestar(api_client, nf, event="confirm", goods_received=True).status_code == 403
    assert api_client.post(f"/api/v1/inbound-nfe/{nf.pk}/register-science/").status_code == 403
    sefaz.enviar.assert_not_called()
