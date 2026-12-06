"""O PEDIDO DE MESA, sem comanda: a conta é da mesa.

O PDV abre a mesa pelo `/orders/submit/` com `order_type="table"`, `table` e
`guests` (pessoas sentadas), lança e manda para a cozinha pelo mesmo UUID e no
fim cobra por ele — o pagamento libera a mesa. Enquanto o pedido está aberto a
mesa fica ocupada, e o salão vê as cadeiras ocupadas pela quantidade de pessoas.
"""
from django.core.exceptions import ValidationError

from apps.orders.models import Order

#: Pessoas numa mesa: o bastante para mesa juntada, sem aceitar número de digitação errada.
MAX_PESSOAS = 99


def abrir(restaurant, user, order_id, dados, extras, conflito):
    from apps.orders.services import create_order

    mesa, guests = _mesa(restaurant, dados.get("table")), numero_de_pessoas(dados.get("guests"))
    try:
        return create_order(restaurant=restaurant, order_type=Order.TYPE_TABLE, user=user, id=order_id,
                            metafields=dados.get("metafields"), table=mesa,
                            guests=guests, **extras)
    except ValidationError as exc:
        # Mesa já aberta (por outro caixa, ou com comandas): é estado, não corpo errado.
        raise conflito(f"A mesa {mesa.number} já está em uso: {' '.join(exc.messages)} Atualize as mesas.") from exc


def pessoas(pedido, dados):
    """Reenvio do pedido de mesa com outra quantidade de pessoas: a mesa aberta acompanha. Devolve o pedido."""
    if "guests" not in dados or pedido.order_type != Order.TYPE_TABLE or pedido.status != Order.STATUS_OPEN:
        return pedido
    novo = numero_de_pessoas(dados.get("guests"))
    if novo != pedido.guests:
        pedido.guests = novo
        pedido.save(update_fields=["guests", "updated_at"])
    return pedido


def numero_de_pessoas(valor):
    if valor in (None, ""):
        return 0
    try:
        n = int(valor)
    except (TypeError, ValueError):
        raise ValidationError("Número de pessoas inválido.") from None
    if not 0 <= n <= MAX_PESSOAS:
        raise ValidationError(f"Número de pessoas entre 0 e {MAX_PESSOAS}.")
    return n


def _mesa(restaurant, mesa_id):
    from apps.restaurants.models import Table

    if not mesa_id:
        raise ValidationError("Informe a mesa do pedido.")
    try:
        mesa = Table.objects.filter(pk=mesa_id, restaurant=restaurant, is_active=True).first()
    except (ValueError, ValidationError):
        mesa = None
    if mesa is None:
        raise ValidationError("Mesa não encontrada neste restaurante.")
    return mesa
