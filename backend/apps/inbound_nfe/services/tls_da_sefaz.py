"""Em quem o StarChef confia ao falar com a SEFAZ nacional (AN).

Em 2026 `www.nfe.fazenda.gov.br` e `hom.nfe.fazenda.gov.br` (RecepcaoEvento:
a manifestação do destinatário) passaram a usar Let's Encrypt na cadeia nova,
"Gen Y": folha → YR2 → ISRG Root YR. Essa raiz ainda não está na lista do
`certifi` (nem na 2026.11.20), e o servidor não manda a ponte até a raiz
antiga. Resultado: CERTIFICATE_VERIFY_FAILED "unable to get local issuer
certificate" em TODA manifestação, com o A1 da loja perfeito — o certificado
recusado é o da SEFAZ, não o nosso.

A correção NÃO é `verify=False` (aceitaria qualquer servidor fingindo ser a
SEFAZ, levando o certificado A1 da loja junto). É acrescentar à lista do
`certifi` a "ISRG Root YR" ASSINADA PELA ISRG Root X1 (`certs/`), publicada
pela Let's Encrypt: a cadeia fecha em X1, que o `certifi` já confia. Nenhuma
raiz nova entra na lista.

As SEFAZ ESTADUAIS (consulta de situação: SP, GO, MS, MT, AM, BA, SVRS)
usam certificado da ICP-Brasil, que fecha na "Autoridade Certificadora Raiz
Brasileira v10" do ITI — raiz que nenhum navegador nem o `certifi` tem. Por
isso `status_query.py` andava com `verify=False`. As raízes v5, v10, v11 e
v12 (`certs/icp-brasil-raiz-*.pem`, de acraiz.icpbrasil.gov.br) entram aqui,
e SÓ aqui: valem para as chamadas à SEFAZ, não para o processo inteiro. A
v10 foi conferida contra a cadeia que `nfe.sefaz.ms.gov.br` apresenta (a
impressão digital está no teste); as outras estão para quando uma SEFAZ
renovar o certificado sob a raiz nova, sem voltar a quebrar.

Quando o `certifi` trouxer a Root YR, a ponte continua inofensiva; pode sair
quando o servidor da SEFAZ voltar a mandar a cadeia completa. As raízes
ICP-Brasil vencem entre 2029 (v5) e 2037 (v12).
"""
import functools
import os
import tempfile
from pathlib import Path

import certifi

CERTS = Path(__file__).resolve().parent.parent / "certs"
PONTES = (CERTS / "isrg-root-yr-by-x1.pem",)
RAIZES_ICP_BRASIL = tuple(CERTS / f"icp-brasil-raiz-{v}.pem" for v in ("v5", "v10", "v11", "v12"))


def ca_da_sefaz():
    """Caminho do pacote `certifi` + pontes, para o `verify=` do `requests`.

    Montado uma vez por processo, num arquivo próprio: o `certifi` é
    reescrito a cada atualização do pacote e não pode ser editado no lugar.
    Remontado se sumir — um worker vive mais que a limpeza do /tmp.
    """
    if not os.path.isfile(_montar_pacote()):
        _montar_pacote.cache_clear()
    return _montar_pacote()


@functools.lru_cache(maxsize=1)
def _montar_pacote():
    partes = [Path(certifi.where()).read_text(encoding="utf-8")]
    partes += [extra.read_text(encoding="utf-8") for extra in PONTES + RAIZES_ICP_BRASIL]
    fd, caminho = tempfile.mkstemp(prefix="starchef-ca-sefaz-", suffix=".pem")
    with os.fdopen(fd, "w", encoding="utf-8") as arquivo:
        arquivo.write("\n".join(partes))
    return caminho
