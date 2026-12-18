"""Retenção: apaga o que já foi confirmado, e nada além disso."""
import logging

from celery import shared_task

from apps.core.rls import trabalho_de_plataforma
from apps.synchronization.services.uma_por_vez import uma_por_vez
from django.conf import settings

from apps.synchronization.services import guard, recovery

logger = logging.getLogger(__name__)


@shared_task(name="sync.prune_acknowledged_events", queue="sync.cleanup")
@uma_por_vez("sync.prune_acknowledged_events")
@trabalho_de_plataforma("retencao, que conta linhas de todas as contas")
def prune_acknowledged_events(dias=None):
    """Limpeza conservadora: só ACKNOWLEDGED e só depois da retenção.

    Um evento DEAD nunca é apagado por aqui. Ele é justamente o que alguém vai
    querer ler daqui a duas semanas.
    """
    if not guard.is_enabled():
        return 0

    retencao = dias or int(getattr(settings, "SYNC_RETENTION_DAYS", 30))
    apagados = recovery.prune(retencao)
    if apagados:
        logger.info("sync: %s evento(s) confirmados apagados (retenção %sd)", apagados, retencao)

    # A fila de ENTRADA não some, encolhe. A linha é o índice de deduplicação
    # e precisa durar mais que o conteúdo; o payload, não. Ver
    # `recovery.tombstone_inbound`.
    esvaziados = recovery.tombstone_inbound(retencao)
    if esvaziados:
        logger.info(
            "sync: payload de %s evento(s) de entrada esvaziado (retenção %sd); "
            "a linha fica para a deduplicação",
            esvaziados, retencao,
        )
    return apagados
