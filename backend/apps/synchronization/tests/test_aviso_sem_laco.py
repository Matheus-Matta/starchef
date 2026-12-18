"""O aviso "tem novidade" não pode virar laço entre a loja e a nuvem.

Incidente de 18/12/2026: o RDS de produção ficou lento a ponto de o Django não
conseguir abrir conexão (`POST /webhook/ingest` em 500 depois de 10 s). Duas
falhas se multiplicavam:

* a loja respondia a TODO `SYNC_AVAILABLE` com um pedido, e a nuvem respondia
  ao pedido vazio com `SYNC_AVAILABLE {"pending": 0}`. Pergunta e resposta se
  alimentavam para sempre, umas quatro consultas por volta, e o `_puxar` da
  loja abria uma corrente nova a cada 10 s sem a anterior acabar;
* a descoberta de destinos fazia `.values_list("target_node_id").distinct()`
  herdando `Meta.ordering = ["sequence", "created_at"]`. O banco devolvia uma
  linha por EVENTO, não por loja: com 20 mil eventos na fila, a loja recebia
  20 mil avisos a cada 10 s — cada um abrindo mais uma corrente do laço acima.
"""
import json

import pytest
from channels.db import database_sync_to_async
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.restaurants.models import Restaurant
from apps.synchronization.constants import Direction, EventStatus, MessageType
from apps.synchronization.models import SyncEvent
from apps.synchronization.services import protocol
from apps.synchronization.tasks import dispatch as tarefa
from apps.synchronization.tests.conftest import conectado, ler
from apps.synchronization.tests.test_worker_loop import ConexaoFalsa, _worker


def _restaurantes(conta, quantos):
    for i in range(quantos):
        Restaurant.objects.create(account=conta, legal_name=f"L{i} LTDA", trade_name=f"L{i}")


@pytest.fixture
def avisos(monkeypatch):
    """Anota cada aviso em vez de mandá-lo ao Redis."""
    grupos = []
    monkeypatch.setattr(tarefa, "_avisar", lambda _camada, grupo: grupos.append(grupo) or True)
    return grupos


# ── a loja ──────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_loja_nao_responde_ao_nada_pendente_com_outro_pedido():
    """`pending: 0` é a resposta a um pedido; pedir de novo fecha o círculo."""
    conexao = ConexaoFalsa()
    await _worker()._tratar(conexao, MessageType.SYNC_AVAILABLE, {"message_id": "m"}, {"pending": 0})

    assert conexao.enviados == []


@pytest.mark.asyncio
async def test_loja_ainda_pede_quando_o_aviso_e_de_novidade():
    """O aviso do agendador e o da reconexão não trazem `pending`: esses pedem."""
    for payload in ({"message_type": MessageType.SYNC_AVAILABLE}, {"reason": "reconnect"}):
        conexao = ConexaoFalsa()
        await _worker()._tratar(conexao, MessageType.SYNC_AVAILABLE, {"message_id": "m"}, payload)

        assert [t for t, _p, _k in conexao.enviados] == [MessageType.SYNC_PULL_REQUEST]


# ── a nuvem ─────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
@pytest.mark.django_db(transaction=True)
async def test_pedido_sem_nada_pendente_fica_sem_resposta(como_nuvem, no_loja, no_nuvem):
    """Calar vale também para a loja na versão antiga, que pede a cada aviso."""
    await database_sync_to_async(
        SyncEvent.objects.filter(direction=Direction.OUTBOUND).delete
    )()
    com = await conectado(no_loja)
    await ler(com)

    envelope = protocol.build(
        MessageType.SYNC_PULL_REQUEST, source_node_id=no_loja.id,
        target_node_id=no_nuvem.id, account_id=no_loja.account_id, payload={},
    )
    await com.send_to(text_data=json.dumps(envelope, default=str))

    assert await com.receive_nothing(timeout=1)
    await com.disconnect()


# ── a descoberta na nuvem ───────────────────────────────────────────────────

@pytest.mark.django_db
def test_cada_loja_recebe_um_aviso_so_por_mais_eventos_que_tenha(como_nuvem, conta, no_loja, avisos):
    _restaurantes(conta, 4)
    assert SyncEvent.objects.filter(direction=Direction.OUTBOUND, target_node=no_loja).count() > 1

    tarefa.notify_pending_to_local_nodes()

    assert avisos == [no_loja.group_name]


@pytest.mark.django_db
def test_a_descoberta_nao_cresce_com_o_tamanho_da_fila(como_nuvem, conta, avisos):
    """Uma consulta por tique, não uma por evento pendente."""
    _restaurantes(conta, 2)
    with CaptureQueriesContext(connection) as pouca_fila:
        tarefa.notify_pending_to_local_nodes()

    _restaurantes(conta, 10)
    with CaptureQueriesContext(connection) as muita_fila:
        tarefa.notify_pending_to_local_nodes()

    assert len(muita_fila) == len(pouca_fila)


@pytest.mark.django_db
def test_loja_que_so_tem_retentativa_futura_nao_e_avisada(como_nuvem, conta, no_loja, avisos):
    """Avisar agora não adianta: o lote sairia vazio (`pending_for_target`)."""
    _restaurantes(conta, 2)
    SyncEvent.objects.filter(direction=Direction.OUTBOUND).update(
        status=EventStatus.FAILED, next_attempt_at=timezone.now() + timezone.timedelta(minutes=5)
    )

    tarefa.notify_pending_to_local_nodes()

    assert avisos == []


@pytest.mark.django_db
def test_loja_desativada_nao_e_avisada(como_nuvem, conta, no_loja, avisos):
    _restaurantes(conta, 2)
    no_loja.is_active = False
    no_loja.save(update_fields=["is_active"])

    tarefa.notify_pending_to_local_nodes()

    assert avisos == []
