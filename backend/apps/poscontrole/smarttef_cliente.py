"""O cliente HTTP do Smart TEF (https://docs.smarttef.com.br): cobrar e imprimir
na maquininha.

Duas credenciais em todo pedido: `Authorization: Bearer <token da loja>` (diz de
qual loja é) e `ocp-apim-subscription-key` (o Gateway Token, que deixa passar
pelo API Management). Os erros vêm num envelope
`{"status": 400, "data": {"message": [...], "error_code": "..."}}`.
"""
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

import requests

TEMPO_LIMITE = 20
FORMATO_DATA = "%Y-%m-%d %H:%M:%S"


class SmartTefErro(Exception):
    """O Smart TEF recusou, não respondeu ou respondeu o que não se lê."""

    def __init__(self, mensagem, *, http=None, codigo=""):
        super().__init__(mensagem)
        self.http, self.codigo = http, codigo


def janela_de_24h(fim):
    """A listagem exige janela de EXATAMENTE 24h (filtrada pela atualização)."""
    return (fim - timedelta(hours=24)).strftime(FORMATO_DATA), fim.strftime(FORMATO_DATA)


def em_reais(valor):
    # Fronteira do JSON: o Smart TEF pede `value` NÚMERO com 2 casas. Decimal
    # não serializa, e o float só nasce aqui, já arredondado no centavo.
    return float(Decimal(valor).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def destino(serial_pos):
    """Com serial, o card vai só para aquele POS (CRD_UNICO); sem, para a loja."""
    return ({"order_type": "CRD_UNICO", "serial_pos": serial_pos} if serial_pos
            else {"order_type": "NRM"})


class ClienteSmartTef:
    def __init__(self, integracao, sessao=None):
        self.integracao = integracao
        self.url_base = (integracao.smarttef_url or "").rstrip("/")
        self.sessao = sessao or requests.Session()

    def _post(self, caminho, corpo):
        cabecalhos = {"Authorization": f"Bearer {self.integracao.smarttef_token}",
                      "ocp-apim-subscription-key": self.integracao.smarttef_chave,
                      "Content-Type": "application/json"}
        try:
            resposta = self.sessao.request("post", f"{self.url_base}{caminho}", headers=cabecalhos,
                                           timeout=TEMPO_LIMITE, json=corpo)
        except requests.RequestException as falha:
            raise SmartTefErro(f"Sem resposta do Smart TEF ({caminho}): {falha}") from falha
        try:
            dados = resposta.json() if resposta.content else {}
        except ValueError:
            dados = None
        if resposta.status_code >= 400:
            mensagem, codigo = _erro(dados, resposta)
            raise SmartTefErro(f"O Smart TEF recusou {caminho} (HTTP {resposta.status_code}): {mensagem}",
                               http=resposta.status_code, codigo=codigo)
        if dados is None:
            raise SmartTefErro(f"Resposta de {caminho} não é JSON.")
        return dados

    # ── cobrança (card de pagamento) ────────────────────────────────────
    def criar_cobranca(self, *, valor, forma, parcelas, charge_id, serial_pos="", extras=None):
        corpo = {"value": em_reais(valor), "payment_type": forma, "installments": int(parcelas),
                 "charge_id": str(charge_id), "has_details": False, **destino(serial_pos)}
        if extras:
            corpo["extras"] = extras
        return self._post("/commands/order/create", corpo)

    def consultar_cobranca(self, identificador):
        return _primeiro(self._post("/pooling/order/get", {"payment_identifier": identificador}))

    def listar_cobrancas(self, fim):
        inicio, fim = janela_de_24h(fim)
        return self._post("/pooling/order", {"datetimeInitial": inicio, "datetimeFinal": fim})

    def cancelar_cobranca(self, identificador):
        return self._post("/commands/order/status/cancelar", {"payment_identifier": identificador})

    def estornar_cobranca(self, identificador):
        return self._post("/commands/order/status/estornar", {"payment_identifier": identificador})

    # ── impressão (card de impressão) ───────────────────────────────────
    def criar_impressao(self, *, imagem_base64, print_id, serial_pos=""):
        return self._post("/commands/print/create", {
            "print_id": str(print_id), "has_details": False, "is_from_text": False,
            "file": {"data": imagem_base64}, **destino(serial_pos)})

    def consultar_impressao(self, identificador):
        return _primeiro(self._post("/pooling/print/get", {"print_identifier": identificador}))

    def cancelar_impressao(self, identificador):
        return self._post("/commands/print/status/cancelar", {"print_identifier": identificador})

    # ── webhook ─────────────────────────────────────────────────────────
    def configurar_webhook(self, url, segredo):
        # O `authorization_token` volta IGUAL no cabeçalho de cada aviso.
        return self._post("/manager/store/update", {
            "webhookUrl": {"url": url, "authorization_token": f"Bearer {segredo}"}})


def _primeiro(dados):
    """As consultas devolvem lista (às vezes dentro de `data`)."""
    if isinstance(dados, dict):
        dados = dados.get("data", dados)
    if isinstance(dados, list):
        if not dados:
            raise SmartTefErro("O Smart TEF não devolveu o card consultado.")
        return dados[0]
    return dados


def _erro(dados, resposta):
    if isinstance(dados, dict):
        corpo = dados.get("data") if isinstance(dados.get("data"), dict) else dados
        mensagem = corpo.get("message") or corpo.get("error") or dados.get("message")
        if isinstance(mensagem, list):
            mensagem = "; ".join(str(m) for m in mensagem)
        return str(mensagem or resposta.text)[:300], str(corpo.get("error_code") or "")
    return (resposta.text or "")[:300], ""
