"""Cadastro reutilizável aparece só nos restaurantes vinculados a ele.

Categoria, adicional, insumo, fornecedor e perfil fiscal eram "da conta toda":
o gerente do Restaurante A via os do B. Ver `core/vinculo_restaurantes.py`.
"""
import pytest

from apps.core.tests.vinculo_apoio import armazem, entrada, ids, linhas, vinculados
from apps.invoices.models import FiscalProfile
from apps.menu.models import Ingredient, ProductAddon, ProductCategory
from apps.stock.models import Supplier

pytestmark = pytest.mark.django_db

CADASTROS = [
    (ProductCategory, "/api/v1/menu/categories/"),
    (ProductAddon, "/api/v1/menu/addons/"),
    (Ingredient, "/api/v1/menu/ingredients/"),
    (Supplier, "/api/v1/stock/suppliers/"),
    (FiscalProfile, "/api/v1/fiscal/profiles/"),
]


def _tres(model, account, a, b):
    """Um só do A, um só do B e um dos dois."""
    so_a = model.objects.create(account=account, restaurant=a, name="So do A")
    so_b = model.objects.create(account=account, restaurant=b, name="So do B")
    dos_dois = model.objects.create(account=account, restaurant=a, name="Dos dois")
    dos_dois.restaurants.add(b)
    return str(so_a.id), str(so_b.id), str(dos_dois.id)


@pytest.mark.parametrize("model,url", CADASTROS)
def test_gerente_ve_so_o_que_esta_vinculado_ao_proprio_restaurante(
    model, url, api_client, account, restaurant, vizinho, modulos
):
    """O gerente do A listava também o cadastro que só o B usa."""
    so_a, so_b, dos_dois = _tres(model, account, restaurant, vizinho)
    assert ids(api_client.get(url)) == {so_a, dos_dois}


@pytest.mark.parametrize("model,url", CADASTROS)
def test_admin_ve_tudo_em_todos_e_so_a_unidade_quando_escolhe(
    model, url, admin_client, account, restaurant, vizinho, modulos
):
    so_a, so_b, dos_dois = _tres(model, account, restaurant, vizinho)
    assert ids(admin_client.get(url)) == {so_a, so_b, dos_dois}
    assert ids(admin_client.get(url, {"restaurant": str(vizinho.id)})) == {so_b, dos_dois}


def test_gerente_cria_e_o_cadastro_nasce_so_no_restaurante_dele(api_client, restaurant, vizinho, modulos):
    """Só o admin escolhe onde o cadastro vale; pedir o vizinho é recusado."""
    url = "/api/v1/menu/ingredients/"
    vizinho_pedido = api_client.post(url, {"name": "Sal", "restaurants": [str(vizinho.id)]}, format="json")
    assert vizinho_pedido.status_code == 400
    assert not Ingredient.all_objects.filter(name="Sal").exists()

    resp = api_client.post(url, {"name": "Sal", "unit": "kg"}, format="json")
    assert resp.status_code == 201, resp.data
    sal = Ingredient.all_objects.get(pk=resp.data["id"])
    assert sal.restaurant_id == restaurant.id
    assert vinculados(sal) == {restaurant.id}


def test_admin_escolhe_varios_restaurantes_ao_criar(admin_client, restaurant, vizinho, modulos):
    resp = admin_client.post(
        "/api/v1/fiscal/profiles/",
        {"name": "Bebida", "restaurants": [str(restaurant.id), str(vizinho.id)]}, format="json",
    )
    assert resp.status_code == 201, resp.data
    perfil = FiscalProfile.all_objects.get(pk=resp.data["id"])
    assert vinculados(perfil) == {restaurant.id, vizinho.id}


def test_admin_em_todos_sem_lista_cria_no_restaurante_mais_antigo(admin_user, account, restaurant, vizinho, modulos):
    """Sem dono nem vínculo o cadastro ficaria invisível para todo gerente."""
    from conftest import _authenticated_client

    admin_user.profile.restaurant = None
    admin_user.profile.save(update_fields=["restaurant"])
    resp = _authenticated_client(admin_user).post("/api/v1/menu/categories/", {"name": "Lanches"}, format="json")
    assert resp.status_code == 201, resp.data
    assert vinculados(ProductCategory.all_objects.get(pk=resp.data["id"])) == {restaurant.id}


