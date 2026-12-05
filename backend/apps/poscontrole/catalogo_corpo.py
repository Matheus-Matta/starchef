"""O produto e o grupo do StarChef no formato da POS Controle (`/products`).

Só a tradução, sem rede nem banco: é o que os testes conferem campo a campo.
Os valores vão como TEXTO porque é assim que o exemplo da API os traz
("SalePrice": "string").
"""
import hashlib
import json
from decimal import ROUND_HALF_UP, Decimal

from apps.menu.models import Product

#: O que não se vende no balcão: a POS Controle só recebe o vendável.
NAO_VENDAVEIS = (
    Product.ITEM_INGREDIENT, Product.ITEM_CONSUMABLE, Product.ITEM_REUSABLE,
    Product.ITEM_EQUIPMENT, Product.ITEM_FIXED_ASSET, Product.ITEM_PACKAGING,
)
CENTAVO = Decimal("0.01")


def _dinheiro(valor):
    return str(Decimal(valor or 0).quantize(CENTAVO, rounding=ROUND_HALF_UP))


def _percentual(valor):
    return str(Decimal(valor or 0).quantize(CENTAVO, rounding=ROUND_HALF_UP))


def unidade_do_produto(produto):
    return "KG" if produto.pricing_unit == Product.PRICING_KG else "UN"


def codigo_da_unidade(integracao, produto):
    unidades = integracao.unidades or {}
    return str(unidades.get(unidade_do_produto(produto)) or unidades.get("UN") or "1")


def corpo_do_grupo(integracao, categoria, externo_id=""):
    return {"ProductGroup": {
        "ProductGroupID": externo_id,
        "StatusID": integracao.status_ativo if categoria.is_active else integracao.status_inativo,
        "Name": categoria.name[:60],
        "ImageGroupBase64": "",
    }}


def corpo_do_produto(integracao, produto, *, externo_id="", grupo_externo=""):
    perfil = produto.fiscal_profile
    ativo = produto.is_active and produto.deleted_at is None
    return {"Product": {
        "ProductID": externo_id,
        "StatusID": integracao.status_ativo if ativo else integracao.status_inativo,
        "ProductGroupID": grupo_externo,
        "ProductTypeID": integracao.tipo_de_produto,
        "UnitTypeID": codigo_da_unidade(integracao, produto),
        "Name": produto.name[:100],
        "NameEng": "",
        "InternalCode": produto.internal_code,
        "BarCode": produto.ean or produto.gtin or "",
        "ImageBase64": "",
        "NFCeNCM": getattr(perfil, "ncm", "") or "",
        "NFCeCFOP": getattr(perfil, "cfop", "") or "",
        # Um campo só para os dois regimes: CSOSN no Simples, CST no normal.
        "NFCeCST": (getattr(perfil, "csosn", "") or getattr(perfil, "cst_icms", "") or ""),
        "NFCeCEST": getattr(perfil, "cest", "") or "",
        "NFCeAliqICMS": _percentual(getattr(perfil, "icms_rate", 0)),
        # O que o cliente paga (`docs/PROMOCOES_E_CUPONS.md` §1): promoção
        # vigente incluída. A POS cobra o que receber aqui.
        "SalePrice": _dinheiro(produto.current_price),
        "NFCeCSTPIS": getattr(perfil, "pis_cst", "") or "",
        "NFCeAliqPIS": _percentual(getattr(perfil, "pis_rate", 0)),
        "NFCeCSTCOFINS": getattr(perfil, "cofins_cst", "") or "",
        "NFCeAliqCOFINS": _percentual(getattr(perfil, "cofins_rate", 0)),
    }}


def assinatura(corpo):
    """Muda quando qualquer campo enviado muda; o resto do produto não conta."""
    texto = json.dumps(corpo, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def ids_devolvidos(resposta, chave, campo_local, campo_externo):
    """`{InternalCode: ProductID}` (ou `{Name: ProductGroupID}`) da resposta."""
    achados = {}
    for registro in resposta if isinstance(resposta, list) else []:
        dados = registro.get(chave) if isinstance(registro, dict) else None
        if isinstance(dados, dict) and dados.get(campo_local) and dados.get(campo_externo):
            achados[str(dados[campo_local])] = str(dados[campo_externo])
    return achados
