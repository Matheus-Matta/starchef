"""Dois restaurantes na mesma conta, para os testes do vínculo por restaurante."""
import uuid
from decimal import Decimal

import pytest

from apps.restaurants.models import Restaurant
from apps.stock.models import StockLocation, StockMovement


@pytest.fixture
def vizinho(account, restaurant):
    """O Restaurante B. `restaurant` (do conftest) é o A, o do gerente."""
    return Restaurant.objects.create(
        account=account, legal_name="Vizinho LTDA", trade_name="Vizinho",
        cnpj=f"{uuid.uuid4().int % 10**14:014d}",
    )


@pytest.fixture
def modulos(account):
    account.enabled_modules = ["financeiro", "logistica"]
    account.save(update_fields=["enabled_modules"])


def armazem(account, restaurante, nome):
    return StockLocation.objects.create(
        account=account, restaurant=restaurante, name=nome, location_type=StockLocation.TYPE_STORAGE,
    )


def entrada(account, local, insumo, quantidade, operador):
    return StockMovement.objects.create(
        account=account, restaurant=local.restaurant, location=local, ingredient=insumo,
        movement_type=StockMovement.TYPE_PURCHASE_ENTRY, quantity=Decimal(quantidade), operator=operador,
    )


def linhas(resposta):
    assert resposta.status_code == 200, resposta.content[:300]
    dados = resposta.data
    return dados["results"] if isinstance(dados, dict) and "results" in dados else dados


def ids(resposta):
    return {str(linha["id"]) for linha in linhas(resposta)}


def vinculados(cadastro):
    """Pela tabela de ligação: `cadastro.restaurants` passa pelo manager do
    Restaurant, que fora de uma requisição (sem conta) devolve vazio."""
    ligacao = type(cadastro).restaurants.through
    origem = f"{type(cadastro)._meta.model_name}_id"
    return set(ligacao.objects.filter(**{origem: cadastro.pk}).values_list("restaurant_id", flat=True))
