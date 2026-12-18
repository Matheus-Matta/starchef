"""Uma periódica da sincronização nunca roda duas vezes ao mesmo tempo.

O `expires` do beat (`config/settings/agenda.py`) descarta o tique VELHO, mas
não impede dois tiques simultâneos: com a consulta de descoberta levando 60 s
e o beat disparando a cada 10 s, cada processo livre do worker pegava um tique
novo e as execuções se empilhavam no RDS (incidente de 18/12/2026). A trava
fica no PostgreSQL porque ele é a única coisa que todas as VPS compartilham.
"""
import threading

import pytest
from celery import current_app
from django.db import connection, connections

from apps.synchronization.services import uma_por_vez
from config.settings.sync import SYNC_BEAT_SCHEDULE

#: Ficam fora, com motivo: `apply_pending_events` também é chamada pelo
#: consumer com eventos específicos, e pular essa chamada atrasaria a venda
#: até o próximo tique; a aplicação já trava por entidade.
SEM_TRAVA = {"sync.apply_pending_events"}


def test_toda_periodica_da_sincronizacao_roda_uma_por_vez():
    import apps.synchronization.tasks  # noqa: F401  (registra as tarefas)

    sem = [
        entrada["task"] for entrada in SYNC_BEAT_SCHEDULE.values()
        if entrada["task"] not in SEM_TRAVA
        and not getattr(current_app.tasks[entrada["task"]].run, "uma_por_vez", None)
    ]
    assert sem == []


def test_tique_que_encontra_a_trava_ocupada_sai_sem_rodar(monkeypatch):
    rodou = []

    @uma_por_vez.uma_por_vez("teste.ocupada")
    def tarefa():
        rodou.append(1)
        return 7

    from contextlib import contextmanager

    @contextmanager
    def ocupada(_nome):
        yield False

    monkeypatch.setattr(uma_por_vez, "trava", ocupada)
    assert tarefa() is None
    assert rodou == []


@pytest.mark.django_db
def test_tique_com_a_trava_livre_roda_normalmente():
    @uma_por_vez.uma_por_vez("teste.livre")
    def tarefa():
        return 7

    assert tarefa() == 7


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(connection.vendor != "postgresql",
                    reason="a trava entre conexões é do PostgreSQL")
def test_segunda_conexao_nao_pega_a_trava_da_primeira_e_pega_depois():
    """Duas conexões = dois processos, ou duas VPS, no mesmo banco."""
    pegou, pode_soltar, soltou = threading.Event(), threading.Event(), threading.Event()
    resultado = {}

    def primeira():
        try:
            with uma_por_vez.trava("teste.pg") as obtida:
                resultado["primeira"] = obtida
                pegou.set()
                pode_soltar.wait(10)
        finally:
            connections.close_all()
            soltou.set()

    fio = threading.Thread(target=primeira)
    fio.start()
    assert pegou.wait(10)
    with uma_por_vez.trava("teste.pg") as obtida:
        resultado["durante"] = obtida
    pode_soltar.set()
    assert soltou.wait(10)
    fio.join(10)
    with uma_por_vez.trava("teste.pg") as obtida:
        resultado["depois"] = obtida

    assert resultado == {"primeira": True, "durante": False, "depois": True}
