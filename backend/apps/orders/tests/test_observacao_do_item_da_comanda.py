"""Observação do item da comanda editada DEPOIS do lançamento.

O PDV lança o produto direto, sem abrir a tela de observação; o "sem cebola"
entra editando a linha. Só enquanto o item não foi para a cozinha: depois o
papel já saiu, e mudar a observação aqui ninguém leria.
"""
import pytest

from apps.orders.command_items import launch_item
from apps.orders.models import CommandItem
from apps.restaurants.models import Command

pytestmark = pytest.mark.django_db


@pytest.fixture
def anotacao(contexto_tenant, account, restaurant, branch, manager_user, produto):
    comanda = Command.objects.create(account=account, restaurant=restaurant, branch=branch, number=61)
    return comanda, launch_item(command=comanda, product=produto, user=manager_user, quantity=1)


def _editar(cliente, comanda, item, nota):
    return cliente.patch(f"/api/v1/commands/{comanda.pk}/items/{item.pk}/note/", {"customer_note": nota}, format="json")


def test_item_pendente_recebe_a_observacao(api_client, anotacao):
    comanda, item = anotacao

    resposta = _editar(api_client, comanda, item, "  sem cebola ")

    assert resposta.status_code == 200, resposta.content
    item.refresh_from_db()
    assert item.customer_note == "sem cebola"


def test_item_ja_na_cozinha_nao_muda(api_client, anotacao):
    comanda, item = anotacao
    CommandItem.all_objects.filter(pk=item.pk).update(status=CommandItem.STATUS_SENT)

    resposta = _editar(api_client, comanda, item, "sem cebola")

    assert resposta.status_code == 400
    item.refresh_from_db()
    assert item.customer_note == ""
