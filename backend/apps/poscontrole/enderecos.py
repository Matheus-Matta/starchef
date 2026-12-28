"""O endereço da API é digitado no cadastro, e quem chama é o SERVIDOR.

Aceitar qualquer um deixaria o administrador de uma conta apontar para a rede
interna (Redis, metadados da nuvem) e ler a resposta na mensagem de erro. Só
valem HTTPS e os domínios dos dois fornecedores.
"""
from urllib.parse import urlsplit

DOMINIOS = {"POS Controle": "poscontrole.com.br", "Smart TEF": "smarttef.mobi"}


def endereco_oficial(url, fornecedor):
    """O endereço sem a barra final, ou `ValueError` com o motivo."""
    dominio = DOMINIOS[fornecedor]
    partes = urlsplit(url or "")
    host = (partes.hostname or "").lower()
    if partes.scheme != "https" or partes.username or not (host == dominio or host.endswith(f".{dominio}")):
        raise ValueError(f"Use o endereço oficial da {fornecedor}: https://...{dominio}.")
    return url.rstrip("/")
