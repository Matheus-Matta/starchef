"""O cadastro pela API e o webhook que a POS Controle chama."""
import pytest
from rest_framework.test import APIClient

from apps.orders.models import Order
from apps.poscontrole.models import Integracao, VendaRecebida
from apps.poscontrole.tests.conftest import venda_pos

pytestmark = pytest.mark.django_db
URL = "/api/v1/integrations/poscontrole/"


def _webhook(integracao):
    return f"{URL}webhook/{integracao.token_do_webhook}/"


def test_admin_cadastra_e_os_segredos_nunca_voltam(admin_client, restaurant, dinheiro):
    resposta = admin_client.post(URL, {
        "restaurant": str(restaurant.pk), "usuario": "loja1", "senha": "segredo",
        "chave_da_assinatura": "chave", "formas_de_pagamento": {"1": str(dinheiro.pk)},
    }, format="json")
    assert resposta.status_code == 201, resposta.content
    dados = resposta.json()
    assert "senha" not in dados and "chave_da_assinatura" not in dados
    assert dados["senha_configurada"] and dados["chave_configurada"]
    assert dados["url_do_webhook"].endswith(f"/webhook/{Integracao.all_objects.get().token_do_webhook}/")
    # O id continua aceito na entrada, e volta como o nome da forma.
    assert dados["formas_de_pagamento"] == {"1": "Dinheiro"}
    assert dados["operador"] is not None  # quem cadastrou assina os pedidos


def test_segredo_em_branco_no_patch_mantem_o_gravado(admin_client, integracao):
    resposta = admin_client.patch(f"{URL}{integracao.pk}/", {"senha": "", "usuario": "loja2"}, format="json")
    assert resposta.status_code == 200, resposta.content
    integracao.refresh_from_db()
    assert integracao.senha == "segredo" and integracao.usuario == "loja2"


def test_ativar_sem_credencial_e_recusado(admin_client, restaurant):
    resposta = admin_client.post(URL, {"restaurant": str(restaurant.pk), "ativa": True}, format="json")
    assert resposta.status_code == 400
    assert not Integracao.all_objects.exists()


def test_forma_de_outro_restaurante_e_recusada(admin_client, integracao):
    resposta = admin_client.patch(f"{URL}{integracao.pk}/", {
        "formas_de_pagamento": {"1": "00000000-0000-0000-0000-000000000001"}}, format="json")
    assert resposta.status_code == 400


def test_gerente_nao_configura(api_client, integracao):
    assert api_client.get(URL).status_code == 403


def test_webhook_importa_a_venda(integracao, lanche, refri):
    resposta = APIClient().post(_webhook(integracao), [venda_pos()], format="json")
    assert resposta.status_code == 200, resposta.content
    [venda] = resposta.json()["vendas"]
    assert venda["situacao"] == "importada" and Order.all_objects.filter(pk=venda["pedido"]).exists()


def test_webhook_com_token_errado_ou_integracao_desligada_e_404(integracao):
    assert APIClient().post(f"{URL}webhook/nao-existe/", [venda_pos()], format="json").status_code == 404
    integracao.ativa = False
    integracao.save(update_fields=["ativa"])
    assert APIClient().post(_webhook(integracao), [venda_pos()], format="json").status_code == 404
    assert not VendaRecebida.all_objects.exists()


def test_webhook_com_venda_sem_id_recusa_o_lote_inteiro(integracao, lanche, refri):
    """400 é o corpo errado: a POS corrige e reenvia; nada fica pela metade."""
    corpo = [venda_pos("V1"), {"Sale": {"SaleItems": []}}]
    resposta = APIClient().post(_webhook(integracao), corpo, format="json")
    assert resposta.status_code == 400
    assert not VendaRecebida.all_objects.exists() and not Order.all_objects.exists()


def test_novo_token_invalida_o_endereco_antigo(admin_client, integracao):
    antigo = _webhook(integracao)
    assert admin_client.post(f"{URL}{integracao.pk}/novo-token/").status_code == 200
    assert APIClient().post(antigo, [venda_pos()], format="json").status_code == 404


def test_gerente_ve_as_vendas_e_reprocessa(api_client, integracao, lanche):
    venda = venda_pos(itens=[{"InternalCode": "NADA", "Quantity": "1"}],
                      pagamentos=[{"PaymentTypeID": "1", "PaidAmount": "25"}])
    APIClient().post(_webhook(integracao), venda, format="json")
    [linha] = api_client.get(f"{URL}vendas/").json()["results"]
    assert linha["situacao"] == "erro" and "NADA" in linha["erro"]

    lanche.internal_code = "NADA"
    lanche.save(update_fields=["internal_code"])
    resposta = api_client.post(f"{URL}vendas/{linha['id']}/reprocessar/")
    assert resposta.status_code == 200 and resposta.json()["situacao"] == "importada"


def test_forma_de_pagamento_pelo_nome_vira_o_id_e_volta_como_nome(admin_client, integracao, dinheiro, cartao):
    """Ninguém sabe o UUID de uma forma: o mapa era impossível de preencher à mão."""
    # "cartão" em minúsculas acha "Cartão"; o id de antes continua aceito.
    resposta = admin_client.patch(f"{URL}{integracao.pk}/", {"formas_de_pagamento": {
        "1": str(dinheiro.pk), "3": {"forma": " cartão ", "cartao": "debit"}}}, format="json")
    assert resposta.status_code == 200, resposta.content
    integracao.refresh_from_db()
    assert integracao.formas_de_pagamento == {
        "1": {"forma": str(dinheiro.pk)}, "3": {"forma": str(cartao.pk), "cartao": "debit"}}
    assert resposta.json()["formas_de_pagamento"] == {"1": "Dinheiro", "3": {"forma": "Cartão", "cartao": "debit"}}


def test_nome_repetido_no_restaurante_e_recusado_em_vez_de_escolher_um(admin_client, integracao):
    """O restaurante já nasce com "Dinheiro"; a fixture cria outro. Escolher um
    dos dois ao acaso mandaria a venda para a forma errada."""
    resposta = admin_client.patch(f"{URL}{integracao.pk}/", {"formas_de_pagamento": {"1": "Dinheiro"}}, format="json")
    assert resposta.status_code == 400 and "mais de uma vez" in str(resposta.json())


def test_forma_com_nome_que_nao_existe_diz_quais_existem(admin_client, integracao):
    resposta = admin_client.patch(f"{URL}{integracao.pk}/", {"formas_de_pagamento": {"1": "Vale"}}, format="json")
    assert resposta.status_code == 400
    mensagem = str(resposta.json())
    assert "Vale" in mensagem and "Dinheiro" in mensagem and "Cartão" in mensagem
