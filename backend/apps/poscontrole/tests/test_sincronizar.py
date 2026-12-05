"""O botão "Sincronizar produtos": cria o que falta e atualiza o que já existe na POS."""
from unittest import mock

import pytest

from apps.poscontrole.catalogo import enviar_catalogo
from apps.poscontrole.models import Vinculo
from apps.poscontrole.tests.conftest import ClienteFalso

pytestmark = pytest.mark.django_db
URL = "/api/v1/integrations/poscontrole/"


def _enviados(cliente, caminho="/products", chave="Product"):
    return {r[chave]["Name"]: r[chave] for c, corpo in cliente.envios if c == caminho for r in corpo}


def _pos_com(produtos=(), grupos=()):
    return ClienteFalso(existentes={
        "/products": [{"Product": p} for p in produtos],
        "/productgroups": [{"ProductGroup": g} for g in grupos],
    })


def test_produto_que_ja_existe_na_pos_e_atualizado_e_nao_duplicado(integracao, refri):
    """Sem casar pelo código, a POS ganhava um segundo Refrigerante a cada sincronização."""
    cliente = _pos_com(produtos=[{"ProductID": "999", "InternalCode": "REF1", "Name": "Refri"}],
                       grupos=[{"ProductGroupID": "G7", "Name": "BEBIDAS"}])
    resumo = enviar_catalogo(integracao, cliente=cliente, sincronizar=True)

    produto = _enviados(cliente)["Refrigerante"]
    assert produto["ProductID"] == "999" and produto["ProductGroupID"] == "G7"
    assert _enviados(cliente, "/productgroups", "ProductGroup")["Bebidas"]["ProductGroupID"] == "G7"
    assert resumo["ja_existiam"] == 2
    assert Vinculo.objects.get(integracao=integracao, local_id=refri.pk).externo_id == "999"


def test_produto_que_nao_existe_na_pos_vai_sem_id_para_ser_criado(integracao, refri, lanche):
    cliente = _pos_com(produtos=[{"ProductID": "999", "InternalCode": "REF1"}])
    enviar_catalogo(integracao, cliente=cliente, sincronizar=True)

    assert _enviados(cliente)["X-Burger"]["ProductID"] == ""
    assert Vinculo.objects.get(integracao=integracao, local_id=lanche.pk).externo_id


def test_casa_pelo_codigo_de_barras_quando_o_codigo_interno_e_outro(integracao, refri):
    cliente = _pos_com(produtos=[{"ProductID": "555", "InternalCode": "XYZ", "BarCode": "7891000100103"}])
    enviar_catalogo(integracao, cliente=cliente, sincronizar=True)
    assert _enviados(cliente)["Refrigerante"]["ProductID"] == "555"


def test_um_produto_da_pos_nao_fica_ligado_a_dois_do_starchef(integracao, refri, lanche):
    """Dois locais no mesmo ProductID: um sobrescreveria o outro na POS a cada envio."""
    # O X-Burger casa pelo código interno e o Refrigerante pelo código de barras.
    cliente = _pos_com(produtos=[{"ProductID": "555", "InternalCode": "XB1", "BarCode": refri.ean}])
    enviar_catalogo(integracao, cliente=cliente, sincronizar=True)

    ids = [p["ProductID"] for p in _enviados(cliente).values()]
    assert sorted(ids) == ["", "555"]


def test_sincronizar_reenvia_tudo_mesmo_sem_mudanca(integracao, refri, lanche):
    enviar_catalogo(integracao, cliente=ClienteFalso())
    cliente = _pos_com()
    resumo = enviar_catalogo(integracao, cliente=cliente, sincronizar=True)
    assert resumo["produtos"] == 2 and set(_enviados(cliente)) == {"Refrigerante", "X-Burger"}


def test_botao_sincronizar_pela_api(admin_client, integracao, refri):
    cliente = _pos_com(produtos=[{"ProductID": "999", "InternalCode": "REF1"}])
    with mock.patch("apps.poscontrole.catalogo.Cliente", return_value=cliente):
        resposta = admin_client.post(f"{URL}{integracao.pk}/sincronizar-produtos/")
    assert resposta.status_code == 200, resposta.content
    assert resposta.json()["produtos"] == 1 and resposta.json()["ja_existiam"] == 1


def test_sincronizar_sem_credencial_e_recusado_antes_de_chamar_a_pos(admin_client, integracao):
    integracao.senha = ""
    integracao.save()
    with mock.patch("apps.poscontrole.catalogo.Cliente") as cliente:
        resposta = admin_client.post(f"{URL}{integracao.pk}/sincronizar-produtos/")
    assert resposta.status_code == 400 and not cliente.called
