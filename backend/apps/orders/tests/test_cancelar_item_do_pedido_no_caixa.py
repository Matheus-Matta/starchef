"""O caixa tira o item do PEDIDO (mesa) fora do prazo, como na comanda (`cancelamento_no_caixa.py`).

O StarChef Desktop cancela pela fila: o item já saiu da conta e da cozinha no
terminal. Recusar aqui deixava o item no pedido e a venda da mesa presa.
"""
from decimal import Decimal

import pytest

from apps.orders.models import OrderItem
from apps.orders.tests.cenario_cancelamento import item_na_producao
from apps.payments.services import open_cash_register

pytestmark = pytest.mark.django_db


@pytest.fixture
def item_fora_do_prazo(contexto_tenant, restaurant, branch, produto, manager_user):
    restaurant.item_cancel_window_seconds = 300
    restaurant.save(update_fields=["item_cancel_window_seconds"])
    return item_na_producao(restaurant, branch, produto, manager_user, ha_segundos=600)


def _cancelar(cliente, item, **extra):
    return cliente.delete(f"/api/v1/orders/{item.order_id}/items/{item.pk}/void/",
                          {"reason": "cliente desistiu", **extra}, format="json")


def test_caixa_aberto_cancela_item_do_pedido_fora_do_prazo(api_client, item_fora_do_prazo, restaurant, branch, manager_user):
    open_cash_register(restaurant=restaurant, branch=branch, user=manager_user, opening_amount=Decimal("0.00"))

    resposta = _cancelar(api_client, item_fora_do_prazo, checkout=True)

    assert resposta.status_code == 200, resposta.content
    item_fora_do_prazo.refresh_from_db()
    assert item_fora_do_prazo.status == OrderItem.STATUS_CANCELLED


def test_sem_caixa_aberto_ou_sem_o_sinal_continua_pedindo_autorizacao(api_client, item_fora_do_prazo):
    assert _cancelar(api_client, item_fora_do_prazo, checkout=True).status_code == 409
    assert _cancelar(api_client, item_fora_do_prazo).status_code == 409
    item_fora_do_prazo.refresh_from_db()
    assert item_fora_do_prazo.status == OrderItem.STATUS_SENT


