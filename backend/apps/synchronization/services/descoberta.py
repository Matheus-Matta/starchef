"""Quem tem fila pronta para receber AGORA? Uma linha por destino.

A pergunta parte dos NÓS (poucas centenas) e não dos EVENTOS (milhões). Para
cada nó, o banco só precisa achar UM evento vivo no índice parcial
`sync_saida_viva_idx`, que começa por `target_node_id` — e para no primeiro.

A versão anterior partia dos eventos com `.values_list(...).distinct()` e
herdava `Meta.ordering = ["sequence", "created_at"]`. O Django põe a ordenação
dentro do DISTINCT, então o banco devolvia uma linha por EVENTO: ordenava a
fila inteira a cada 10 s, e a tarefa avisava a mesma loja uma vez por evento
pendente (incidente de 18/12/2026, `tests/test_aviso_sem_laco.py`).
"""
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from apps.synchronization.constants import Direction, EventStatus, NodeStatus


def destinos_com_fila_pronta(agora=None):
    """Nós que podem conectar e têm ao menos um evento que já pode sair.

    O filtro de `next_attempt_at` é o mesmo de `pending_for_target`: avisar
    uma loja cuja fila inteira está esperando a escada de retentativa só
    produziria um pedido respondido com lote vazio.
    """
    from apps.synchronization.models import SyncEvent, SyncNode

    agora = agora or timezone.now()
    pronto = SyncEvent.objects.filter(
        target_node=OuterRef("pk"),
        direction=Direction.OUTBOUND,
        status__in=[EventStatus.PENDING, EventStatus.FAILED],
    ).filter(Q(next_attempt_at__isnull=True) | Q(next_attempt_at__lte=agora))

    return list(
        SyncNode.objects.filter(is_active=True, status__in=list(NodeStatus.CONNECTABLE))
        .filter(Exists(pronto))
        .order_by()
    )
