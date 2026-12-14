"""Emitir de uma vez a NFC-e dos pedidos pagos que ficaram sem nota.

O lote vai para o worker (`apps/invoices/emissao_em_lote.py`); aqui o Celery
roda na hora e o `on_commit` é executado, como no servidor.
"""
import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.bulk_jobs.models import BulkJob
from apps.invoices.models import Invoice
from apps.invoices.tests.test_modo_de_emissao_da_nota import _loja, _pedido_pago
from apps.orders.models import Order
from apps.orders.services import create_order
from apps.printers.models import PrintJob
from apps.restaurants.emissao_da_nota import AO_IMPRIMIR

pytestmark = pytest.mark.django_db

URL = "/api/v1/orders/bulk-emit-invoice/"


@pytest.fixture
def loja(account, restaurant, branch, manager_user):
    """Loja no "ao confirmar a impressão": as vendas nascem pagas e sem nota."""
    _loja(account, restaurant, branch, manager_user, AO_IMPRIMIR)


def _pago(account, restaurant, branch, user, capture):
    return _pedido_pago(account, restaurant, branch, user, capture)


def _emitir(admin_client, capture, ids):
    with capture(execute=True):
        return admin_client.post(URL, {"ids": [str(i) for i in ids]}, format="json")


def test_lote_emite_a_nota_dos_pedidos_pagos_sem_nota(
    loja, admin_client, django_capture_on_commit_callbacks, account, restaurant, branch, manager_user
):
    """O caso que pediu a função: vendas sem nota emitidas depois, todas juntas."""
    capture = django_capture_on_commit_callbacks
    pedidos = [_pago(account, restaurant, branch, manager_user, capture) for _ in range(2)]
    assert not Invoice.all_objects.filter(order__in=pedidos).exists()

    resposta = _emitir(admin_client, capture, [p.pk for p in pedidos])

    assert resposta.status_code == 202, resposta.data
    job = BulkJob.all_objects.get(pk=resposta.data["id"])
    assert job.status == BulkJob.DONE, job.result
    assert job.result["emitted"] == 2
    assert Invoice.all_objects.filter(order__in=pedidos, status=Invoice.STATUS_ISSUED).count() == 2


def test_lote_nao_imprime_danfe_sozinho_de_venda_antiga(
    loja, admin_client, django_capture_on_commit_callbacks, account, restaurant, branch, manager_user
):
    """Emitir a nota de ontem não pode soltar um cupom na impressora do balcão agora.

    A autorização costuma chegar DEPOIS (webhook, consulta), e esses caminhos
    criam o DANFE (`ensure_fiscal_print_job`). O trabalho precisa nascer manual:
    o agente local não o pega sozinho, e quem quiser o papel imprime pelo pedido.
    """
    from apps.invoices.services import ensure_fiscal_print_job

    capture = django_capture_on_commit_callbacks
    pedido = _pago(account, restaurant, branch, manager_user, capture)
    _emitir(admin_client, capture, [pedido.pk])

    ensure_fiscal_print_job(Invoice.all_objects.get(order=pedido))

    danfes = PrintJob.all_objects.filter(order=pedido, job_type=PrintJob.TYPE_FISCAL)
    assert danfes.exists()
    assert all(job.payload["manual_only"] is True for job in danfes)


def test_lote_pula_quem_ja_tem_nota_e_recusa_pedido_nao_pago(
    loja, admin_client, django_capture_on_commit_callbacks, account, restaurant, branch, manager_user
):
    """Clicar duas vezes no lote não pode gerar a segunda nota da mesma venda."""
    capture = django_capture_on_commit_callbacks
    pago = _pago(account, restaurant, branch, manager_user, capture)
    aberto = create_order(restaurant=restaurant, branch=branch, order_type=Order.TYPE_COUNTER, user=manager_user)
    _emitir(admin_client, capture, [pago.pk])

    resposta = _emitir(admin_client, capture, [pago.pk, aberto.pk])

    job = BulkJob.all_objects.get(pk=resposta.data["id"])
    assert job.result["skipped_issued"] == 1
    assert job.result["failed"] == 1
    assert job.result["errors"][0]["message"] == "O pedido não está pago."
    assert Invoice.all_objects.filter(order=pago).count() == 1


@pytest.mark.parametrize("ids", [[], [f"00000000-0000-0000-0000-{i:012d}" for i in range(101)]])
def test_lote_vazio_ou_acima_do_limite_e_recusado(admin_client, ids):
    resposta = admin_client.post(URL, {"ids": ids}, format="json")

    assert resposta.status_code == 400


def test_enfileirar_confere_os_pedidos_numa_consulta_so(
    loja, admin_client, django_capture_on_commit_callbacks, account, restaurant, branch, manager_user
):
    """A requisição só enfileira: 100 pedidos custam o mesmo que 1 (sem SEFAZ nela)."""
    um = [_pago(account, restaurant, branch, manager_user, django_capture_on_commit_callbacks).pk]
    cem = um + [f"00000000-0000-0000-0000-{i:012d}" for i in range(99)]

    contagens = []
    for ids in (um, cem):
        with CaptureQueriesContext(connection) as consultas:
            admin_client.post(URL, {"ids": [str(i) for i in ids]}, format="json")
        contagens.append(len(consultas))

    assert contagens[0] == contagens[1]


def test_filtro_sem_nfce_lista_so_os_pagos_sem_nota(
    loja, admin_client, django_capture_on_commit_callbacks, account, restaurant, branch, manager_user
):
    capture = django_capture_on_commit_callbacks
    sem_nota = _pago(account, restaurant, branch, manager_user, capture)
    com_nota = _pago(account, restaurant, branch, manager_user, capture)
    create_order(restaurant=restaurant, branch=branch, order_type=Order.TYPE_COUNTER, user=manager_user)
    _emitir(admin_client, capture, [com_nota.pk])

    resposta = admin_client.get("/api/v1/orders/", {"sem_nfce": "true"})

    assert resposta.status_code == 200
    linhas = resposta.data["results"] if isinstance(resposta.data, dict) else resposta.data
    assert [linha["id"] for linha in linhas] == [str(sem_nota.pk)]
