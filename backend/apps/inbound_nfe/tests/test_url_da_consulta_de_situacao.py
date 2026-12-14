"""O endereço da consulta de situação por UF (`status_query.get_consulta_url`).

O defeito: PR apontava para `nfe.fazenda.pr.gov.br`, que não existe no DNS,
e RS para `nfe.sefaz.rs.gov.br`, que não responde — a consulta de toda nota de
fornecedor do Paraná ou do Rio Grande do Sul falhava sempre, com qualquer
certificado. Os domínios certos são `sefa.pr` e `sefazrs.rs`.
"""
from urllib.parse import urlparse

import pytest

from apps.inbound_nfe.services.status_query import get_consulta_url


@pytest.mark.parametrize(
    ("uf", "ambiente", "host"),
    [
        ("41", "production", "nfe.sefa.pr.gov.br"),
        ("41", "homologation", "homologacao.nfe.sefa.pr.gov.br"),
        ("43", "production", "nfe.sefazrs.rs.gov.br"),
        ("43", "homologation", "nfe-homologacao.sefazrs.rs.gov.br"),
    ],
)
def test_pr_e_rs_apontam_para_o_dominio_que_existe(uf, ambiente, host):
    chave = uf + "0" * 42

    assert urlparse(get_consulta_url(chave, environment=ambiente)).hostname == host
