"""A SEFAZ nacional com a cadeia nova da Let's Encrypt (`tls_da_sefaz.py`).

O defeito: toda manifestação falhava com CERTIFICATE_VERIFY_FAILED "unable to
get local issuer certificate" — o A1 da loja perfeito, quem não era confiado
era o certificado do servidor `www.nfe.fazenda.gov.br`. Estes testes rodam sem
rede: provam que a ponte fecha na raiz que o `certifi` já tem e que toda
chamada à SEFAZ AN usa o pacote, nunca `verify=False`.
"""
from pathlib import Path
from unittest.mock import MagicMock, patch

import certifi
from cryptography import x509
from cryptography.hazmat.primitives import hashes

from apps.inbound_nfe.services.sefaz_client import NFeDistribuicaoClient
from apps.inbound_nfe.services.status_query import query_nfe_status_sefaz
from apps.inbound_nfe.services.tls_da_sefaz import PONTES, RAIZES_ICP_BRASIL, ca_da_sefaz

# Impressão digital da Raiz v10 conferida em duas fontes independentes: o
# arquivo do ITI e a cadeia que `nfe.sefaz.ms.gov.br` apresenta.
SHA256_RAIZ_V10 = "6e0bff069a26994c15de2c4888cc54af84882e5495b7fbf66be9ccffec7489f6"


def _certificados(texto):
    return x509.load_pem_x509_certificates(texto.encode())


def test_ponte_e_a_root_yr_assinada_pela_isrg_root_x1_que_o_certifi_ja_confia():
    """Sem acrescentar raiz nova: a confiança continua ancorada na X1."""
    (ponte,) = _certificados(PONTES[0].read_text(encoding="utf-8"))
    raizes = _certificados(Path(certifi.where()).read_text(encoding="utf-8"))
    x1 = next(c for c in raizes if c.subject.rfc4514_string().startswith("CN=ISRG Root X1,"))

    assert ponte.subject.rfc4514_string() == "CN=Root YR,O=ISRG,C=US"
    ponte.verify_directly_issued_by(x1)  # levanta se a assinatura não for da X1


def test_pacote_tem_tudo_do_certifi_mais_a_ponte():
    """Trocar o `certifi` pelo pacote não pode tirar confiança de ninguém."""
    pacote = Path(ca_da_sefaz()).read_text(encoding="utf-8")

    assert Path(certifi.where()).read_text(encoding="utf-8") in pacote
    assert PONTES[0].read_text(encoding="utf-8") in pacote


def test_pacote_volta_a_existir_se_a_pasta_temporaria_for_limpa():
    """Worker ligado há semanas + limpeza do /tmp = toda chamada à SEFAZ falhando."""
    Path(ca_da_sefaz()).unlink()

    assert Path(ca_da_sefaz()).is_file()


@patch("apps.inbound_nfe.services.sefaz_client.cleanup_temp_files")
@patch("apps.inbound_nfe.services.sefaz_client.get_certificate_paths",
       return_value=("/tmp/cert.pem", "/tmp/key.pem"))
@patch("requests.post")
def test_busca_de_notas_na_sefaz_usa_o_pacote(mock_post, _paths, _cleanup):
    mock_post.return_value = MagicMock(text="<x/>")

    try:
        NFeDistribuicaoClient(account=None).fetch_since_nsu("12345678000190", "35", "0")
    except Exception:  # noqa: BLE001 — a resposta falsa não importa, só a chamada
        pass

    assert mock_post.call_args.kwargs["verify"] == ca_da_sefaz()


def test_pacote_tem_a_raiz_v10_da_icp_brasil_que_assina_as_sefaz_estaduais():
    """SP, GO, MS, MT, AM, BA e a SVRS fecham na "Raiz Brasileira v10" do ITI.

    Sem ela no pacote, a consulta de situação só funcionava com
    `verify=False`. A impressão digital fixa pega a troca do arquivo.
    """
    pacote = Path(ca_da_sefaz()).read_text(encoding="utf-8")
    v10 = next(r for r in RAIZES_ICP_BRASIL if r.name == "icp-brasil-raiz-v10.pem")
    (raiz,) = _certificados(v10.read_text(encoding="utf-8"))

    assert raiz.fingerprint(hashes.SHA256()).hex() == SHA256_RAIZ_V10
    for arquivo in RAIZES_ICP_BRASIL:
        (cert,) = _certificados(arquivo.read_text(encoding="utf-8"))
        assert cert.subject == cert.issuer  # raiz: assinada por ela mesma
        assert arquivo.read_text(encoding="utf-8") in pacote


@patch("apps.inbound_nfe.services.status_query.parse_and_apply_cons_sit_response")
@patch("apps.inbound_nfe.services.status_query.cleanup_temp_files")
@patch("apps.inbound_nfe.services.status_query.get_certificate_paths",
       return_value=("/tmp/cert.pem", "/tmp/key.pem"))
@patch("apps.inbound_nfe.services.status_query.config_da_nota", return_value=None)
@patch("requests.post")
def test_consulta_de_situacao_na_sefaz_estadual_confere_o_servidor(mock_post, *_):
    """Era `verify=False`: qualquer servidor no meio do caminho recebia o A1."""
    nota = MagicMock(access_key="35" + "0" * 42)

    query_nfe_status_sefaz(nota)

    assert mock_post.call_args.kwargs["verify"] == ca_da_sefaz()
