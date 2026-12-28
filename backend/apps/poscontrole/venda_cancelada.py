"""Venda cancelada na POS Controle (`GET /canceledSales`).

Já importada: o pedido daqui é cancelado e os recebimentos estornados, pelo
mesmo `cancel_order` do painel (estoque volta, relatório mostra o estorno; sem
gaveta, porque o dinheiro nunca passou por uma). Ainda não importada (ou com
erro): fica registrada como cancelada e nunca mais é importada — a busca da
mesma rodada pode trazê-la em `/sales` também.
"""
from django.core.exceptions import ValidationError
from django.db import transaction

from apps.poscontrole.models import VendaRecebida
from apps.poscontrole.venda_formato import VendaInvalida, id_da_venda

MOTIVO = "Venda cancelada na POS Controle"


def cancelar(integracao, venda, origem=VendaRecebida.ORIGEM_BUSCA):
    """Devolve `True` se esta chamada cancelou algo (a repetida devolve `False`).

    O pedido que não aceita o cancelamento (nota fora do prazo) continua
    importado, com o motivo na lista: alguém resolve à mão. Sobe `VendaInvalida`.
    """
    from apps.orders.services import cancel_order

    venda_id, recusa = id_da_venda(venda), ""
    with transaction.atomic():
        registro, criado = VendaRecebida.all_objects.select_for_update().get_or_create(
            integracao=integracao, venda_id=venda_id,
            defaults={"account_id": integracao.account_id, "restaurant_id": integracao.restaurant_id,
                      "situacao": VendaRecebida.SITUACAO_CANCELADA, "origem": origem, "dados": venda})
        if criado:
            return True
        if registro.situacao == VendaRecebida.SITUACAO_CANCELADA:
            return False
        if registro.situacao == VendaRecebida.SITUACAO_IMPORTADA and registro.pedido_id:
            try:
                with transaction.atomic():
                    cancel_order(registro.pedido, integracao.operador, MOTIVO)
            except ValidationError as falha:
                recusa = f"Cancelada na POS, mas o pedido não foi cancelado: {' '.join(falha.messages)}"
        if not recusa:
            registro.situacao = VendaRecebida.SITUACAO_CANCELADA
        registro.erro = recusa
        registro.save(update_fields=["situacao", "erro", "updated_at"])
    if recusa:
        raise VendaInvalida(recusa)
    return True
