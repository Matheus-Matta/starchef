"""`POST /orders/submit/` — a venda inteira num envio (ver `venda_inteira.py`)."""
from django.core.exceptions import ValidationError
from rest_framework import status
from rest_framework.response import Response


def responder(viewset, request):
    from apps.orders.command_item_launch import AnotacaoEmConflito
    from apps.orders import venda_assinada
    from apps.orders.conflitos import ConflitoComDestino
    from apps.orders.venda_inteira import VendaEmConflito, executar
    from apps.payments.recebimento_por_uuid import RecebimentoEmConflito
    from apps.payments.serializers import PaymentSerializer
    from apps.payments.terminals import (
        CashSessionConflict,
        CashSessionForbidden,
        installation_id_from_request,
        terminal_from_request,
    )
    from apps.payments.views import cash_session_error_response

    restaurante = _restaurante_da_venda(request)
    if restaurante is None:
        return Response({"detail": "Selecione um restaurante dentro do seu acesso."},
                        status=status.HTTP_400_BAD_REQUEST)
    simular = bool(request.data.get("simular"))
    terminal = terminal_from_request(request, restaurant=restaurante)
    from functools import partial

    from apps.orders.views import DISCOUNT_PERMISSION, _can_authorize_cancellation

    autorizar_desconto = partial(_can_authorize_cancellation, request, restaurante,
                                 restaurante.account_id, permission=DISCOUNT_PERMISSION)

    def montar(pedido, recebimentos, nova):
        # Relido com os prefetches do viewset: o pedido avulso fazia o
        # serializer buscar produto, restaurante e adicionais item a item
        # (~0,7 s em 50 itens). Pelo `all_objects`, e não por
        # `viewset.queryset`: aquele foi montado na importação, sem conta
        # ativa, e não acha pedido nenhum — caía sempre no avulso. O pedido é
        # o desta requisição, já autorizado.
        pedido = (
            type(pedido).all_objects.select_related("command")
            .prefetch_related(*viewset.queryset._prefetch_related_lookups)
            .filter(pk=pedido.pk).first()
        ) or pedido
        return {
            # Enxuto: o item sem o que nenhum PDV lê (`CAMPOS_FORA_DA_VENDA`).
            "order": viewset.get_serializer(
                pedido, context={**viewset.get_serializer_context(), "enxuto": True}).data,
            "payments": PaymentSerializer(recebimentos, many=True).data,
            "created": nova,
        }

    try:
        corpo = executar(
            restaurant=restaurante, user=request.user, dados=request.data, responder=montar,
            simular=simular, terminal=terminal, installation_id=installation_id_from_request(request),
            autorizar_desconto=autorizar_desconto,
            assinada=not simular and venda_assinada.verificar(request.data, terminal, request.user),
        )
    except (CashSessionConflict, CashSessionForbidden) as exc:
        return cash_session_error_response(exc)
    except ConflitoComDestino as exc:
        # Com o código e o pedido: o PDV abre a conta certa em vez do erro.
        return exc.resposta()
    except (VendaEmConflito, RecebimentoEmConflito, AnotacaoEmConflito) as exc:
        # 409, não 400: o corpo está certo, o estado é que diverge — e o PDV
        # reenvia 400 para sempre.
        return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
    except ValidationError as exc:
        return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
    if not simular and isinstance(request.data.get("nota"), dict):
        corpo["nota"] = _nota_junto(request, corpo["order"]["id"], request.data["nota"])
    codigo = status.HTTP_201_CREATED if corpo["created"] and not simular else status.HTTP_200_OK
    return Response(corpo, status=codigo)


def _nota_junto(request, order_id, dados):
    """A NFC-e que o StarChef Desktop já emitiu vem junto da venda: um envio, uma resposta.

    `{xml}` registra a nota (o mesmo de `POST /invoices/register/`); `{recusa}` guarda por
    que a venda está sem nota. Depois da venda gravada, e nunca a desfaz: falhando, a
    resposta diz por quê (`registrada: false`) e o desktop manda pelo `/invoices/register/`
    de sempre. StarChef sem este campo nem responde `nota`: o desktop entende o mesmo.
    """
    from apps.invoices.nota_do_desktop import NotaEmConflito, registrar, registrar_recusa
    from apps.orders.models import Order
    from apps.payments.terminals import installation_id_from_request

    pedido = Order.all_objects.filter(pk=order_id).first()
    try:
        if dados.get("recusa"):
            registrar_recusa(pedido, dados["recusa"], user=request.user)
            return {"registrada": True}
        nota, _criada = registrar(pedido, dados.get("xml"), user=request.user,
                                  terminal=installation_id_from_request(request))
    except (NotaEmConflito, ValidationError) as exc:
        return {"registrada": False, "detail": "; ".join(getattr(exc, "messages", None) or [str(exc)])}
    return {"registrada": True, "chave": nota.access_key, "status": nota.status}


def _restaurante_da_venda(request):
    """O web pode escolher a unidade; usuário fixo continua preso à própria."""
    from apps.core.access import is_tenant_admin
    from apps.restaurants.models import Restaurant

    profile = getattr(request.user, "profile", None)
    selected = request.data.get("restaurant")
    if not selected:
        return getattr(profile, "restaurant", None)
    restaurant = Restaurant.objects.filter(account=request.account, pk=selected).first()
    if restaurant is None:
        return None
    if profile and profile.restaurant_id and profile.restaurant_id != restaurant.pk:
        if not is_tenant_admin(request.user):
            return None
    return restaurant
