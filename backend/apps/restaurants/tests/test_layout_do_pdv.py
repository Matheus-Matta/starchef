"""O layout da tela de venda do StarChef Desktop vem do restaurante.

O desktop lê `pdv_layout` do cadastro (`/restaurants/<id>/`): "restaurant"
(grade de produtos em cartões) é o padrão; "market" é a frente de caixa.
"""
import pytest

pytestmark = pytest.mark.django_db


def test_layout_do_pdv_nasce_restaurante(admin_client, restaurant):
    response = admin_client.get(f"/api/v1/restaurants/{restaurant.id}/")

    assert response.status_code == 200, response.data
    assert response.data["pdv_layout"] == "restaurant"


def test_painel_troca_o_layout_para_mercado_e_recusa_outro_valor(admin_client, restaurant):
    url = f"/api/v1/restaurants/{restaurant.id}/"

    response = admin_client.patch(url, {"pdv_layout": "market"}, format="json")
    assert response.status_code == 200, response.data
    assert response.data["pdv_layout"] == "market"
    restaurant.refresh_from_db()
    assert restaurant.pdv_layout == "market"

    response = admin_client.patch(url, {"pdv_layout": "padaria"}, format="json")
    assert response.status_code == 400
    assert "pdv_layout" in response.data["error"]["message"]
