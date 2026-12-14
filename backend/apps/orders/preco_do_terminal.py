"""O PREÇO COBRADO NO TERMINAL vale para a venda que já foi paga lá.

O StarChef Desktop vende sem rede e manda a venda depois. Se o preço do
produto mudou no caminho (o gerente reajustou o cardápio enquanto a fila
esperava), o pedido recalculado pelo cadastro de agora não batia com o total
que o cliente pagou: a venda era recusada ("o total mudou") e ficava presa na
fila — o dinheiro entrou, mas a venda não existia aqui.

A venda inteira concluída e ASSINADA pelo terminal (`venda_assinada.py`),
com `precos_do_terminal` e os recebimentos, grava o preço unitário que o PDV
cobrou. Sem a assinatura, o preço do corpo não vale: qualquer cliente da API
poderia mandar o preço que quisesse numa venda "paga". Nada se perde: o item
guarda o preço do cadastro em `metafields.preco_do_terminal`, e o pedido ganha
um registro de auditoria com cada diferença — para o gerente conferir.
"""
from decimal import ROUND_HALF_UP, Decimal

from apps.core.audit import record_audit
from apps.core.models import AuditLog
from apps.core.numbers import parse_money

DUAS_CASAS = Decimal("0.01")


def vale(dados):
    """Só a venda que o terminal concluiu e recebeu: pedido aberto, mesa e comanda seguem o cadastro."""
    return dados.get("precos_do_terminal") is True and bool(dados.get("payments"))


def aplicar(pedido, user, itens_e_linhas):
    """Troca o preço dos itens montados (ainda não gravados) pelo cobrado no terminal. Devolve as diferenças."""
    diferencas = []
    for item, linha in itens_e_linhas:
        if linha.get("unit_price") in (None, ""):
            continue
        cobrado = parse_money(linha["unit_price"], field="unit_price").quantize(DUAS_CASAS, rounding=ROUND_HALF_UP)
        if cobrado < 0:
            continue
        cadastro = item.unit_price.quantize(DUAS_CASAS, rounding=ROUND_HALF_UP)
        if cobrado == cadastro:
            continue
        item.unit_price = cobrado
        item.total_price = (cobrado * item.quantity).quantize(DUAS_CASAS, rounding=ROUND_HALF_UP)
        item.metafields = {**(item.metafields or {}), "preco_do_terminal": {"cobrado": str(cobrado), "cadastro": str(cadastro)}}
        diferencas.append({"item": str(item.pk), "produto": str(item.product_id), "cobrado": str(cobrado), "cadastro": str(cadastro)})
    if diferencas:
        record_audit(action=AuditLog.ACTION_UPDATED, instance=pedido, actor=user,
                     metadata={"event": "order_price_from_terminal", "itens": diferencas})
    return diferencas
