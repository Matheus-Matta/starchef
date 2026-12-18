"""Tarefa periódica: fila endereçada a nó que não responde tem prazo.

No dia a dia não acha nada, e é esse o resultado esperado — como a rede de
segurança das triggers. Ela existe para o dia em que uma loja rematricular e
deixar a carga inteira endereçada a uma ficha que ninguém mais usa.
"""
import logging

from celery import shared_task

from apps.core.rls import trabalho_de_plataforma
from apps.synchronization.services.uma_por_vez import uma_por_vez
from apps.synchronization.services import guard, staleness

logger = logging.getLogger(__name__)


@shared_task(name="sync.expire_stale_queues", queue="sync.cleanup")
@uma_por_vez("sync.expire_stale_queues")
@trabalho_de_plataforma("expira filas orfas de qualquer conta")
def expire_stale_queues():
    if not guard.is_enabled():
        return {}
    return staleness.expirar_filas()
