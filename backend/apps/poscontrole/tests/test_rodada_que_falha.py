"""Uma falha no meio da rodada não pode perder o que já foi feito, nem parar as outras lojas."""
import pytest
from celery.exceptions import SoftTimeLimitExceeded
from django.core.exceptions import ValidationError
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.menu.models import Product
from apps.poscontrole import tasks
from apps.poscontrole.busca import buscar_vendas
from apps.poscontrole.catalogo import enviar_catalogo
from apps.poscontrole.cliente import PosControleErro
from apps.poscontrole.models import Integracao, VendaRecebida, Vinculo
from apps.poscontrole.tests.conftest import ClienteFalso, venda_pos
from apps.poscontrole.venda_recebida import receber_corpo

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("falha", [PosControleErro("caiu"), SoftTimeLimitExceeded()])
def test_o_lote_ja_aceito_pela_pos_guarda_os_ids(integracao, account, restaurant, falha):
    """A queda no 2º lote desfazia os ids do 1º: a rodada seguinte criava 20 produtos repetidos na POS."""
    for n in range(25):
        Product.objects.create(account=account, restaurant=restaurant, name=f"P{n:02d}",
                               internal_code=f"C{n}", sale_price="1.00")

    class CaiNoSegundo(ClienteFalso):
        def enviar(self, caminho, corpo):
            if len(self.envios) == 1:
                raise falha
            return super().enviar(caminho, corpo)

    with pytest.raises(type(falha)):
        enviar_catalogo(integracao, cliente=CaiNoSegundo())
    assert Vinculo.objects.filter(integracao=integracao).exclude(externo_id="").count() == 20
    assert Integracao.all_objects.get(pk=integracao.pk).ultimo_erro

    cliente = ClienteFalso()
    enviar_catalogo(integracao, cliente=cliente)
    assert [len(corpo) for _, corpo in cliente.envios] == [5]


def test_cancelamento_recusado_nao_prende_a_busca(integracao, lanche, refri, monkeypatch):
    """A nota que não pode ser cancelada derrubava a rodada: o cursor não andava e nenhuma venda nova entrava."""
    [registro] = receber_corpo(integracao, [venda_pos("K1")], VendaRecebida.ORIGEM_WEBHOOK)

    def recusa(*args, **kwargs):
        raise ValidationError("O prazo de cancelamento da NFC-e passou.")

    monkeypatch.setattr("apps.orders.services.cancel_order", recusa)
    resumo = buscar_vendas(integracao, cliente=ClienteFalso(vendas=[venda_pos("K2")]).com_canceladas(venda_pos("K1")))

    assert resumo == {"importadas": 1, "com_erro": 1, "canceladas": 0}
    registro.refresh_from_db()
    assert registro.situacao == VendaRecebida.SITUACAO_IMPORTADA and "prazo" in registro.erro


@pytest.mark.parametrize("tarefa, funcao", [
    (tasks.buscar_vendas_de_todas, "buscar_vendas"), (tasks.enviar_catalogos, "enviar_catalogo")])
def test_erro_inesperado_de_uma_loja_nao_para_as_outras(monkeypatch, tarefa, funcao):
    vistas = []

    def executar(integracao):
        vistas.append(integracao.pk)
        if integracao.pk == 1:
            raise KeyError("resposta fora do formato")

    lojas = [type("Loja", (), {"pk": n})() for n in (1, 2)]
    monkeypatch.setattr(tasks, "integracoes_ativas", lambda **filtro: lojas)
    monkeypatch.setattr(tasks, funcao, executar)
    tarefa()
    assert vistas == [1, 2]


def test_tempo_esgotado_encerra_a_rodada(monkeypatch):
    def executar(integracao):
        raise SoftTimeLimitExceeded()

    monkeypatch.setattr(tasks, "integracoes_ativas", lambda **filtro: [type("Loja", (), {"pk": 1})()])
    monkeypatch.setattr(tasks, "buscar_vendas", executar)
    with pytest.raises(SoftTimeLimitExceeded):
        tasks.buscar_vendas_de_todas()


@pytest.mark.skipif(connection.vendor != "postgresql", reason="o SQLite não tem trava de linha")
def test_o_envio_do_catalogo_nao_segura_a_venda_do_webhook(integracao, lanche):
    """FOR UPDATE na integração fazia a venda e a cobrança esperarem o envio inteiro (minutos)."""
    with CaptureQueriesContext(connection) as consultas:
        enviar_catalogo(integracao, cliente=ClienteFalso())
    travas = [c["sql"] for c in consultas if 'FROM "poscontrole_integracao"' in c["sql"] and " FOR " in c["sql"]]
    assert travas and all("FOR NO KEY UPDATE" in sql for sql in travas)
