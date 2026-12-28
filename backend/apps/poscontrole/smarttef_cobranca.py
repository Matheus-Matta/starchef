"""Mandar para a maquininha: cobrar, cancelar, pedir estorno e imprimir.

A cobrança nasce PENDENTE (PDT). Quem lança o recebimento é o retorno da
maquininha (`smarttef_status.aplicar`, pelo webhook ou pela consulta) — nunca
o clique em Cobrar: o cliente ainda pode recusar o cartão.
"""
import uuid
from decimal import Decimal, InvalidOperation

from django.db import IntegrityError, transaction
from django.db.models import Sum

from apps.orders.models import Order
from apps.payments.models import Payment
from apps.poscontrole.models import CardSmartTef
from apps.poscontrole.smarttef_cliente import ClienteSmartTef, SmartTefErro
from apps.poscontrole.smarttef_formas import FORMAS
from apps.poscontrole.smarttef_imagem import imagens_do_texto

MINIMO = Decimal("1.00")  # `value` >= 1 na documentação do Smart TEF


class CobrancaInvalida(Exception):
    """Pedido de cobrança com dado errado (400)."""


class SmartTefConflito(Exception):
    """O estado do pedido ou do card não permite isso agora (409)."""


class SmartTefRecusou(Exception):
    """O Smart TEF respondeu, mas recusou (502 para quem clicou)."""


def _cliente(integracao, cliente):
    if cliente is None and not (integracao.smarttef_token and integracao.smarttef_chave):
        raise CobrancaInvalida("Preencha o token da loja e o Gateway Token do Smart TEF na integração.")
    return cliente or ClienteSmartTef(integracao)


def _falta_pagar(pedido):
    pago = pedido.payments.filter(status=Payment.STATUS_APPROVED).aggregate(v=Sum("amount"))["v"]
    return pedido.total - (pago or Decimal("0.00"))


def _valor(valor, falta):
    if valor in (None, ""):
        return falta
    try:
        valor = Decimal(str(valor)).quantize(Decimal("0.01"))
    except InvalidOperation as erro:
        raise CobrancaInvalida(f"Valor inválido: {valor}.") from erro
    if valor > falta:
        raise CobrancaInvalida(f"O valor passa do que falta pagar (R$ {falta}).")
    return valor


def cobrar(*, integracao, pedido, usuario, valor=None, forma="OTHERS", parcelas=1, serial_pos=None, cliente=None):
    cliente = _cliente(integracao, cliente)
    forma = str(forma or "OTHERS").upper()
    if forma not in FORMAS:
        raise CobrancaInvalida(f"Forma {forma} desconhecida. Use {', '.join(FORMAS)}.")
    parcelas = int(parcelas or 1)
    if parcelas < 1 or (parcelas > 1 and forma != "CREDIT"):
        raise CobrancaInvalida("Parcelar só no crédito, com 1 parcela ou mais.")
    serial = integracao.smarttef_serial_pos if serial_pos is None else serial_pos
    with transaction.atomic():
        # A trava do pedido enfileira dois caixas clicando juntos; o índice
        # único condicional do card é a defesa final (`models_smarttef.py`).
        pedido = Order.all_objects.select_for_update().get(pk=pedido.pk)
        if pedido.status in (Order.STATUS_CANCELLED, Order.STATUS_REFUNDED) or (
                pedido.payment_status == Order.PAYMENT_PAID):
            raise SmartTefConflito("O pedido já está pago, cancelado ou estornado.")
        if CardSmartTef.all_objects.filter(pedido=pedido, tipo=CardSmartTef.TIPO_PAGAMENTO,
                                           status__in=CardSmartTef.AGUARDANDO).exists():
            raise SmartTefConflito("Já há uma cobrança deste pedido aguardando na maquininha.")
        valor = _valor(valor, _falta_pagar(pedido))
        if valor < MINIMO:
            raise CobrancaInvalida("O Smart TEF só cobra a partir de R$ 1,00.")
        card_id = uuid.uuid4()
        try:
            resposta = cliente.criar_cobranca(valor=valor, forma=forma, parcelas=parcelas,
                                              charge_id=str(card_id), serial_pos=serial)
        except SmartTefErro as falha:
            raise SmartTefRecusou(str(falha)) from falha
        try:
            with transaction.atomic():
                return CardSmartTef.all_objects.create(
                    id=card_id, account=pedido.account, restaurant=pedido.restaurant, branch=pedido.branch,
                    integracao=integracao, tipo=CardSmartTef.TIPO_PAGAMENTO, pedido=pedido, valor=valor,
                    identificador=resposta["payment_identifier"], forma_pedida=forma, serial_pos=serial or "",
                    status=resposta.get("payment_status") or "PDT", dados=resposta,
                    created_by=usuario, updated_by=usuario)
        except IntegrityError as erro:
            cliente.cancelar_cobranca(resposta["payment_identifier"])
            raise SmartTefConflito("Já há uma cobrança deste pedido aguardando na maquininha.") from erro


def _mudar(card, permitido, acao, novo_status, cliente):
    with transaction.atomic():
        card = CardSmartTef.all_objects.select_for_update().select_related("integracao").get(pk=card.pk)
        if card.status not in permitido:
            raise SmartTefConflito(f"Não dá para {acao} um card em {card.status}.")
        cliente = _cliente(card.integracao, cliente)
        try:
            getattr(cliente, f"{acao}_{'cobranca' if card.tipo == card.TIPO_PAGAMENTO else 'impressao'}")(
                card.identificador)
        except SmartTefErro as falha:
            raise SmartTefRecusou(str(falha)) from falha
        # Operação feita pelo ERP NÃO dispara o webhook: o estado muda aqui.
        card.status = novo_status
        card.save(update_fields=["status", "updated_at"])
    return card


def cancelar(card, *, cliente=None):
    """Tira da maquininha o card que ninguém pegou ainda."""
    return _mudar(card, ("PDT",), "cancelar", "CAN_ERP", cliente)


def estornar(card, *, cliente=None):
    """Pede o estorno; quem estorna é a maquininha (o webhook traz o EST)."""
    return _mudar(card, ("CNC",), "estornar", "SOL_EST", cliente)


def imprimir(*, integracao, pedido, usuario, serial_pos=None, cliente=None):
    """O cupom do pedido, em imagem, na impressora da maquininha."""
    from apps.printers.services import _customer_receipt_text

    cliente = _cliente(integracao, cliente)
    serial = integracao.smarttef_serial_pos if serial_pos is None else serial_pos
    cards = []
    for parte, imagem in enumerate(imagens_do_texto(_customer_receipt_text(pedido)), start=1):
        card_id = uuid.uuid4()
        try:
            resposta = cliente.criar_impressao(imagem_base64=imagem, print_id=str(card_id), serial_pos=serial)
        except SmartTefErro as falha:
            raise SmartTefRecusou(str(falha)) from falha
        cards.append(CardSmartTef.all_objects.create(
            id=card_id, account=pedido.account, restaurant=pedido.restaurant, branch=pedido.branch,
            integracao=integracao, tipo=CardSmartTef.TIPO_IMPRESSAO, pedido=pedido, parte=parte,
            identificador=resposta["print_identifier"], serial_pos=serial or "",
            status=resposta.get("print_status") or "PDT", created_by=usuario, updated_by=usuario))
    return cards
