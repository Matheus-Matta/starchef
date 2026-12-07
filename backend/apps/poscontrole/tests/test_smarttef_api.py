"""A API do Smart TEF: quem pode cobrar, o webhook e o cadastro."""
import pytest
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from apps.orders.models import Order
from apps.payments.models import Payment
from apps.poscontrole import smarttef_cobranca, smarttef_status
from apps.poscontrole.models import CardSmartTef

pytestmark = pytest.mark.django_db
URL = "/api/v1/integrations/poscontrole/"
CARDS = f"{URL}smarttef/cards/"


def _cliente(usuario):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {RefreshToken.for_user(usuario).access_token}")
    return client


@pytest.fixture
def falso(monkeypatch, smarttef):
    for modulo in (smarttef_cobranca, smarttef_status):
        monkeypatch.setattr(modulo, "ClienteSmartTef", lambda integracao, sessao=None: smarttef)
    return smarttef


def _cobrar(client, pedido, **extra):
    return client.post(f"{CARDS}cobrar/", {"pedido": str(pedido.pk), "forma": "CREDIT", **extra}, format="json")


def test_gerente_cobra_e_o_card_nasce_aguardando(api_client, pedido, falso):
    resposta = _cobrar(api_client, pedido)
    assert resposta.status_code == 201, resposta.content
    assert resposta.json()["status_label"] == "Aguardando na maquininha"
    assert falso.criadas[0]["serial_pos"] == ""


def test_garcom_nao_cobra(garcom, pedido, falso):
    assert _cobrar(_cliente(garcom), pedido).status_code == 403
    assert falso.criadas == []


def test_segunda_cobranca_aguardando_e_409_nao_400(api_client, pedido, falso):
    """400 o PDV reenvia para sempre; conflito de estado é 409."""
    _cobrar(api_client, pedido)
    assert _cobrar(api_client, pedido).status_code == 409


def test_pedido_invalido_e_404(api_client, falso):
    assert api_client.post(f"{CARDS}cobrar/", {"pedido": "nao-e-uuid"}, format="json").status_code == 404


def _webhook(integracao, corpo, autorizacao=None):
    return APIClient().post(
        f"{URL}smarttef/webhook/{integracao.smarttef_segredo}/", corpo, format="json",
        HTTP_AUTHORIZATION=autorizacao if autorizacao is not None else f"Bearer {integracao.smarttef_segredo}")


def test_webhook_sem_o_bearer_combinado_e_404(api_client, integracao, pedido, falso):
    card_id = _cobrar(api_client, pedido).json()["identificador"]
    falso.concluir(card_id)
    resposta = _webhook(integracao, {"type": "PAYMENT", "payment_identifier": card_id}, autorizacao="Bearer x")
    assert resposta.status_code == 404
    assert not Payment.all_objects.filter(order=pedido).exists()


def test_webhook_de_concluida_lanca_o_recebimento(api_client, integracao, pedido, falso):
    card_id = _cobrar(api_client, pedido).json()["identificador"]
    falso.concluir(card_id)
    resposta = _webhook(integracao, {"type": "PAYMENT", "payment_identifier": card_id, "payment_status": "CNC"})
    assert resposta.status_code == 200 and resposta.json()["status"] == "CNC"
    pedido.refresh_from_db()
    assert pedido.payment_status == Order.PAYMENT_PAID


def test_webhook_de_card_desconhecido_e_ignorado_com_200(integracao, falso):
    resposta = _webhook(integracao, {"type": "PAYMENT", "payment_identifier": "de-outro-sistema"})
    assert resposta.status_code == 200 and resposta.json() == {"ignorado": True}


def test_imprimir_manda_o_cupom_em_imagem(api_client, pedido, falso):
    resposta = api_client.post(f"{CARDS}imprimir/", {"pedido": str(pedido.pk)}, format="json")
    assert resposta.status_code == 201, resposta.content
    assert resposta.json()[0]["tipo"] == CardSmartTef.TIPO_IMPRESSAO
    assert falso.impressoes[0]["imagem_base64"].startswith("iVBOR")  # PNG em base64


def test_cadastro_guarda_token_sem_devolver_e_formas_por_nome(admin_client, integracao, cartao):
    resposta = admin_client.patch(f"{URL}{integracao.pk}/", {
        "smarttef_token": "jwt-loja", "smarttef_chave": "gw", "smarttef_formas": {"CREDIT": "Cartão"}},
        format="json")
    assert resposta.status_code == 200, resposta.content
    dados = resposta.json()
    assert "smarttef_token" not in dados and dados["smarttef_configurado"]
    assert dados["smarttef_formas"] == {"CREDIT": "Cartão"}
    assert dados["url_do_webhook_smarttef"].endswith(f"/smarttef/webhook/{integracao.smarttef_segredo}/")
    integracao.refresh_from_db()
    assert integracao.smarttef_formas == {"CREDIT": str(cartao.pk)}


def test_forma_desconhecida_no_mapa_e_400(admin_client, integracao):
    resposta = admin_client.patch(f"{URL}{integracao.pk}/", {"smarttef_formas": {"BOLETO": "Dinheiro"}},
                                  format="json")
    assert resposta.status_code == 400


def test_configurar_webhook_manda_o_endereco_e_o_bearer(admin_client, integracao, monkeypatch):
    from apps.poscontrole import smarttef_acoes

    chamadas = []
    falso = type("F", (), {"configurar_webhook": lambda self, url, seg: chamadas.append((url, seg))})()
    monkeypatch.setattr(smarttef_acoes, "ClienteSmartTef", lambda integracao: falso)
    integracao.smarttef_token, integracao.smarttef_chave = "jwt", "gw"
    integracao.save()
    resposta = admin_client.post(f"{URL}{integracao.pk}/configurar-smarttef/", {}, format="json")
    assert resposta.status_code == 200, resposta.content
    assert chamadas == [(resposta.json()["url"], integracao.smarttef_segredo)]
