"""Como roda em produção: o webhook não tem login e a tarefa agendada não tem
request, então nenhum dos dois tem conta no contexto. Os outros testes
seguram a conta aberta (fixture `no_tenant`) e não enxergam isso.
"""
from unittest import mock

import pytest
from rest_framework.test import APIClient

from apps.core.tenant import tenant_context
from apps.orders.models import Order
from apps.poscontrole import tasks
from apps.poscontrole.models import VendaRecebida, Vinculo
from apps.poscontrole.tests.conftest import ClienteFalso, venda_pos

pytestmark = pytest.mark.django_db


def test_webhook_importa_sem_conta_no_contexto(integracao, lanche, refri):
    with tenant_context(None):
        resposta = APIClient().post(
            f"/api/v1/integrations/poscontrole/webhook/{integracao.token_do_webhook}/",
            [venda_pos("W1")], format="json")
    assert resposta.status_code == 200, resposta.content
    registro = VendaRecebida.all_objects.get(venda_id="W1")
    assert registro.situacao == VendaRecebida.SITUACAO_IMPORTADA, registro.erro
    assert Order.all_objects.filter(pk=registro.pedido_id).exists()


def test_tarefa_agendada_importa_sem_conta_no_contexto(integracao, lanche, refri):
    cliente = ClienteFalso(vendas=[venda_pos("B1")])
    with tenant_context(None), mock.patch("apps.poscontrole.busca.Cliente", return_value=cliente):
        tasks.buscar_vendas_de_todas()
    registro = VendaRecebida.all_objects.get(venda_id="B1")
    assert registro.situacao == VendaRecebida.SITUACAO_IMPORTADA, registro.erro


def test_tarefa_de_catalogo_envia_sem_conta_no_contexto(integracao, lanche, refri):
    cliente = ClienteFalso()
    with tenant_context(None), mock.patch("apps.poscontrole.catalogo.Cliente", return_value=cliente):
        tasks.enviar_catalogos()
    assert Vinculo.objects.filter(integracao=integracao, tipo=Vinculo.TIPO_PRODUTO).count() == 2


def test_venda_sem_id_na_busca_nao_trava_as_outras_nem_a_proxima_rodada(integracao, lanche, refri):
    """Uma venda sem SaleID derrubava a rodada inteira e a busca ficava presa nela para sempre."""
    sem_id = venda_pos("")
    cliente = ClienteFalso(vendas=[sem_id, venda_pos("B2")])
    with tenant_context(None), mock.patch("apps.poscontrole.busca.Cliente", return_value=cliente):
        tasks.buscar_vendas_de_todas()
    integracao.refresh_from_db()
    assert VendaRecebida.all_objects.get(venda_id="B2").situacao == VendaRecebida.SITUACAO_IMPORTADA
    assert integracao.vendas_buscadas_ate is not None
    assert "SaleID" in integracao.ultimo_erro
