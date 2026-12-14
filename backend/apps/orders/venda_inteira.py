"""A venda inteira num envio só: pedido, itens, comandas e recebimentos.

O PDV monta a venda na memória e manda UM payload quando ela precisa existir:
na cozinha, no "pagar depois" ou no "concluir" (com os recebimentos juntos).
Antes eram uma chamada para criar o pedido, uma por item, uma para anexar as
comandas e uma por recebimento — e uma troca loja/nuvem no meio deixava
metade da venda em cada servidor.

Tudo numa transação: entra inteiro ou não entra. E tudo com o UUID que o PDV
deu, então o reenvio (rede caiu, desvio para a nuvem, "pagar depois" e depois
pagar) acrescenta só o que é novo e devolve a mesma venda — nunca duplica:

* pedido: o UUID do corpo; existindo, é o mesmo pedido;
* item: o UUID da linha; existindo, já foi lançado;
* comanda: anexa só o que ela ainda tem A COBRAR fora deste pedido — e, com
  `command_items`, só as anotações que o caixa VIU (o lançado depois fica para
  a próxima conta); o item que nasce da anotação tem UUID calculado;
* recebimento: `register_payment` com o UUID (`recebimento_por_uuid.py`).

`simular=True` faz tudo e desfaz no fim: é o total oficial (taxa, promoção,
cupom) para a tela de pagamento, sem gravar nada. Tempo real e notificações
saem em `on_commit`, então nada escapa da simulação.
"""
from django.core.exceptions import ValidationError
from django.db import transaction

from apps.core import uuid_do_aparelho
from apps.core.audit import auditoria_em_lote
from apps.orders.venda_inteira_itens import lancar_itens
from apps.synchronization.services import outbox_lote
from apps.core.tenant import tenant_context
from apps.orders.conflitos import ConflitoComDestino
from apps.orders import pedido_de_mesa, preco_do_terminal, venda_assinada
from apps.orders.models import Order, OrderItem
from apps.orders.venda_inteira_partes import receber

TIPOS = {Order.TYPE_COUNTER, Order.TYPE_COMMAND, Order.TYPE_DELIVERY, Order.TYPE_TAKEAWAY, Order.TYPE_TABLE}


class VendaEmConflito(Exception):
    """O corpo está certo; o estado é que não aceita (409, não 400)."""


#: Partes da venda que são LISTAS, e se cada elemento é um objeto.
_LISTAS = {"items": True, "payments": True, "commands": False}


def _conferir_formato(dados):
    """O formato do corpo, conferido uma vez, antes de qualquer gravação.

    Cada etapa fazia `linha.get(...)` confiando que recebia uma lista de
    objetos: `"items": "abc"` ou `"payments": "dinheiro"` viravam
    `AttributeError` — 500 para um erro de quem montou o corpo.
    """
    for campo, de_objetos in _LISTAS.items():
        valor = dados.get(campo)
        if valor in (None, ""):
            continue
        if not isinstance(valor, list):
            raise ValidationError(f"`{campo}` precisa ser uma lista.")
        if de_objetos and not all(isinstance(linha, dict) for linha in valor):
            raise ValidationError(f"Cada elemento de `{campo}` precisa ser um objeto.")


def executar(*, restaurant, user, dados, responder, simular=False, terminal=None,
             installation_id="", autorizar_desconto=None, assinada=False, sem_gaveta=False):
    """Grava (ou simula) a venda e devolve `responder(pedido, recebimentos, nova)`.

    `responder` roda DENTRO da transação: na simulação é a única chance de ler
    o pedido antes de ele ser desfeito. `assinada`: ver `venda_assinada.py`.
    `sem_gaveta`: venda cobrada fora do StarChef (POS Controle), ver
    `register_payment`.
    """
    order_id = uuid_do_aparelho.ler(dados.get("id"), "pedido")
    if order_id is None:
        raise ValidationError("Informe o identificador do pedido.")
    _conferir_formato(dados)
    # A captura da sincronização da venda sai junta no fim, ainda nesta
    # transação; na simulação, que é desfeita, nem é montada (`outbox_lote`).
    captura = outbox_lote.descartando() if simular else outbox_lote.em_lote()
    with tenant_context(restaurant.account), transaction.atomic():
        # A auditoria por dentro: sai antes da captura, que sincroniza também
        # os registros dela.
        with captura, auditoria_em_lote(descartar=simular):
            pedido, nova = _pedido(restaurant, user, order_id, dados)
            _nota_no_terminal(pedido, dados)
            lancar_itens(pedido, user, dados.get("items") or [], assinada and preco_do_terminal.vale(dados))
            _comandas(pedido, user, dados.get("commands") or [], nova, dados.get("command_items"))
            _cozinha(pedido, user, dados.get("kitchen"))
            venda_assinada.fechar(pedido, user, dados.get("close"), autorizar_desconto, assinada)
            if not simular:
                venda_assinada.conferir(pedido, user, dados, assinada)
            recebimentos = [] if simular else receber(
                pedido, user, dados.get("payments") or [], terminal, installation_id,
                assinada=assinada, sem_gaveta=sem_gaveta)
        pedido.refresh_from_db()
        resposta = responder(pedido, recebimentos, nova)
        if simular:
            transaction.set_rollback(True)
    return resposta


