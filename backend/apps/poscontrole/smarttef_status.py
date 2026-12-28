"""O que a maquininha disse vira estado no StarChef.

Só o estado CONSULTADO no Smart TEF mexe em dinheiro. O corpo do webhook diz
"concluída", mas quem lança o recebimento é a consulta `pooling/order/get` feita
aqui: um aviso forjado (ou velho, chegando fora de ordem) não paga pedido.

    CNC (concluída)  -> lança o recebimento (uma vez: UUID fixo por card)
    EST (estornada)  -> cancela o recebimento que ela lançou
    o resto          -> só atualiza o card (PDT, PROC_PAG, REJ_PAG, CAN_ERP...)
"""
import uuid
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.payments.models import Payment
from apps.payments.services import cancel_payment, get_open_cash_register, register_payment
from apps.poscontrole.models import CardSmartTef
from apps.poscontrole.smarttef_cliente import ClienteSmartTef
from apps.poscontrole.smarttef_formas import SemForma, forma_do_starchef

CONCLUIDA, ESTORNADA = "CNC", "EST"
ESPACO_DO_UUID = uuid.UUID("5d4f2b8e-6c1a-4f1e-9a43-51a7e3f0c2d1")


def uuid_do_recebimento(card):
    return uuid.uuid5(ESPACO_DO_UUID, f"smarttef:{card.identificador}")


def aplicar(card, corpo=None, *, cliente=None):
    """Atualiza o card com o estado do Smart TEF. Devolve o card relido."""
    cliente = cliente or ClienteSmartTef(card.integracao)
    corpo = corpo or {}
    if card.tipo == CardSmartTef.TIPO_PAGAMENTO:
        # Fora da transação: a consulta é rede (até 20s) e não pode segurar a trava.
        dados = cliente.consultar_cobranca(card.identificador)
        status = dados.get("payment_status")
    else:
        dados = corpo or cliente.consultar_impressao(card.identificador)
        status = dados.get("print_status")
    with transaction.atomic():
        # Só a integração vem junto: pedido e pagamento podem ser nulos, e o Postgres recusa
        # FOR UPDATE no lado nulo da junção. Lidos depois da trava, eles também vêm atuais.
        card = CardSmartTef.all_objects.select_for_update().select_related("integracao").get(pk=card.pk)
        if _atrasada(card, status):
            return card
        card.status = status or card.status
        card.dados = dados
        if card.tipo == CardSmartTef.TIPO_PAGAMENTO:
            if card.status == CONCLUIDA and card.pagamento_id is None:
                _lancar(card, dados)
            elif card.status == ESTORNADA:
                _desfazer(card)
            elif card.status != CONCLUIDA:
                card.motivo = str(dados.get("message") or dados.get("reason") or "")[:500]
        card.save(update_fields=["status", "dados", "motivo", "pagamento", "updated_at"])
    return card


def _atrasada(card, status):
    """A consulta é feita antes da trava: uma resposta velha pode ser gravada depois da nova."""
    if card.tipo != CardSmartTef.TIPO_PAGAMENTO:
        return False
    return card.status == ESTORNADA or (card.pagamento_id is not None and status in CardSmartTef.AGUARDANDO)


def _valor(dados, card):
    for chave in ("payment_value", "value"):
        try:
            if dados.get(chave) not in (None, ""):
                return Decimal(str(dados[chave])).quantize(Decimal("0.01"))
        except InvalidOperation:
            continue
    return card.valor


def _lancar(card, dados):
    if card.pedido is None:
        card.motivo = "Cobrança sem pedido: lance o recebimento à mão."
        return
    usuario = card.created_by or card.integracao.operador
    try:
        forma, subtipo = forma_do_starchef(card.integracao, dados.get("payment_type") or card.forma_pedida)
        # Cartão não passa pela gaveta, mas o fechamento lista todas as formas:
        # com o caixa de quem cobrou aberto, o recebimento entra nele.
        sem_caixa = get_open_cash_register(card.pedido.restaurant, user=usuario) is None
        card.pagamento = register_payment(
            order=card.pedido, user=usuario, payment_method_id=forma.pk, amount=_valor(dados, card),
            payment_id=uuid_do_recebimento(card), sem_gaveta=sem_caixa, metadata={
                "card_subtype": subtipo, "origem": "smarttef", "smarttef": card.identificador,
                "nsu": str(dados.get("nsu_host") or ""), "autorizacao": str(dados.get("autorization_code") or ""),
                "bandeira": str(dados.get("card_brand") or ""), "adquirente": str(dados.get("acquirer") or ""),
                "serial_pos": str(dados.get("serial_pos") or card.serial_pos or "")})
        card.motivo = ""
    except (SemForma, ValidationError) as falha:
        card.motivo = (f"A maquininha cobrou, mas o recebimento não entrou: {_texto(falha)} "
                       "Lance à mão ou estorne na maquininha.")


def _desfazer(card):
    pagamento = card.pagamento
    if pagamento is None or pagamento.status != Payment.STATUS_APPROVED:
        return
    try:
        cancel_payment(payment=pagamento, user=card.created_by or card.integracao.operador)
        card.motivo = ""
    except ValidationError as falha:
        card.motivo = f"Estornado na maquininha, mas o recebimento não foi cancelado: {_texto(falha)}"


def _texto(falha):
    mensagens = getattr(falha, "messages", None) or [str(falha)]
    texto = " ".join(str(m) for m in mensagens).strip()
    return texto if texto.endswith(".") else f"{texto}."
