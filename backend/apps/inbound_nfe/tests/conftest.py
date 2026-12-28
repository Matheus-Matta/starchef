"""Nota de entrada de teste. Quem usa `criar` nunca fala com a SEFAZ de verdade."""
from unittest.mock import MagicMock, patch

import pytest

from apps.core.tenant import tenant_context
from apps.inbound_nfe.models import InboundNFe
from apps.inbound_nfe.tests.manifestacao_de_teste import ha, resposta
from apps.inbound_nfe.tests.notas_de_teste import LOJA, chave
from apps.invoices.models import FiscalConfig

ENVIAR = "apps.inbound_nfe.services.manifestation.manifest_nfe"
BUSCAR = "apps.inbound_nfe.services.manifestation.fetch_full_xml"
SITUACAO = "apps.inbound_nfe.services.status_query.query_nfe_status_sefaz"
ENFILEIRAR = "apps.inbound_nfe.tasks.fetch_full_xml_task.delay"


@pytest.fixture
def sefaz():
    with patch(ENVIAR, return_value=resposta("135")) as enviar, patch(BUSCAR, return_value=True) as buscar, \
            patch(SITUACAO), patch(ENFILEIRAR) as enfileirar:
        yield MagicMock(enviar=enviar, buscar=buscar, enfileirar=enfileirar)


@pytest.fixture
def criar(account, restaurant, sefaz):
    FiscalConfig.all_objects.create(account=account, restaurant=restaurant, cnpj=LOJA, uf="RJ", environment="1")

    def _criar(dias=14, exata=True, **campos):
        resumo = f"<resNFe><dhRecbto>{ha(dias).isoformat()}</dhRecbto></resNFe>" if exata else ""
        padrao = {"access_key": chave(), "status": InboundNFe.STATUS_SUMMARY, "issue_date": ha(dias),
                  "summary_xml": resumo}
        return InboundNFe.all_objects.create(account=account, restaurant=restaurant, **{**padrao, **campos})

    with tenant_context(account):
        yield _criar