def _pedido(restaurant, user, order_id, dados):
    from apps.orders.services import create_order

    existente = Order.all_objects.select_for_update(of=("self",)).filter(pk=order_id).first()
    if existente is not None:
        if existente.restaurant_id != restaurant.pk or existente.deleted_at is not None:
            raise VendaEmConflito("Este pedido não pode mais ser alterado: atualize a tela.")
        return pedido_de_mesa.pessoas(existente, dados), False
    tipo = Order.TYPE_COMMAND if dados.get("commands") else (dados.get("order_type") or Order.TYPE_COUNTER)
    if tipo not in TIPOS:
        raise ValidationError("Tipo de pedido inválido.")
    extras = {"customer_id": dados["customer"]} if dados.get("customer") else {}
    if tipo == Order.TYPE_TABLE:
        return pedido_de_mesa.abrir(restaurant, user, order_id, dados, extras, VendaEmConflito), True
    return create_order(restaurant=restaurant, order_type=tipo, user=user, id=order_id,
                        metafields=dados.get("metafields"), **extras), True


def _nota_no_terminal(pedido, dados):
    """`nota_no_terminal`: o desktop emite a NFC-e desta venda; a nuvem não.

    Só liga, nunca desliga: o reenvio sem a marca (versão antiga do desktop)
    não pode fazer a nuvem emitir a nota que o terminal já emitiu.
    """
    if dados.get("nota_no_terminal") is True and not pedido.fiscal_by_terminal:
        pedido.fiscal_by_terminal = True
        pedido.save(update_fields=["fiscal_by_terminal"])


def _comandas(pedido, user, comandas, nova, vistas=None):
    from apps.orders.command_billing import attach_commands_to_order

    if not comandas:
        return
    if not nova:
        # Reenvio ou "pagar depois": só a comanda que ainda tem o que cobrar
        # FORA deste pedido. A que já está toda aqui (ou já foi paga) é a
        # mesma venda chegando de novo, não "nada a cobrar".
        neste = set(OrderItem.objects.filter(order=pedido).exclude(command_item=None)
                    .values_list("command_item_id", flat=True))
        comandas = [c for c in comandas
                    if set(_cobraveis(c, vistas)) - neste]
        if not comandas:
            return
    try:
        attach_commands_to_order(order=pedido, command_ids=comandas, user=user, only_items=vistas)
    except ConflitoComDestino:
        raise  # já diz para onde o PDV deve ir
    except ValidationError as exc:
        raise VendaEmConflito(" ".join(exc.messages)) from exc


def _cozinha(pedido, user, envio):
    """Manda à produção o que está pendente — o F9, no mesmo envio.

    Sem pendente (reenvio, ou tudo já foi), não manda nada de novo.
    """
    if not envio or not OrderItem.objects.filter(order=pedido, status=OrderItem.STATUS_PENDING).exists():
        return
    from apps.orders.services import send_order_to_kitchen

    send_order_to_kitchen(pedido, user, client_batch_serial=envio.get("client_batch_serial"),
                          offline_printed=bool(envio.get("offline_printed")))


def _cobraveis(comanda, vistas):
    from apps.orders.command_billing import billable_items_of

    pendentes = billable_items_of([comanda])
    if vistas is not None:
        pendentes = pendentes.filter(pk__in=list(vistas))
    return pendentes.values_list("pk", flat=True)
