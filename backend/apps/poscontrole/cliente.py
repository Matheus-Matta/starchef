"""O cliente HTTP da API V2 da POS Controle.

Duas credenciais, em cabeçalhos diferentes:

* `Ocp-Apim-Subscription-Key`: a chave da assinatura do portal (Azure API
  Management). Sem ela a chamada nem chega à POS Controle;
* `Authorization: Bearer <jwt>`: o token que `/auth/token` devolve para o
  usuário e a senha da LOJA. É ele que diz de qual loja são os dados.

O token é pedido uma vez por instância e pedido de novo uma única vez quando a
API responde 401 (expirou no meio de uma rodada longa).
"""
import requests

TEMPO_LIMITE = 20
PRODUTOS_POR_ENVIO = 20  # "limite de 20 produtos por requisição" (/products)


class PosControleErro(Exception):
    """A POS Controle recusou, não respondeu ou respondeu o que não se lê."""


class Cliente:
    def __init__(self, integracao, sessao=None, versao=None):
        """`versao` troca só o último trecho do endereço: `.../v2New` vira
        `.../v3New` no mesmo host. Cada versão pede o próprio token."""
        self.integracao = integracao
        self.url_base = (integracao.url_base or "").rstrip("/")
        if versao:
            self.url_base = f"{self.url_base.rsplit('/', 1)[0]}/{versao}"
        self.sessao = sessao or requests.Session()
        self._jwt = None

    # ── autenticação ────────────────────────────────────────────────────
    def _cabecalhos(self, com_token=True):
        cabecalhos = {"Ocp-Apim-Subscription-Key": self.integracao.chave_da_assinatura}
        if com_token:
            cabecalhos["Authorization"] = f"Bearer {self.token()}"
        return cabecalhos

    def token(self):
        if self._jwt is None:
            resposta = self._enviar(
                "post", "/auth/token", com_token=False,
                data={"username": self.integracao.usuario, "password": self.integracao.senha})
            self._jwt = _ler_token(resposta)
        return self._jwt

    # ── chamadas ────────────────────────────────────────────────────────
    def _enviar(self, metodo, caminho, *, com_token=True, renovar=True, **kwargs):
        try:
            resposta = self.sessao.request(
                metodo, f"{self.url_base}{caminho}", headers=self._cabecalhos(com_token),
                timeout=TEMPO_LIMITE, **kwargs)
        except requests.RequestException as falha:
            raise PosControleErro(f"Sem resposta da POS Controle ({caminho}): {falha}") from falha
        if resposta.status_code == 401 and com_token and renovar:
            self._jwt = None
            return self._enviar(metodo, caminho, com_token=True, renovar=False, **kwargs)
        if resposta.status_code >= 400:
            raise PosControleErro(
                f"A POS Controle recusou {caminho} (HTTP {resposta.status_code}): {_mensagem(resposta)}")
        if not resposta.content:
            return []
        try:
            return resposta.json()
        except ValueError as falha:
            raise PosControleErro(f"Resposta de {caminho} não é JSON.") from falha

    def listar(self, caminho, **params):
        return self._enviar("get", caminho, params=params or None)

    def enviar(self, caminho, corpo):
        return self._enviar("post", caminho, json=corpo)

    def vendas(self, inicio, fim):
        """Vendas da loja entre dois instantes (formato 2012-03-31T10:00:00)."""
        return self.listar("/sales", datetimeini=_data(inicio), datetimeend=_data(fim))

    def canceladas(self, inicio, fim):
        """Vendas canceladas no período (`/canceledSales`, mesmo formato de `/sales`)."""
        return self.listar("/canceledSales", datetimeini=_data(inicio), datetimeend=_data(fim))

    def tabelas(self):
        """Os códigos que a configuração precisa: status, tipos, unidades, formas."""
        return {
            nome: self.listar(caminho)
            for nome, caminho in (
                ("status", "/statustypes"), ("tipos_de_produto", "/producttypes"),
                ("unidades", "/unittypes"), ("formas_de_pagamento", "/paymenttypes"),
                ("grupos", "/productgroups"),
            )
        }


def _data(instante):
    return instante.strftime("%Y-%m-%dT%H:%M:%S")


def _ler_token(resposta):
    """`[{"jwt": "..."}]` pela documentação; aceita também o objeto solto."""
    registro = resposta[0] if isinstance(resposta, list) and resposta else resposta
    jwt = registro.get("jwt") if isinstance(registro, dict) else None
    if not jwt:
        raise PosControleErro("A POS Controle não devolveu o token: confira usuário e senha.")
    return jwt


def _mensagem(resposta):
    """`{"code", "message", "fields"}` é o erro documentado; senão, o texto."""
    try:
        corpo = resposta.json()
    except ValueError:
        return resposta.text[:300]
    if isinstance(corpo, dict):
        return str(corpo.get("message") or corpo.get("fields") or corpo)[:300]
    return str(corpo)[:300]
