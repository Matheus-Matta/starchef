"""A VENDA ASSINADA PELO TERMINAL entra como o caixa a concluiu.

O StarChef Desktop vende sem perguntar nada ao servidor: preço, desconto e
cupom são conferidos lá, com o que foi baixado no login, e a venda chega aqui
depois — às vezes horas depois, pela fila. Até lá o cupom pode ter esgotado,
a regra de desconto pode ter mudado e o total recalculado aqui pode ser outro.
Recusar não desfaz nada: o cliente já pagou e levou. Só deixava a venda presa
na fila e o caixa do dia sem fechar.

Cada instalação tem uma chave Ed25519 (a privada fica no cofre do Windows) e
assina a venda que concluiu. Com a assinatura válida:

* o desconto vale como "venda assinada pelo terminal" (o caixa já o liberou lá);
* o cupom recusado aqui vira desconto do mesmo valor;
* o total que não bate é acertado no desconto — menos quando o CONSUMO
  diverge: a conta aqui tem item que o caixa não viu (o garçom lançou na
  mesma mesa), ou falta item que o caixa cobrou (parte da comanda foi cobrada
  em outro caixa, o garçom cancelou). Isso continua recusado ("o total
  mudou"): acertar no desconto daria o consumo de graça, ou cobraria duas
  vezes o que já foi pago em outra conta.

Nada some: cada divergência fica na auditoria do pedido (`order_*_from_terminal`).
A chave é gravada na primeira venda assinada (o terminal nasce sozinho, ver
`terminals.resolve_terminal`). Outra chave na mesma instalação (o cofre do
Windows se perdeu) só vale numa venda de gerente, que passa a valer no lugar
da antiga — o operador de caixa não troca a chave. Terminal revogado não assina. Sem assinatura, ou
com uma que não confere, a venda segue as regras de sempre.
"""
import base64
import binascii
import json
from decimal import Decimal

from django.db import transaction

from apps.core.api_errors import CouponRejected
from apps.core.audit import record_audit
from apps.core.models import AuditLog
from apps.core.numbers import parse_money
from apps.orders.conflitos import ConflitoComDestino
from apps.orders.models import Order
from apps.orders.venda_inteira_partes import conferir_total

#: O que a assinatura cobre: tudo que muda o valor e a forma da venda. O
#: terminal assina exatamente estes campos (os que vieram), na mesma forma.
CAMPOS = ("id", "restaurant", "order_type", "customer", "table", "guests", "commands", "command_items",
          "items", "close", "expected_total", "payments", "precos_do_terminal")


