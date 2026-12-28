"""O cliente HTTP: as duas credenciais, o token renovado no 401 e o erro legível."""
from types import SimpleNamespace

import pytest

from apps.poscontrole.cliente import Cliente, PosControleErro


class Resposta:
    def __init__(self, status, corpo):
        self.status_code, self._corpo = status, corpo
        self.content = b"x" if corpo is not None else b""
        self.text = str(corpo)

    def json(self):
        if isinstance(self._corpo, str):
            raise ValueError("não é JSON")
        return self._corpo


class Sessao:
    def __init__(self, *respostas):
        self.respostas, self.chamadas = list(respostas), []

    def request(self, metodo, url, headers, timeout, **kwargs):
        self.chamadas.append((metodo, url, dict(headers), kwargs))
        return self.respostas.pop(0)


def _integracao():
    return SimpleNamespace(url_base="https://api.poscontrole.com.br/v2/", usuario="loja1",
                           senha="segredo", chave_da_assinatura="chave-apim")


def test_pede_o_token_e_manda_as_duas_credenciais():
    sessao = Sessao(Resposta(200, [{"jwt": "abc"}]), Resposta(200, [{"Product": {}}]))
    Cliente(_integracao(), sessao).listar("/products")

    (m1, url1, cab1, kw1), (m2, url2, cab2, _) = sessao.chamadas
    assert (m1, url1) == ("post", "https://api.poscontrole.com.br/v2/auth/token")
    assert kw1["data"] == {"username": "loja1", "password": "segredo"}
    assert "Authorization" not in cab1 and cab1["Ocp-Apim-Subscription-Key"] == "chave-apim"
    assert url2.endswith("/v2/products") and cab2["Authorization"] == "Bearer abc"
    assert cab2["Ocp-Apim-Subscription-Key"] == "chave-apim"


def test_token_vencido_e_renovado_uma_vez():
    sessao = Sessao(Resposta(200, [{"jwt": "velho"}]), Resposta(401, {"message": "expirado"}),
                    Resposta(200, [{"jwt": "novo"}]), Resposta(200, []))
    Cliente(_integracao(), sessao).listar("/products")
    assert sessao.chamadas[-1][2]["Authorization"] == "Bearer novo"


def test_401_de_novo_vira_erro_em_vez_de_laco():
    sessao = Sessao(Resposta(200, [{"jwt": "a"}]), Resposta(401, {"message": "x"}),
                    Resposta(200, [{"jwt": "b"}]), Resposta(401, {"message": "Usuário bloqueado"}))
    with pytest.raises(PosControleErro, match="Usuário bloqueado"):
        Cliente(_integracao(), sessao).listar("/products")


def test_login_sem_token_diz_para_conferir_usuario_e_senha():
    with pytest.raises(PosControleErro, match="usuário e senha"):
        Cliente(_integracao(), Sessao(Resposta(200, [{}]))).token()


def test_erro_documentado_mostra_a_mensagem_da_pos():
    sessao = Sessao(Resposta(200, [{"jwt": "a"}]), Resposta(500, {"code": 3, "message": "NCM inválido"}))
    with pytest.raises(PosControleErro, match="HTTP 500.*NCM inválido"):
        Cliente(_integracao(), sessao).enviar("/products", [])


@pytest.mark.parametrize("principal, esperado", [
    ("https://api.poscontrole.com.br/v2New", "https://api.poscontrole.com.br/v3New"),
    ("https://api.poscontrole.com.br/v2/", "https://api.poscontrole.com.br/v3New"),
    ("http://127.0.0.1:8766/v2New", "http://127.0.0.1:8766/v3New"),
])
def test_a_v3new_fica_no_mesmo_host_trocando_so_a_versao(principal, esperado):
    """Produtos e vendas existem só na V2/V2New; pedidos e impressão, só na V3New."""
    integracao = _integracao()
    integracao.url_base = principal
    assert Cliente(integracao, versao="v3New").url_base == esperado


def test_a_v3new_pede_o_proprio_token():
    sessao = Sessao(Resposta(200, [{"jwt": "v3"}]), Resposta(200, []))
    Cliente(_integracao(), sessao, versao="v3New").listar("/poscardapio/lstPedidos")
    assert [url for _, url, _, _ in sessao.chamadas] == [
        "https://api.poscontrole.com.br/v3New/auth/token", "https://api.poscontrole.com.br/v3New/poscardapio/lstPedidos"]
