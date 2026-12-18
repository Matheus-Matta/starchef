"""Uma execução por vez de cada periódica, em TODAS as máquinas do banco.

O beat dispara no relógio, esteja a execução anterior terminada ou não. Com a
descoberta de destinos levando 60 s e o tique a cada 10 s, cada processo livre
do worker pegava um tique novo, e as execuções se empilhavam no mesmo banco —
que ficava mais lento, o que alongava cada execução e empilhava mais
(incidente de 18/12/2026).

A trava é um *advisory lock* do PostgreSQL, e não uma chave no Redis, porque
o banco é a única coisa que todas as VPS compartilham: o Redis é de cada uma.
De brinde, quem solta a trava de um processo morto (SIGKILL do `time_limit`,
container derrubado) é o próprio banco, ao fechar a conexão — não há prazo de
validade para errar.

Fora do PostgreSQL (SQLite: desenvolvimento e testes) não há trava: são uma
máquina e um processo só.
"""
import functools
import hashlib
import logging
from contextlib import contextmanager

from django.db import DatabaseError, connection

logger = logging.getLogger(__name__)


def _chave(nome):
    """Um bigint estável por nome; o espaço é o do banco inteiro."""
    resumo = hashlib.sha256(f"starchef.uma_por_vez:{nome}".encode()).digest()
    return int.from_bytes(resumo[:8], "big", signed=True)


@contextmanager
def trava(nome):
    """Entrega `True` se esta execução é a única; `False` se outra já roda."""
    if connection.vendor != "postgresql":
        yield True
        return

    chave = _chave(nome)
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(%s)", [chave])
        obtida = bool(cursor.fetchone()[0])
    try:
        yield obtida
    finally:
        if obtida:
            _soltar(nome, chave)


def _soltar(nome, chave):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_unlock(%s)", [chave])
    except DatabaseError:
        # Conexão caída: o banco já soltou a trava junto com a sessão. Não
        # pode virar exceção aqui, senão esconde o erro que derrubou a tarefa.
        logger.warning("uma_por_vez: não soltei a trava de %s; a conexão caiu.", nome)


def uma_por_vez(nome):
    """Decorador: o tique que acha a trava ocupada sai sem fazer nada.

    Perder o tique não custa nada — a periódica é idempotente, e a próxima faz
    o que esta faria. Rodar em dobro custa o banco.
    """
    def decorador(funcao):
        @functools.wraps(funcao)
        def embrulho(*args, **kwargs):
            with trava(nome) as obtida:
                if not obtida:
                    logger.info("uma_por_vez: %s ainda está rodando; este tique sai.", nome)
                    return None
                return funcao(*args, **kwargs)

        embrulho.uma_por_vez = nome
        return embrulho

    return decorador
