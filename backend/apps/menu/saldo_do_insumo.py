"""Saldo de um insumo no recorte de quem pergunta.

O insumo é um registro da conta, vinculado a vários restaurantes; o estoque é
do ARMAZÉM, que pertence a um restaurante. A lista de insumos somava os
movimentos de todos os armazéns: o gerente do A via 60 kg de farinha, 10 dele
e 50 do restaurante vizinho.
"""
from decimal import Decimal

from django.db.models import Sum


def saldo_do_insumo(insumo, restaurant_id):
    """`restaurant_id=None` é o consolidado da conta (admin em "Todos")."""
    from apps.core.vinculo_restaurantes import SEM_RESTAURANTE
    from apps.stock.models import StockMovement

    if restaurant_id == SEM_RESTAURANTE:
        return Decimal("0")
    movimentos = StockMovement.all_objects.filter(ingredient=insumo, deleted_at__isnull=True)
    if restaurant_id is not None:
        movimentos = movimentos.filter(location__restaurant_id=restaurant_id)
    return movimentos.aggregate(total=Sum("quantity"))["total"] or Decimal("0")
