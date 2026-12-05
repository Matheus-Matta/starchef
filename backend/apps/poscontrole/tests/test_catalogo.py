"""O catálogo do restaurante na POS Controle: grupos, produtos, e só o que mudou."""
import uuid
from decimal import Decimal

import pytest

from apps.menu.models import Product
from apps.poscontrole.catalogo import enviar_catalogo
from apps.poscontrole.models import Vinculo
from apps.poscontrole.tests.conftest import ClienteFalso

pytestmark = pytest.mark.django_db


def _produtos_enviados(cliente):
    return [r["Product"] for caminho, corpo in cliente.envios if caminho == "/products" for r in corpo]


def test_grupo_vai_antes_e_o_produto_aponta_para_o_id_que_a_pos_deu(integracao, refri):
    cliente = ClienteFalso()
    enviar_catalogo(integracao, cliente=cliente)

    assert [caminho for caminho, _ in cliente.envios] == ["/productgroups", "/products"]
    grupo = Vinculo.objects.get(integracao=integracao, tipo=Vinculo.TIPO_GRUPO, local_id=refri.category_id)
    [produto] = _produtos_enviados(cliente)
    assert grupo.externo_id and produto["ProductGroupID"] == grupo.externo_id


def test_produto_vai_com_preco_fiscal_unidade_e_codigo(integracao, refri):
    cliente = ClienteFalso()
    enviar_catalogo(integracao, cliente=cliente)
    [produto] = _produtos_enviados(cliente)

    assert produto["InternalCode"] == "REF1" and produto["BarCode"] == "7891000100103"
    assert produto["SalePrice"] == "6.50" and produto["UnitTypeID"] == "1"
    assert (produto["NFCeNCM"], produto["NFCeCFOP"], produto["NFCeCST"]) == ("22021000", "5102", "102")
    assert produto["StatusID"] == integracao.status_ativo


def test_o_id_devolvido_fica_guardado_e_volta_na_proxima_atualizacao(integracao, refri):
    enviar_catalogo(integracao, cliente=ClienteFalso())
    vinculo = Vinculo.objects.get(integracao=integracao, tipo=Vinculo.TIPO_PRODUTO, local_id=refri.pk)
    assert vinculo.externo_id

    refri.sale_price = Decimal("7.00")
    refri.save()
    cliente = ClienteFalso()
    enviar_catalogo(integracao, cliente=cliente)
    [produto] = _produtos_enviados(cliente)
    # Sem o id, a POS criaria um segundo Refrigerante em vez de atualizar o preço.
    assert produto["ProductID"] == vinculo.externo_id and produto["SalePrice"] == "7.00"


def test_rodada_sem_mudanca_nao_manda_nada(integracao, refri, lanche):
    enviar_catalogo(integracao, cliente=ClienteFalso())
    cliente = ClienteFalso()
    resumo = enviar_catalogo(integracao, cliente=cliente)
    assert cliente.envios == [] and resumo["produtos"] == 0 and resumo["sem_mudanca"] == 3


def test_vai_de_vinte_em_vinte(integracao, account, restaurant):
    """`/products` aceita no máximo 20 produtos por requisição."""
    for n in range(25):
        Product.objects.create(account=account, restaurant=restaurant, name=f"P{n}",
                               internal_code=f"C{n}", sale_price=Decimal("1.00"))
    cliente = ClienteFalso()
    enviar_catalogo(integracao, cliente=cliente)
    assert [len(corpo) for caminho, corpo in cliente.envios if caminho == "/products"] == [20, 5]


def test_insumo_e_produto_de_outro_restaurante_nao_vao(integracao, account, restaurant, lanche):
    from apps.restaurants.models import Restaurant

    Product.objects.create(account=account, restaurant=restaurant, name="Farinha", internal_code="FAR",
                           sale_price=Decimal("1.00"), item_type=Product.ITEM_INGREDIENT)
    outro = Restaurant.objects.create(account=account, legal_name="Outro LTDA", trade_name="Outro",
                                      cnpj=f"{uuid.uuid4().int % 10**14:014d}")
    Product.objects.create(account=account, restaurant=outro, name="Do outro", internal_code="OUT",
                           sale_price=Decimal("1.00"))
    cliente = ClienteFalso()
    enviar_catalogo(integracao, cliente=cliente)
    assert [p["InternalCode"] for p in _produtos_enviados(cliente)] == ["XB1"]


def test_produto_apagado_vai_uma_ultima_vez_inativo(integracao, lanche):
    """Sem isso o X-Burger apagado aqui seguia à venda na maquininha."""
    enviar_catalogo(integracao, cliente=ClienteFalso())
    lanche.delete()
    cliente = ClienteFalso()
    enviar_catalogo(integracao, cliente=cliente)
    [produto] = _produtos_enviados(cliente)
    assert produto["InternalCode"] == "XB1" and produto["StatusID"] == integracao.status_inativo


def test_produto_vendido_por_quilo_usa_a_unidade_kg(integracao, lanche):
    lanche.pricing_unit = Product.PRICING_KG
    lanche.save()
    cliente = ClienteFalso()
    enviar_catalogo(integracao, cliente=cliente)
    assert _produtos_enviados(cliente)[0]["UnitTypeID"] == "2"
