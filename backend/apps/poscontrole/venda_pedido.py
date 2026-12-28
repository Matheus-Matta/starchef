"""A venda da POS Controle no corpo da venda inteira (`orders/venda_inteira.py`).

Os UUIDs são CALCULADOS a partir do restaurante e do SaleID: o webhook e a
busca podem trazer a mesma venda, a loja e a nuvem podem importá-la, e a
mesma venda dá sempre o mesmo pedido, os mesmos itens e os mesmos
recebimentos. A sincronização junta pelo id, como faz com o PDV.
"""
import uuid
from decimal import Decimal

from apps.menu.models import Product
from apps.payments.models import PaymentMethod
from apps.poscontrole.models import Vinculo
from apps.poscontrole.venda_formato import VendaInvalida, lista, numero, total_pago

ESPACO = uuid.UUID("5d2c6f0e-8a43-4f7b-9c1e-0b7a3e6c2d41")


def uuid_da_venda(integracao, venda_id, parte):
    return str(uuid.uuid5(ESPACO, f"{integracao.restaurant_id}:{venda_id}:{parte}"))


#: O schema da POS: "SaleStatus string(1) Status da venda 1 - Venda; 2 - ; 3 - ; 4 - ;".
#: Só o 1 está documentado; o resto pode ser venda cancelada, e não entra paga.
SITUACAO_DE_VENDA = "1"


def montar(integracao, venda, venda_id):
    situacao = str(venda.get("SaleStatus") or "").strip()
    if situacao and situacao != SITUACAO_DE_VENDA:
        raise VendaInvalida(
            f"SaleStatus {situacao}: a POS só documenta o 1 (venda). Esta não entra como paga; "
            "se ela for uma venda de verdade, confirme o código com a POS Controle.")
    itens = lista(venda, "SaleItems")
    if not itens:
        raise VendaInvalida("A venda chegou sem itens.")
    metafields = {"origem": "poscontrole", "poscontrole_venda": venda_id}
    if venda.get("accesskey"):
        metafields["nfce_chave"] = str(venda["accesskey"])[:120]
    dados = {
        "id": uuid_da_venda(integracao, venda_id, "pedido"),
        "order_type": "counter",
        # A POS Controle já emitiu a NFC-e desta venda: o StarChef não emite outra.
        "nota_no_terminal": True,
        "metafields": metafields,
        "items": [_item(integracao, venda_id, n, linha) for n, linha in enumerate(itens)],
        "payments": [_pagamento(integracao, venda_id, n, linha)
                     for n, linha in enumerate(lista(venda, "SalePaymentType"))],
        # O que a POS cobrou tem de ser o que o StarChef calcula para os mesmos
        # itens; diferente, a venda fica parada com o motivo (preço divergente).
        "expected_total": str(total_pago(venda)),
    }
    if integracao.enviar_para_cozinha:
        dados["kitchen"] = {"offline_printed": False}
    return dados


def _produto(integracao, linha):
    externo = str(linha.get("ProductID") or "").strip()
    codigo = str(linha.get("InternalCode") or "").strip()
    local_id = None
    if externo:
        local_id = (Vinculo.objects.filter(integracao=integracao, tipo=Vinculo.TIPO_PRODUTO, externo_id=externo)
                    .values_list("local_id", flat=True).first())
    base = Product.all_objects.filter(account_id=integracao.account_id, deleted_at__isnull=True)
    produto = base.filter(pk=local_id).first() if local_id else None
    if produto is None and codigo:
        produto = base.filter(internal_code=codigo, restaurants=integracao.restaurant_id).first()
    if produto is None:
        raise VendaInvalida(
            f"Produto da POS Controle sem correspondência no StarChef (ProductID {externo or '-'}, "
            f"código interno {codigo or '-'}). Envie o catálogo ou cadastre o código interno.")
    return produto


def _item(integracao, venda_id, n, linha):
    produto = _produto(integracao, linha)
    quantidade = numero(linha.get("Quantity") or "1", "Quantity")
    if quantidade <= 0:
        raise VendaInvalida("Item com quantidade zero ou negativa.")
    item = {"id": uuid_da_venda(integracao, venda_id, f"item:{n}"), "product": str(produto.pk)}
    if produto.is_weighed:
        item["weight_kg"] = str(quantidade)
    else:
        item["quantity"] = str(quantidade)
    return item


def _pagamento(integracao, venda_id, n, linha):
    codigo = str(linha.get("PaymentTypeID") or "").strip()
    nome = str(linha.get("Name") or linha.get("PaymentName") or "").strip()
    mapa = (integracao.formas_de_pagamento or {}).get(codigo)
    forma_id = mapa.get("forma") if isinstance(mapa, dict) else mapa
    if not forma_id:
        raise VendaInvalida(
            f'Forma de pagamento "{nome or codigo}" (PaymentTypeID {codigo or "-"}) sem correspondência '
            "no StarChef: configure em Formas de pagamento da integração.")
    entrada = {
        "id": uuid_da_venda(integracao, venda_id, f"pagamento:{n}"),
        "payment_method": str(forma_id),
        "amount": str(numero(linha.get("PaidAmount"), "PaidAmount").quantize(Decimal("0.01"))),
        "metadata": {"origem": "poscontrole", **{
            chave: str(linha[campo])[:80] for chave, campo in (
                ("autorizacao", "TEFAutorizacao"), ("nsu", "TEFNSUHost"),
                ("rede", "TEFRede"), ("bandeira", "TEFCartao"), ("parcelas", "TEFParcelas"))
            if linha.get(campo)}},
    }
    tipo = PaymentMethod.all_objects.filter(pk=forma_id).values_list("method_type", flat=True).first()
    if tipo == PaymentMethod.TYPE_CARD:
        entrada["card_subtype"] = _subtipo(mapa, nome)
    return entrada


def _subtipo(mapa, nome):
    if isinstance(mapa, dict) and mapa.get("cartao") in ("credit", "debit"):
        return mapa["cartao"]
    return "debit" if "deb" in nome.lower() or "déb" in nome.lower() else "credit"
