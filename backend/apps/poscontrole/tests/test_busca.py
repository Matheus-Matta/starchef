"""A busca periódica: a janela, a sobreposição e o cursor."""
from datetime import datetime, timedelta, timezone as tz

import pytest

from apps.poscontrole.busca import JANELA_MAXIMA, SOBREPOSICAO, buscar_vendas
from apps.poscontrole.cliente import PosControleErro
from apps.poscontrole.models import Integracao, VendaRecebida
from apps.poscontrole.tests.conftest import ClienteFalso, venda_pos

pytestmark = pytest.mark.django_db
AGORA = datetime(2026, 12, 5, 15, 0, tzinfo=tz.utc)


def test_busca_importa_e_anda_o_cursor_relendo_quinze_minutos(integracao, lanche, refri):
    integracao.vendas_buscadas_ate = AGORA - timedelta(minutes=2)
    cliente = ClienteFalso(vendas=[venda_pos()])

    assert buscar_vendas(integracao, cliente=cliente, agora=AGORA) == {"importadas": 1, "com_erro": 0, "canceladas": 0}
    inicio, fim = cliente.periodos[0]
    assert inicio == AGORA - timedelta(minutes=2) - SOBREPOSICAO and fim == AGORA
    assert Integracao.all_objects.get(pk=integracao.pk).vendas_buscadas_ate == AGORA
    assert VendaRecebida.all_objects.get().origem == VendaRecebida.ORIGEM_BUSCA


def test_parada_ha_dias_recupera_um_dia_por_rodada(integracao):
    """Pedir uma semana numa chamada só arriscava o tempo limite da POS."""
    integracao.vendas_buscadas_ate = AGORA - timedelta(days=7)
    cliente = ClienteFalso()
    buscar_vendas(integracao, cliente=cliente, agora=AGORA)
    inicio, fim = cliente.periodos[0]
    assert fim - inicio == JANELA_MAXIMA and fim < AGORA


def test_pos_fora_do_ar_nao_anda_o_cursor_e_grava_o_erro(integracao):
    class Caiu(ClienteFalso):
        def vendas(self, inicio, fim):
            raise PosControleErro("Sem resposta da POS Controle (/sales)")

    with pytest.raises(PosControleErro):
        buscar_vendas(integracao, cliente=Caiu(), agora=AGORA)
    salvo = Integracao.all_objects.get(pk=integracao.pk)
    assert salvo.vendas_buscadas_ate is None and "Sem resposta" in salvo.ultimo_erro


def test_venda_relida_na_sobreposicao_nao_conta_de_novo_como_importada(integracao, lanche, refri):
    """A busca relê 15 minutos de propósito: o aviso dizia "1 importada" a cada
    clique em "Buscar vendas agora", sem venda nova nenhuma."""
    cliente = ClienteFalso(vendas=[venda_pos("R1")])
    assert buscar_vendas(integracao, cliente=cliente, agora=AGORA)["importadas"] == 1
    assert buscar_vendas(integracao, cliente=cliente, agora=AGORA + timedelta(minutes=2))["importadas"] == 0
