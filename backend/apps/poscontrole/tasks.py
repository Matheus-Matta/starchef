"""As rodadas agendadas (`CELERY_BEAT_SCHEDULE`): vendas e catálogo.

Uma integração com problema (senha trocada, POS fora do ar) não pode parar as
outras: cada uma roda no próprio `try`, e o erro fica gravado nela.
"""
import logging

from celery import shared_task

from apps.poscontrole.busca import buscar_vendas, integracoes_ativas
from apps.poscontrole.catalogo import enviar_catalogo
from apps.poscontrole.cliente import PosControleErro
from apps.poscontrole.venda_formato import VendaInvalida

logger = logging.getLogger(__name__)


@shared_task(name="poscontrole.buscar_vendas", soft_time_limit=300, time_limit=360)
def buscar_vendas_de_todas():
    for integracao in integracoes_ativas(buscar_vendas=True):
        try:
            buscar_vendas(integracao)
        except (PosControleErro, VendaInvalida) as falha:
            logger.warning("POS Controle %s: busca de vendas falhou: %s", integracao.pk, falha)


@shared_task(name="poscontrole.enviar_catalogos", soft_time_limit=600, time_limit=660)
def enviar_catalogos():
    for integracao in integracoes_ativas():
        try:
            enviar_catalogo(integracao)
        except PosControleErro as falha:
            logger.warning("POS Controle %s: envio do catálogo falhou: %s", integracao.pk, falha)
