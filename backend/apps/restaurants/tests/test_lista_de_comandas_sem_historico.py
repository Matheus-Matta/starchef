"""A lista de comandas não pode custar o histórico inteiro dos cartões.

A comanda é reutilizável: o mesmo cartão acumula as anotações de todos os
clientes que já passaram por ele. A anotação do estado era um JOIN com essas
anotações + GROUP BY, então cada página (e a contagem da paginação) agregava a
tabela inteira. Numa loja com meses de venda isso dava 0,5 a 1,5 s de banco por
página de comandas, e piorava a cada dia — com o PDV relendo a lista inteira.
"""
import uuid
from decimal import Decimal

import pytest

from apps.menu.models import Product, ProductCategory
from apps.orders.command_items import launch_item
from apps.orders.models import CommandItem
from apps.restaurants.command_listing import anotar_estado
from apps.restaurants.models import Command

pytestmark = pytest.mark.django_db


@pytest.fixture
def produto(account, restaurant, branch):
    categoria = ProductCategory.objects.create(
        account=account, restaurant=restaurant, branch=branch, name="Lanches"
    )
    return Product.objects.create(
        account=account,
        restaurant=restaurant,
        branch=branch,
        category=categoria,
        name="X-Burger",
        internal_code=f"X{uuid.uuid4().hex[:6]}",
        sale_price=Decimal("25.00"),
        production_sector=Product.SECTOR_KITCHEN,
    )


def test_a_consulta_da_lista_nao_agrupa_o_historico():
    consulta = anotar_estado(Command.all_objects.all()).query

    assert consulta.group_by is None, (
        "a consulta principal voltou a agrupar: cada página agrega o histórico"
    )


def test_o_historico_do_cartao_nao_entra_na_conta(
    account, restaurant, branch, manager_user, produto
):
    """Três clientes antigos já cobrados + um atual com 2 itens: deve 2."""
    comanda = Command.objects.create(
        account=account, restaurant=restaurant, branch=branch, number=901
    )
    for _ in range(3):
        launch_item(command=comanda, product=produto, user=manager_user)
    CommandItem.all_objects.filter(command=comanda).update(
        command_status=CommandItem.STATUS_COBRADO
    )
    for _ in range(2):
        launch_item(command=comanda, product=produto, user=manager_user)

    linha = anotar_estado(Command.all_objects.filter(pk=comanda.pk)).get()

    assert linha.pendentes == 2
    assert linha.pendente_total == produto.current_price * 2
    assert linha.ordem_do_status is True


def test_cartao_sem_nada_pendente_e_livre(account, restaurant, branch):
    comanda = Command.objects.create(
        account=account, restaurant=restaurant, branch=branch, number=902
    )

    linha = anotar_estado(Command.all_objects.filter(pk=comanda.pk)).get()

    assert linha.pendentes == 0
    assert linha.pendente_total == Decimal("0.00")
    assert linha.ordem_do_status is False
