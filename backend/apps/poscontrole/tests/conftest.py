"""Uma loja com integração POS Controle ativa, dois produtos e duas formas."""
from decimal import Decimal

import pytest

from apps.core.tenant import tenant_context
from apps.invoices.models import FiscalProfile
from apps.menu.models import Product, ProductCategory
from apps.orders.models import Order
from apps.orders.services import add_order_item, create_order
from apps.payments.models import PaymentMethod
from apps.poscontrole.models import Integracao
from apps.poscontrole.tests.smarttef_falso import SmartTefFalso


@pytest.fixture
def no_tenant(account):
    with tenant_context(account):
        yield account


@pytest.fixture
def bebidas(no_tenant, account, restaurant):
    return ProductCategory.objects.create(account=account, restaurant=restaurant, name="Bebidas")


@pytest.fixture
def perfil(no_tenant, account, restaurant):
    return FiscalProfile.objects.create(
        account=account, restaurant=restaurant, name="Bebida", ncm="22021000", cfop="5102",
        csosn="102", pis_cst="49", cofins_cst="49")


@pytest.fixture
def refri(no_tenant, account, restaurant, bebidas, perfil):
    return Product.objects.create(
        account=account, restaurant=restaurant, name="Refrigerante", internal_code="REF1",
        sale_price=Decimal("6.50"), category=bebidas, fiscal_profile=perfil, ean="7891000100103")


@pytest.fixture
def lanche(no_tenant, account, restaurant):
    return Product.objects.create(
        account=account, restaurant=restaurant, name="X-Burger", internal_code="XB1",
        sale_price=Decimal("25.00"))


@pytest.fixture
def dinheiro(no_tenant, account, restaurant):
    return PaymentMethod.objects.create(
        account=account, restaurant=restaurant, name="Dinheiro", method_type=PaymentMethod.TYPE_CASH)


@pytest.fixture
def cartao(no_tenant, account, restaurant):
    return PaymentMethod.objects.create(
        account=account, restaurant=restaurant, name="Cartão", method_type=PaymentMethod.TYPE_CARD)


@pytest.fixture
def garcom(account, restaurant, branch):
    from django.contrib.auth import get_user_model

    from apps.accounts.models import UserProfile
    from apps.accounts.role_catalog import ensure_system_roles

    user = get_user_model().objects.create_user("garcom-pos", email="garcom@pos.test", password="x")
    UserProfile.objects.create(account=account, user=user, role=ensure_system_roles(account)["waiter"],
                               restaurant=restaurant, branch=branch)
    return user


@pytest.fixture
def integracao(no_tenant, account, restaurant, manager_user, dinheiro, cartao):
    return Integracao.objects.create(
        account=account, restaurant=restaurant, usuario="loja1", senha="segredo",
        chave_da_assinatura="chave-apim", ativa=True, operador=manager_user,
        unidades={"UN": "1", "KG": "2"},
        formas_de_pagamento={"1": {"forma": str(dinheiro.pk)}, "3": {"forma": str(cartao.pk)}},
    )


# ── Smart TEF ──
@pytest.fixture
def smarttef(integracao, cartao):
    integracao.smarttef_token, integracao.smarttef_chave = "jwt", "gw"
    integracao.smarttef_formas = {"CREDIT": str(cartao.pk)}
    integracao.save()
    return SmartTefFalso()

@pytest.fixture
def pedido(no_tenant, restaurant, branch, manager_user, lanche):
    pedido = create_order(restaurant=restaurant, order_type=Order.TYPE_COUNTER, user=manager_user, branch=branch)
    add_order_item(order=pedido, product=lanche, quantity=1, user=manager_user)
    pedido.refresh_from_db()
    return pedido


def venda_pos(sale_id="V1", itens=None, pagamentos=None, **extra):
    """Uma venda no formato de `GET /sales` (valores em texto, como a API)."""
    return {"Sale": {
        "SaleID": sale_id, "DatetimeSale": "2026-12-05T12:00:00", "SaleStatus": "1",
        "accesskey": "35261200000000000000650010000001231000001234",
        "SaleItems": itens if itens is not None else [
            {"ProductID": "", "InternalCode": "XB1", "Quantity": "1", "PriceAmount": "25.00"},
            {"ProductID": "", "InternalCode": "REF1", "Quantity": "2", "PriceAmount": "6.50"},
        ],
        "SalePaymentType": pagamentos if pagamentos is not None else [
            {"PaymentTypeID": "1", "Name": "Dinheiro", "PaidAmount": "38.00"},
        ],
        **extra,
    }}


class ClienteFalso:
    """No lugar da POS Controle: guarda o que recebeu e devolve com ids."""

    def __init__(self, vendas=None, existentes=None):
        self.envios = []
        self._vendas = vendas or []
        self.periodos = []
        # `{"/products": [...], "/productgroups": [...]}`: o que já está na POS.
        self._existentes = existentes or {}
        self._canceladas = []

    def com_canceladas(self, *vendas):
        self._canceladas = list(vendas)
        return self

    def canceladas(self, inicio, fim):
        return self._canceladas

    def listar(self, caminho, **params):
        return self._existentes.get(caminho, [])

    def enviar(self, caminho, corpo):
        self.envios.append((caminho, corpo))
        devolvido = []
        for registro in corpo:
            chave, campo = ("ProductGroup", "ProductGroupID") if caminho == "/productgroups" else ("Product", "ProductID")
            dados = dict(registro[chave])
            dados[campo] = dados[campo] or f"{chave[:1]}{len(self.envios)}-{len(devolvido)}"
            devolvido.append({chave: dados})
        return devolvido

    def vendas(self, inicio, fim):
        self.periodos.append((inicio, fim))
        return self._vendas
