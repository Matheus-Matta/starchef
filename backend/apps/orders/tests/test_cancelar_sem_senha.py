"""A loja que liga "Cancelar item e pedido sem senha" cancela sem autorização.

Vale para quem estiver logado (PDV, web, garçom): o pedido fica como cancelado
pelo próprio operador ("Própria"), com o motivo. Desligado (o padrão), a regra
de sempre: senha do restaurante ou login de quem tem a permissão.
"""
import pytest

from apps.orders.models import Order
from apps.orders.tests.test_order_cancellation_authorization import _order
from apps.orders.views import _can_authorize_cancellation

pytestmark = pytest.mark.django_db


def _cancelar(api_client, order):
    return api_client.post(f"/api/v1/orders/{order.id}/cancel/", {"reason": "Cliente desistiu"}, format="json")


def test_loja_sem_senha_cancela_o_pedido_sem_autorizacao(api_client, restaurant, branch, manager_user):
    restaurant.cancel_without_password = True
    restaurant.save(update_fields=["cancel_without_password", "updated_at"])
    order = _order(restaurant, branch, manager_user)

    response = _cancelar(api_client, order)

    assert response.status_code == 200
    order.refresh_from_db()
    assert order.status == Order.STATUS_CANCELLED
    assert order.cancel_reason == "Cliente desistiu"
    assert order.cancel_authorization == Order.AUTHORIZATION_OWN


def test_padrao_continua_pedindo_senha(api_client, restaurant, branch, manager_user):
    assert restaurant.cancel_without_password is False
    order = _order(restaurant, branch, manager_user)

    assert _cancelar(api_client, order).status_code == 403


def test_sem_senha_nao_libera_o_desconto(rf, restaurant):
    restaurant.cancel_without_password = True
    request = rf.post("/", {})
    request.data = {}

    assert _can_authorize_cancellation(request, restaurant, restaurant.account_id, permission="orders.discount")[0] is False
    assert _can_authorize_cancellation(request, restaurant, restaurant.account_id)[0] is True


def test_pdv_config_informa_a_opcao(api_client, restaurant, manager_user):
    restaurant.cancel_without_password = True
    restaurant.save(update_fields=["cancel_without_password", "updated_at"])

    data = api_client.get("/api/v1/pdv/config/").json()

    assert data["cancel_without_password"] is (str(manager_user.profile.restaurant_id) == str(restaurant.id))
