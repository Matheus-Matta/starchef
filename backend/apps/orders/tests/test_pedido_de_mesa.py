"""O PEDIDO DE MESA, sem comanda: a conta é da mesa.

O PDV abre a mesa, informa quantas pessoas sentaram, lança e manda para a
cozinha (tudo também sem internet, pela fila) e no fim cobra pelo mesmo UUID.
A mesa fica ocupada enquanto o pedido está aberto e se libera ao pagar; o
salão vê as cadeiras ocupadas pela quantidade de pessoas.
"""
import uuid

import pytest

from apps.orders.models import Order, OrderItem
from apps.restaurants.models import Table
from apps.restaurants.serializers import TableSerializer

pytestmark = pytest.mark.django_db
URL = "/api/v1/orders/submit/"


def _mesa(restaurant, mesa, produto, *, pessoas=3, dinheiro=None, itens=None):
    corpo = {
        "id": str(uuid.uuid4()), "order_type": "table", "restaurant": str(restaurant.pk),
        "table": str(mesa.pk), "guests": pessoas,
        "items": itens if itens is not None else [
            {"id": str(uuid.uuid4()), "product": str(produto.pk), "quantity": 1}],
        "payments": [],
    }
    if dinheiro is not None:
        corpo["payments"] = [{"id": str(uuid.uuid4()), "payment_method": str(dinheiro.pk),
                              "amount": "25.00", "client_updated_at": "2026-12-05T12:00:00Z"}]
    return corpo


def test_abre_a_mesa_com_as_pessoas_e_ela_fica_ocupada(
    api_client, contexto_tenant, sem_caixa_obrigatorio, restaurant, mesa, produto
):
    corpo = _mesa(restaurant, mesa, produto)

    resposta = api_client.post(URL, corpo, format="json")

    assert resposta.status_code == 201, resposta.content
    pedido = Order.all_objects.get(pk=corpo["id"])
    assert (pedido.order_type, pedido.table_id, pedido.guests, pedido.status) == ("table", mesa.pk, 3, "open")
    mesa.refresh_from_db()
    assert mesa.current_order_id == pedido.pk
    dados = TableSerializer(mesa).data
    assert dados["status"] == Table.STATUS_OCCUPIED, "o salão vê a mesa ocupada sem comanda"
    assert (dados["current_order"]["id"], dados["current_order"]["guests"]) == (corpo["id"], 3)


def test_reenvio_lanca_so_o_novo_e_acompanha_as_pessoas(
    api_client, contexto_tenant, sem_caixa_obrigatorio, restaurant, mesa, produto
):
    corpo = _mesa(restaurant, mesa, produto)
    api_client.post(URL, corpo, format="json")
    corpo["items"].append({"id": str(uuid.uuid4()), "product": str(produto.pk), "quantity": 2})
    corpo["guests"] = 5

    resposta = api_client.post(URL, corpo, format="json")

    assert resposta.status_code in (200, 201), resposta.content
    assert OrderItem.all_objects.filter(order_id=corpo["id"]).count() == 2
    assert Order.all_objects.get(pk=corpo["id"]).guests == 5


def test_pagar_fecha_o_pedido_e_libera_a_mesa(
    api_client, contexto_tenant, sem_caixa_obrigatorio, restaurant, mesa, produto, dinheiro
):
    corpo = _mesa(restaurant, mesa, produto)
    api_client.post(URL, corpo, format="json")
    total = Order.all_objects.get(pk=corpo["id"]).total
    cobrar = {**_mesa(restaurant, mesa, produto, dinheiro=dinheiro, itens=corpo["items"]), "id": corpo["id"]}
    cobrar["payments"][0]["amount"] = str(total)

    resposta = api_client.post(URL, cobrar, format="json")

    assert resposta.status_code in (200, 201), resposta.content
    assert Order.all_objects.get(pk=corpo["id"]).payment_status == "paid"
    mesa.refresh_from_db()
    assert (mesa.status, mesa.current_order_id) == (Table.STATUS_FREE, None)
    assert (TableSerializer(mesa).data["status"], TableSerializer(mesa).data["current_order"]) == (Table.STATUS_FREE, None)


def test_mesa_ja_aberta_por_outro_caixa_e_conflito(
    api_client, contexto_tenant, sem_caixa_obrigatorio, restaurant, mesa, produto
):
    api_client.post(URL, _mesa(restaurant, mesa, produto), format="json")

    outro = api_client.post(URL, _mesa(restaurant, mesa, produto), format="json")

    assert outro.status_code == 409, outro.content
    assert "mesa 1" in outro.content.decode().lower()


@pytest.mark.parametrize("ajuste", [{"table": None}, {"table": str(uuid.uuid4())}, {"guests": 150}, {"guests": "x"}])
def test_mesa_ou_pessoas_invalidas_nao_gravam_nada(
    api_client, contexto_tenant, sem_caixa_obrigatorio, restaurant, mesa, produto, ajuste
):
    corpo = {**_mesa(restaurant, mesa, produto), **ajuste}

    resposta = api_client.post(URL, corpo, format="json")

    assert resposta.status_code == 400, resposta.content
    assert not Order.all_objects.filter(pk=corpo["id"]).exists()
