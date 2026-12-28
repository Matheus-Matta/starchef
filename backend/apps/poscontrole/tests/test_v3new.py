"""V3New: pedidos e impressão. A documentação não traz o formato; o botão
"Testar V3New" lê a loja real e guarda a resposta para o formato ser visto."""
from unittest import mock

import pytest

from apps.poscontrole.cliente import PosControleErro
from apps.poscontrole.models import VendaRecebida
from apps.poscontrole.tests.conftest import venda_pos
from apps.poscontrole.v3new import ler_amostras
from apps.poscontrole.venda_recebida import receber_corpo

pytestmark = pytest.mark.django_db
URL = "/api/v1/integrations/poscontrole/"


class V3Falso:
    def __init__(self, respostas):
        self.respostas, self.lidos = respostas, []

    def listar(self, caminho, **params):
        self.lidos.append(caminho)
        resposta = self.respostas[caminho]
        if isinstance(resposta, Exception):
            raise resposta
        return resposta


def test_guarda_a_resposta_real_de_cada_endpoint(integracao):
    pedido = [{"Pedido": {"PedidoID": "77", "Itens": [{"InternalCode": "XB1"}]}}]
    falso = V3Falso({"/poscardapio/lstPedidos": pedido, "/prtcontrol/listPedidos": []})
    resumo = ler_amostras(integracao, cliente=falso)

    integracao.refresh_from_db()
    assert integracao.amostras_v3["/poscardapio/lstPedidos"]["resposta"] == pedido
    assert resumo == {"/poscardapio/lstPedidos": "1 registro(s)", "/prtcontrol/listPedidos": "0 registro(s)"}


def test_um_endpoint_fora_da_assinatura_nao_esconde_o_outro(integracao):
    """A assinatura do portal é por produto: a loja pode ter o cardápio e não a impressão."""
    falso = V3Falso({"/poscardapio/lstPedidos": PosControleErro("HTTP 401: subscription"),
                     "/prtcontrol/listPedidos": [{"x": 1}]})
    resumo = ler_amostras(integracao, cliente=falso)

    integracao.refresh_from_db()
    assert "401" in resumo["/poscardapio/lstPedidos"]
    assert integracao.amostras_v3["/prtcontrol/listPedidos"]["resposta"] == [{"x": 1}]
    assert "401" in integracao.amostras_v3["/poscardapio/lstPedidos"]["erro"]


def test_amostra_grande_e_cortada(integracao):
    """Uma lista de pedidos de um dia inteiro não cabe numa linha do banco."""
    muitos = [{"Pedido": {"PedidoID": str(n), "Obs": "x" * 200}} for n in range(500)]
    ler_amostras(integracao, cliente=V3Falso({"/poscardapio/lstPedidos": muitos, "/prtcontrol/listPedidos": []}))
    integracao.refresh_from_db()
    assert len(integracao.amostras_v3["/poscardapio/lstPedidos"]["resposta"]) == 5


def test_botao_testar_v3new(admin_client, integracao):
    falso = V3Falso({"/poscardapio/lstPedidos": [], "/prtcontrol/listPedidos": []})
    with mock.patch("apps.poscontrole.v3new.Cliente", return_value=falso):
        resposta = admin_client.post(f"{URL}{integracao.pk}/testar-v3new/")
    assert resposta.status_code == 200, resposta.content
    assert resposta.json()["/prtcontrol/listPedidos"] == "0 registro(s)"
    assert "amostras_v3" in admin_client.get(f"{URL}{integracao.pk}/").json()


def test_venda_com_saleStatus_que_nao_e_venda_nao_vira_pedido_pago(integracao, lanche, refri):
    """O schema da POS diz "1 - Venda" e deixa 2, 3 e 4 em branco: importar um
    desses como pago podia ser faturar venda cancelada."""
    [registro] = receber_corpo(integracao, [venda_pos("S2", SaleStatus="2")], VendaRecebida.ORIGEM_WEBHOOK)
    assert registro.situacao == VendaRecebida.SITUACAO_ERRO
    assert "SaleStatus" in registro.erro and registro.pedido_id is None


def test_venda_sem_saleStatus_continua_entrando(integracao, lanche, refri):
    venda = venda_pos("S0")
    del venda["Sale"]["SaleStatus"]
    [registro] = receber_corpo(integracao, [venda], VendaRecebida.ORIGEM_WEBHOOK)
    assert registro.situacao == VendaRecebida.SITUACAO_IMPORTADA, registro.erro
