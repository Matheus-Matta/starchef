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
from apps.poscontrole.venda_recebida import receber_corpo

SOBREPOSICAO = timedelta(minutes=15)
#: Primeira busca, ou integração parada há muito: no máximo um dia por rodada.
JANELA_MAXIMA = timedelta(days=1)


def buscar_vendas(integracao, *, cliente=None, agora=None):
    """Devolve `{"importadas": n, "com_erro": n}` desta rodada."""
    agora = timezone.localtime(agora or timezone.now())
    inicio = (integracao.vendas_buscadas_ate or agora - JANELA_MAXIMA) - SOBREPOSICAO
    fim = min(agora, inicio + JANELA_MAXIMA)
    try:
        corpo = (cliente or Cliente(integracao)).vendas(timezone.localtime(inicio), fim)
    except PosControleErro as falha:
        Integracao.all_objects.filter(pk=integracao.pk).update(ultimo_erro=str(falha)[:2000])
        raise
    registros = receber_corpo(integracao, corpo or [], VendaRecebida.ORIGEM_BUSCA)
    Integracao.all_objects.filter(pk=integracao.pk).update(vendas_buscadas_ate=fim, ultimo_erro="")
    integracao.vendas_buscadas_ate = fim
    importadas = sum(1 for r in registros if r.situacao == VendaRecebida.SITUACAO_IMPORTADA)
    return {"importadas": importadas, "com_erro": len(registros) - importadas}


def integracoes_ativas(**filtro):
    return (Integracao.all_objects.filter(ativa=True, deleted_at__isnull=True, **filtro)
            .select_related("account", "restaurant", "operador"))
