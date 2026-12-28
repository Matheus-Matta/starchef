"""O fator de conversão certo para a UNIDADE desta nota.

O aprendizado do fornecedor guarda um fator por código de produto. O mesmo
código vendido ontem por KG (fator 1) e hoje por CX (10 KG) entraria com 2 KG
no lugar de 20.
"""
from apps.menu.models import ProductUnitConversion


def fator_para_a_unidade(item, supplier_cnpj, mapping):
    """O fator, ou `None` quando a unidade é nova para este produto.

    `None` deixa o item para conferência: quantidade errada no estoque é pior
    que um clique a mais. Vínculo antigo, sem conversão gravada, segue valendo.
    """
    unidade = (item.commercial_unit or "").strip().upper()[:12]
    if not mapping.product_id or not unidade:
        return mapping.conversion_factor
    conversoes = dict(
        ProductUnitConversion.all_objects.filter(
            account_id=mapping.account_id, product_id=mapping.product_id, deleted_at__isnull=True,
            supplier_cnpj=supplier_cnpj, supplier_product_code=item.supplier_code or "",
        ).values_list("source_unit", "factor")
    )
    return conversoes.get(unidade) if conversoes else mapping.conversion_factor