def test_gerente_ao_editar_nao_tira_o_cadastro_do_vizinho(api_client, account, restaurant, vizinho, modulos):
    _, _, dos_dois = _tres(Ingredient, account, restaurant, vizinho)
    resp = api_client.patch(
        f"/api/v1/menu/ingredients/{dos_dois}/", {"name": "Farinha", "restaurants": [str(restaurant.id)]},
        format="json",
    )
    assert resp.status_code == 200, resp.data
    assert len(vinculados(Ingredient.all_objects.get(pk=dos_dois))) == 2


def _farinha_com_estoque_nos_dois(account, restaurant, vizinho, operador):
    farinha = Ingredient.objects.create(account=account, restaurant=restaurant, name="Farinha", unit="kg")
    farinha.restaurants.add(vizinho)
    entrada(account, armazem(account, restaurant, "Estoque A"), farinha, "10", operador)
    entrada(account, armazem(account, vizinho, "Estoque B"), farinha, "50", operador)
    return str(farinha.id)


def _saldo(resposta, farinha):
    return next(linha["current_stock"] for linha in linhas(resposta) if str(linha["id"]) == farinha)


def test_saldo_do_insumo_e_so_dos_armazens_do_restaurante(
    api_client, admin_client, manager_user, account, restaurant, vizinho, modulos
):
    """O saldo somava a conta inteira: o gerente do A via 60 kg, 50 do vizinho."""
    farinha = _farinha_com_estoque_nos_dois(account, restaurant, vizinho, manager_user)
    url = "/api/v1/menu/ingredients/"
    assert _saldo(api_client.get(url), farinha) == 10.0
    assert _saldo(admin_client.get(url), farinha) == 60.0
    assert _saldo(admin_client.get(url, {"restaurant": str(vizinho.id)}), farinha) == 50.0


def test_posicao_de_estoque_do_gerente_nao_lista_insumo_do_vizinho(
    api_client, account, restaurant, vizinho, modulos
):
    so_a, so_b, dos_dois = _tres(Ingredient, account, restaurant, vizinho)
    resp = api_client.get("/api/v1/stock/positions/")
    assert resp.status_code == 200, resp.data
    assert {linha["ingredient_id"] for linha in resp.data["positions"]} == {so_a, dos_dois}


def test_estoque_no_armazem_do_b_vincula_o_insumo_ao_b(account, restaurant, vizinho, manager_user):
    """A nota do B caía num insumo só do A: o saldo entrava no B e o gerente
    do B não via o insumo nem na lista nem na posição de estoque."""
    sal = Ingredient.objects.create(account=account, restaurant=restaurant, name="Sal", unit="kg")
    entrada(account, armazem(account, vizinho, "Estoque B"), sal, "5", manager_user)
    assert vinculados(sal) == {restaurant.id, vizinho.id}


def test_produto_do_b_leva_a_categoria_e_o_perfil_fiscal_para_o_b(account, restaurant, vizinho):
    """O admin em "Todos" punha o X-Burger do B na categoria que só o A tinha,
    e o PDV do B mostrava o produto sem categoria."""
    from apps.menu.models import Product

    lanches = ProductCategory.objects.create(account=account, restaurant=restaurant, name="Lanches")
    perfil = FiscalProfile.objects.create(account=account, restaurant=restaurant, name="Prato")
    produto = Product.objects.create(
        account=account, restaurant=restaurant, name="X-Burger", internal_code="XB1", sale_price="20.00",
        category=lanches, fiscal_profile=perfil,
    )
    produto.restaurants.add(vizinho)
    assert vinculados(lanches) == {restaurant.id, vizinho.id}
    assert vinculados(perfil) == {restaurant.id, vizinho.id}
