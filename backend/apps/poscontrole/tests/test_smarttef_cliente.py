"""O cliente do Smart TEF: as duas credenciais, o envelope de erro e o valor em reais."""
from decimal import Decimal
from types import SimpleNamespace

import pytest

from apps.poscontrole.smarttef_cliente import ClienteSmartTef, SmartTefErro, janela_de_24h
from apps.poscontrole.tests.test_cliente import Resposta, Sessao


def _integracao(**extra):
    return SimpleNamespace(smarttef_url="https://api.smarttef.mobi/", smarttef_token="jwt-loja",
                           smarttef_chave="gateway", **extra)


def test_manda_token_da_loja_e_chave_do_gateway():
    sessao = Sessao(Resposta(200, [{"payment_identifier": "P1", "payment_status": "PDT"}]))
    ClienteSmartTef(_integracao(), sessao).consultar_cobranca("P1")

    metodo, url, cabecalhos, kwargs = sessao.chamadas[0]
    assert (metodo, url) == ("post", "https://api.smarttef.mobi/pooling/order/get")
    assert cabecalhos["Authorization"] == "Bearer jwt-loja"
    assert cabecalhos["ocp-apim-subscription-key"] == "gateway"
    assert kwargs["json"] == {"payment_identifier": "P1"}


def test_cobranca_vai_em_reais_com_duas_casas_e_destino_por_serial():
    """O Smart TEF pede `value` número; Decimal não é serializável e float
    solto vira 12.300000000000001 — o valor sai arredondado a 2 casas."""
    sessao = Sessao(Resposta(200, {"payment_identifier": "P9", "payment_status": "PDT"}))
    ClienteSmartTef(_integracao(), sessao).criar_cobranca(
        valor=Decimal("12.30"), forma="CREDIT", parcelas=2, charge_id="abc", serial_pos="PB0123")

    corpo = sessao.chamadas[0][3]["json"]
    assert corpo["value"] == 12.3 and corpo["installments"] == 2
    assert corpo["order_type"] == "CRD_UNICO" and corpo["serial_pos"] == "PB0123"
    assert "user_id" not in corpo and corpo["charge_id"] == "abc"


def test_erro_do_envelope_vira_mensagem_legivel():
    sessao = Sessao(Resposta(400, {"status": 400, "data": {"message": ["payment order not found"]}}))
    with pytest.raises(SmartTefErro, match="payment order not found") as erro:
        ClienteSmartTef(_integracao(), sessao).consultar_cobranca("X")
    assert erro.value.http == 400


def test_estorno_de_pix_recusado_traz_o_codigo():
    sessao = Sessao(Resposta(400, {"status": 400, "data": {
        "message": ["Estorno de PIX não suportado"], "error_code": "PIX_REFUND_NOT_SUPPORTED"}}))
    with pytest.raises(SmartTefErro) as erro:
        ClienteSmartTef(_integracao(), sessao).estornar_cobranca("P1")
    assert erro.value.codigo == "PIX_REFUND_NOT_SUPPORTED"


def test_janela_da_listagem_tem_exatamente_24_horas():
    from datetime import datetime

    inicio, fim = janela_de_24h(datetime(2026, 12, 7, 15, 30, 12))
    assert (inicio, fim) == ("2026-12-06 15:30:12", "2026-12-07 15:30:12")


def test_configurar_webhook_manda_o_bearer_que_volta_no_callback():
    sessao = Sessao(Resposta(200, {"ok": True}))
    ClienteSmartTef(_integracao(), sessao).configurar_webhook("https://x/hook/", "seg")
    assert sessao.chamadas[0][1].endswith("/manager/store/update")
    assert sessao.chamadas[0][3]["json"] == {
        "webhookUrl": {"url": "https://x/hook/", "authorization_token": "Bearer seg"}}