def canonico(dados):
    """JSON com chaves ordenadas e sem espaços: o mesmo texto que o terminal assinou."""
    parte = {campo: dados[campo] for campo in CAMPOS if campo in dados}
    return json.dumps(parte, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def verificar(dados, terminal, user=None):
    """A venda veio assinada por ESTE terminal? Primeira assinatura: grava a chave."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    assinatura = dados.get("assinatura")
    if not isinstance(assinatura, dict) or terminal is None or not terminal.is_active or terminal.revoked_at:
        return False
    from apps.core.access import has_role_at_least
    chave = str(assinatura.get("chave") or "")
    trocada = bool(terminal.public_key) and terminal.public_key != chave
    if trocada and not has_role_at_least(user, "manager"):
        return False
    try:
        publica = Ed25519PublicKey.from_public_bytes(base64.b64decode(chave, validate=True))
        publica.verify(base64.b64decode(str(assinatura.get("valor") or ""), validate=True), canonico(dados))
    except (InvalidSignature, ValueError, binascii.Error):
        return False
    if terminal.public_key != chave:
        anterior, terminal.public_key = terminal.public_key, chave
        terminal.save(update_fields=["public_key", "updated_at"])
        record_audit(action=AuditLog.ACTION_UPDATED, instance=terminal, actor=user,
                     metadata={"event": "pdv_terminal_key_registered", "public_key": chave, "anterior": anterior})
    return True


def autorizacao(autorizar_desconto, assinada):
    """O desconto da venda assinada foi liberado no terminal; sem assinatura, como sempre.

    A de sempre vem primeiro: a senha do restaurante (ou o login de quem
    libera) que veio junto fica registrada como tal, não só como "o terminal".
    """
    if not assinada:
        return autorizar_desconto

    def liberar():
        if autorizar_desconto is not None:
            aprovado, quem, como = autorizar_desconto()
            if aprovado:
                return aprovado, quem, como
        return True, None, Order.AUTHORIZATION_TERMINAL

    return liberar


def fechar(pedido, user, fechamento, autorizar_desconto=None, assinada=False):
    """Taxa, desconto, CPF/CNPJ e cupom — o `/close/`, no mesmo envio.

    Ia à parte antes de pagar: mais uma chamada que podia cair do outro lado
    numa troca loja/nuvem. Pedido já pago não se fecha de novo (reenvio).
    """
    if not fechamento:
        return
    from apps.orders.services import close_order

    pedido.refresh_from_db()
    if pedido.payment_status == Order.PAYMENT_PAID:
        return
    campos = {
        "marcar_aguardando": True,
        "discount": fechamento.get("discount", 0),
        "service_fee": fechamento.get("service_fee"),
        "service_fee_enabled": fechamento.get("service_fee_enabled"),
        "fiscal_customer_cpf": fechamento.get("fiscal_customer_cpf"),
        "fiscal_customer_cnpj": fechamento.get("fiscal_customer_cnpj"),
        "expected_total": fechamento.get("expected_total"),
        "coupon_code": fechamento.get("coupon_code"),
        # A senha de ações do caixa (ou o login de quem libera) vem no corpo, como no `/close/`.
        "authorize_discount": autorizacao(autorizar_desconto, assinada),
    }
    if not (assinada and fechamento.get("coupon_code")):
        close_order(pedido, user, **campos)
        return
    try:
        with transaction.atomic():
            close_order(pedido, user, **campos)
    except CouponRejected as exc:
        # O cliente ganhou o desconto no caixa: ele fica, como desconto.
        valor = parse_money(fechamento.get("coupon_cents") or 0, field="coupon_cents")
        pedido.refresh_from_db()
        close_order(pedido, user, **{**campos, "coupon_code": "",
                                     "discount": parse_money(campos["discount"] or 0, field="discount") + valor})
        _auditar(pedido, user, "order_coupon_from_terminal", codigo=str(fechamento.get("coupon_code")),
                 motivo=str(exc.detail), valor=str(valor))


def conferir(pedido, user, dados, assinada=False):
    """O total que o caixa cobrou. Assinada e diferente: acerta no desconto em vez de recusar."""
    try:
        conferir_total(pedido, dados)
    except ConflitoComDestino as exc:
        if not assinada or exc.code_pdv != "total_mudou" or _consumo_diverge(pedido, dados):
            raise
        _acertar(pedido, user, parse_money(dados["expected_total"], field="expected_total"))


def _consumo_diverge(pedido, dados):
    """Os itens do pedido aqui não são os que o caixa cobrou (mesmos ids, mesmas quantidades).

    O garçom que lança o mesmo produto na mesma mesa SOMA na linha que já
    existe (`add_order_item`, item sem id): o id é o que o caixa viu, a
    quantidade não. As linhas do PDV sempre têm id e nunca são somadas.
    """
    from apps.core.numbers import parse_quantity
    from apps.orders.models import OrderItem

    vistos = {}
    for linha in dados.get("items") or []:
        if isinstance(linha, dict) and linha.get("id"):
            vistos[str(linha["id"])] = parse_quantity(linha.get("weight_kg") or linha.get("quantity"), default=1)
    anotacoes = {str(x) for x in dados.get("command_items") or []}
    vivos = list(OrderItem.all_objects.filter(order=pedido)
                 .exclude(status__in=[OrderItem.STATUS_CANCELLED, OrderItem.STATUS_COMPED]))
    aqui = {str(item.pk): item.quantity for item in vivos if item.command_item_id is None}
    anexadas = {str(item.command_item_id) for item in vivos if item.command_item_id is not None}
    if anotacoes and anexadas != anotacoes:
        return True  # anotação que não é desta conta, ou cobrada em outra
    return aqui != vistos  # item a mais, a menos, ou com outra quantidade


def _acertar(pedido, user, cobrado):
    from django.utils import timezone

    from apps.orders.services import recalculate_order

    pedido.refresh_from_db()
    conta = pedido.total
    # Conta maior: o desconto cresce a diferença. Menor: o desconto encolhe até
    # zero; o que sobrar além disso sai como troco no recebimento.
    desconto = max(pedido.discount + conta - cobrado, Decimal("0.00"))
    pedido.discount = desconto
    pedido.discount_authorization = Order.AUTHORIZATION_TERMINAL if desconto > 0 else ""
    pedido.discount_authorized_by = None
    pedido.discount_authorized_at = timezone.now() if desconto > 0 else None
    pedido.save(update_fields=["discount", "discount_authorization", "discount_authorized_by",
                               "discount_authorized_at", "updated_at"])
    recalculate_order(pedido)
    pedido.refresh_from_db()
    _auditar(pedido, user, "order_total_from_terminal", cobrado=str(cobrado), conta=str(conta),
             desconto=str(desconto), total=str(pedido.total))


def _auditar(pedido, user, evento, **dados):
    record_audit(action=AuditLog.ACTION_UPDATED, instance=pedido, actor=user, metadata={"event": evento, **dados})
