"""A busca periódica de vendas: a rede de segurança do webhook.

A POS Controle não documenta webhook; o que ela documenta é `GET /sales` por
período. A busca relê sempre os últimos 15 minutos já lidos (a venda que a POS
gravou com atraso) — sem risco, porque a venda já importada é reconhecida pelo
SaleID e não entra de novo.
"""
from datetime import timedelta

from django.utils import timezone

from apps.poscontrole.cliente import Cliente, PosControleErro
from apps.poscontrole.models import Integracao, VendaRecebida
from apps.poscontrole.venda_cancelada import cancelar
from apps.poscontrole.venda_formato import VendaInvalida, vendas_do_corpo
from apps.poscontrole.venda_recebida import importar

SOBREPOSICAO = timedelta(minutes=15)
#: Primeira busca, ou integração parada há muito: no máximo um dia por rodada.
JANELA_MAXIMA = timedelta(days=1)


def buscar_vendas(integracao, *, cliente=None, agora=None):
    """Devolve `{"importadas": n, "com_erro": n, "canceladas": n}` desta rodada."""
    agora = timezone.localtime(agora or timezone.now())
    inicio = (integracao.vendas_buscadas_ate or agora - JANELA_MAXIMA) - SOBREPOSICAO
    fim = min(agora, inicio + JANELA_MAXIMA)
    cliente = cliente or Cliente(integracao)
    try:
        corpo = cliente.vendas(timezone.localtime(inicio), fim)
        canceladas = cliente.canceladas(timezone.localtime(inicio), fim)
    except PosControleErro as falha:
        Integracao.all_objects.filter(pk=integracao.pk).update(ultimo_erro=str(falha)[:2000])
        raise
    registros, recusadas, canceladas_agora = [], [], 0
    # O cancelamento ANTES da venda: a mesma rodada pode trazer a venda nas
    # duas listas, e ela não pode nascer paga (estoque baixando) para morrer
    # em seguida.
    for venda in vendas_do_corpo(canceladas or []):
        try:
            canceladas_agora += cancelar(integracao, venda)
        except VendaInvalida as falha:
            recusadas.append(" ".join(falha.messages))
    for venda in vendas_do_corpo(corpo or []):
        # Uma venda por vez: a que nem tem SaleID (não dá para registrar)
        # derrubava a rodada, o cursor não andava e a busca ficava presa nela.
        try:
            registros.append(importar(integracao, venda, VendaRecebida.ORIGEM_BUSCA))
        except VendaInvalida as falha:
            recusadas.append(" ".join(falha.messages))
    erro = f"{len(recusadas)} venda(s) da POS recusada(s): {recusadas[0]}" if recusadas else ""
    Integracao.all_objects.filter(pk=integracao.pk).update(vendas_buscadas_ate=fim, ultimo_erro=erro[:2000])
    integracao.vendas_buscadas_ate = fim
    # Só as que entraram NESTA rodada: a releitura dos 15 minutos traz de novo
    # vendas já importadas, e o aviso do botão as contava outra vez.
    importadas = sum(1 for r in registros if r.situacao == VendaRecebida.SITUACAO_IMPORTADA and r.tentada_agora)
    com_erro = sum(1 for r in registros if r.situacao == VendaRecebida.SITUACAO_ERRO) + len(recusadas)
    return {"importadas": importadas, "com_erro": com_erro, "canceladas": canceladas_agora}


def integracoes_ativas(**filtro):
    return (Integracao.all_objects.filter(ativa=True, deleted_at__isnull=True, **filtro)
            .select_related("account", "restaurant", "operador"))
