"""A migração que liga os cadastros "da conta toda" aos restaurantes.

Roda a função da migração `menu/0014` contra os models atuais: os campos são
os mesmos do estado histórico, e é a regra de quem fica com o quê que importa.
"""
import datetime
import importlib
import uuid

import pytest
from django.apps import apps

from apps.core.tests.vinculo_apoio import armazem, entrada, vinculados
from apps.invoices.models import FiscalProfile
from apps.menu.models import Ingredient, Product, ProductAddon, ProductCategory
from apps.restaurants.models import Restaurant
from apps.stock.models import Supplier

pytestmark = pytest.mark.django_db
migracao = importlib.import_module("apps.menu.migrations.0014_vinculo_restaurantes_dados")


@pytest.fixture
def a_mais_antigo(restaurant, vizinho):
    """`restaurant` (A) nasceu antes do vizinho (B), com folga."""
    Restaurant.all_objects.filter(pk=restaurant.pk).update(
        created_at=vizinho.created_at - datetime.timedelta(days=30)
    )
    return restaurant


def _produto(account, restaurante, **extra):
    return Product.objects.create(
        account=account, restaurant=restaurante, name=f"P{uuid.uuid4().hex[:6]}",
        internal_code=f"P{uuid.uuid4().hex[:6]}", sale_price="10.00", **extra,
    )


def _rodar():
    migracao.vincular(apps, None)


def test_sem_dono_e_sem_uso_vai_para_o_restaurante_mais_antigo(account, a_mais_antigo, vizinho):
    sal = Ingredient.objects.create(account=account, restaurant=None, name="Sal")
    _rodar()
    sal.refresh_from_db()
    assert sal.restaurant_id == a_mais_antigo.id
    assert vinculados(sal) == {a_mais_antigo.id}


def test_categoria_de_produto_vendido_nos_dois_fica_nos_dois(account, a_mais_antigo, vizinho):
    """Sem o vínculo do B, o X-Burger perderia a categoria no PDV do B."""
    lanches = ProductCategory.objects.create(account=account, restaurant=None, name="Lanches")
    _produto(account, vizinho, category=lanches)
    _rodar()
    assert vinculados(lanches) == {a_mais_antigo.id, vizinho.id}


def test_perfil_fiscal_e_adicional_usados_so_pelo_b_ganham_o_b(account, a_mais_antigo, vizinho):
    perfil = FiscalProfile.objects.create(account=account, restaurant=None, name="Bebida")
    bacon = ProductAddon.objects.create(account=account, restaurant=None, name="Bacon")
    bacon.products.add(_produto(account, vizinho, fiscal_profile=perfil))
    _rodar()
    assert vinculados(perfil) == {a_mais_antigo.id, vizinho.id}
    assert vinculados(bacon) == {a_mais_antigo.id, vizinho.id}


def test_insumo_com_estoque_no_b_ganha_o_b(account, a_mais_antigo, vizinho, manager_user):
    farinha = Ingredient.objects.create(account=account, restaurant=None, name="Farinha")
    entrada(account, armazem(account, vizinho, "Estoque B"), farinha, "3", manager_user)
    _rodar()
    assert vinculados(farinha) == {a_mais_antigo.id, vizinho.id}


def test_quem_ja_tinha_dono_continua_com_ele(account, a_mais_antigo, vizinho):
    """O dono antigo era o B: ligar ao A daria ao gerente do A o que é do B."""
    do_b = Supplier.objects.create(account=account, restaurant=vizinho, name="Atacadao")
    _rodar()
    do_b.refresh_from_db()
    assert do_b.restaurant_id == vizinho.id
    assert vinculados(do_b) == {vizinho.id}


def test_rodar_de_novo_nao_duplica_nem_muda_nada(account, a_mais_antigo, vizinho):
    """A loja e a nuvem rodam a mesma migração; reaplicar tem de ser inofensivo."""
    sal = Ingredient.objects.create(account=account, restaurant=None, name="Sal")
    _rodar()
    _rodar()
    assert vinculados(sal) == {a_mais_antigo.id}
