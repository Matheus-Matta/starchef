"""A retaguarda liga a pergunta "Imprimir a NFC-e?" do PDV pelo restaurante.

O PDV desktop e o web leem `ask_print_danfe` do cadastro do restaurante; sem
o campo na API, ligar a chave no painel não mudaria nada no caixa.
"""
import pytest

pytestmark = pytest.mark.django_db


def test_painel_liga_a_pergunta_do_danfe_e_a_api_devolve(admin_client, restaurant):
    response = admin_client.patch(
        f"/api/v1/restaurants/{restaurant.id}/", {"ask_print_danfe": True}, format="json"
    )

    assert response.status_code == 200, response.data
    assert response.data["ask_print_danfe"] is True
    restaurant.refresh_from_db()
    assert restaurant.ask_print_danfe is True


def test_modo_ao_imprimir_liga_a_pergunta_mesmo_mandada_desligada(admin_client, restaurant):
    """No "emitir ao confirmar a impressão" é a pergunta que emite: desligada,
    a loja ficaria sem nota nenhuma e sem saber por quê."""
    response = admin_client.patch(
        f"/api/v1/restaurants/{restaurant.id}/",
        {"nfce_emission_mode": "on_print", "ask_print_danfe": False},
        format="json",
    )

    assert response.status_code == 200, response.data
    assert response.data["nfce_emission_mode"] == "on_print"
    assert response.data["ask_print_danfe"] is True


def test_modo_de_emissao_invalido_e_recusado(admin_client, restaurant):
    response = admin_client.patch(
        f"/api/v1/restaurants/{restaurant.id}/", {"nfce_emission_mode": "talvez"}, format="json"
    )

    assert response.status_code == 400
