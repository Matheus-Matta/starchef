"""Toda conexão com o banco diz de qual processo e de qual máquina veio.

No incidente de 18/12/2026 o RDS tinha 34 sessões ativas e duas cópias da
mesma consulta lenta, e nada no `pg_stat_activity` dizia se eram do web, do
worker ou do beat, nem de qual VPS. O `application_name` responde isso.
"""
import socket
import sys

import pytest

from config.settings.base import build_database_settings


def _nome(monkeypatch, argv):
    monkeypatch.setattr(sys, "argv", argv)
    monkeypatch.delenv("POSTGRES_APPLICATION_NAME", raising=False)
    return build_database_settings(False)["DATABASES"]["default"]["OPTIONS"]["application_name"]


@pytest.mark.parametrize(("argv", "processo"), [
    (["/usr/local/bin/gunicorn", "config.asgi:application"], "web"),
    (["/usr/local/bin/celery", "-A", "config", "worker"], "celery"),
    (["/usr/local/bin/celery", "-A", "config", "beat"], "beat"),
    (["manage.py", "sync_worker"], "sync_worker"),
])
def test_o_nome_da_conexao_separa_processo_e_maquina(monkeypatch, argv, processo):
    assert _nome(monkeypatch, argv) == f"starchef-{processo}-{socket.gethostname()}"[:63]


def test_o_nome_cabe_no_limite_do_postgres(monkeypatch):
    monkeypatch.setattr(socket, "gethostname", lambda: "h" * 200)
    assert len(_nome(monkeypatch, ["gunicorn"])) == 63


def test_a_instalacao_pode_dar_o_proprio_nome(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["gunicorn"])
    monkeypatch.setenv("POSTGRES_APPLICATION_NAME", "vps-3-web")
    opcoes = build_database_settings(False)["DATABASES"]["default"]["OPTIONS"]
    assert opcoes["application_name"] == "vps-3-web"
