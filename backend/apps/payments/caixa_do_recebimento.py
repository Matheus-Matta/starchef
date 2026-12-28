"""O CAIXA DE UM RECEBIMENTO: o aberto de quem recebe — ou o turno já fechado
em que a venda aconteceu, quando ela chega atrasada.

O StarChef Desktop vende sem rede e manda a venda depois, pela fila. Se ela foi
recusada por outro motivo (o total mudou, faltou a forma de pagamento) e o
turno fechou antes do reenvio, o caixa dela não estava mais aberto aqui: a
venda era recusada de novo ("a sessão de caixa… não está mais aberta") ou ia
para o turno de agora, que não tinha aquele dinheiro na gaveta e fechava com
falta.

A venda ASSINADA pelo terminal (`orders/venda_assinada.py`) entra no turno em
que aconteceu, mesmo fechado — do mesmo operador e do mesmo terminal, como
sempre. O dinheiro dela já estava na gaveta quando o turno foi contado: o
esperado e a diferença do turno são refeitos com ela (`recontar`), o valor
contado não muda, e fica na auditoria do caixa. Turno que não existe aqui
(abertura recusada, cancelado) continua recusado: o PDV manda no caixa aberto.

O turno é do OPERADOR, mas quem manda a fila é quem estiver logado no PDV
agora. A venda de um turno de outro operador ficava presa no terminal até ele
entrar de novo (ou ia para o caixa de quem estava, com o dinheiro na gaveta
errada). A venda assinada prova que foi concluída NESTE terminal: ela entra no
turno dela se ele foi aberto neste mesmo terminal — aberto ou já encerrado —,
seja quem for o operador logado. O movimento de caixa fica em nome do dono do
turno, e quem enviou fica na auditoria (`late_sale_sent_by_other_operator`).
Turno de outro terminal continua recusado: a assinatura é desta máquina.
"""
from django.core.exceptions import ValidationError
from django.db.models import Q, Sum

from apps.core.audit import record_audit
from apps.core.models import AuditLog
from apps.payments.models import CashRegister
from apps.payments.terminals import assert_session_owner

#: Turno encerrado que ainda recebe a venda atrasada: fechado, ou com o
#: fechamento esperando o gerente (o valor contado já está gravado).
FECHADO = (Q(status__in=(CashRegister.STATUS_CLOSED, CashRegister.STATUS_CLOSED_DIFFERENCE))
           | Q(status=CashRegister.STATUS_PENDING_APPROVAL, pending_operation="closing"))

NAO_ABERTO = ("A sessão de caixa usada neste pagamento não está mais aberta "
              "para este operador. Revise a venda antes de sincronizar.")


def caixa(order, user, cash_register_id, *, terminal=None, installation_id="", turno_fechado=False):
    """O caixa do recebimento. `turno_fechado`: venda assinada pode cair no turno já encerrado."""
    if not cash_register_id:
        from apps.payments.services import get_open_cash_register

        return get_open_cash_register(order.restaurant, user=user)
    todos = (CashRegister.objects.select_related("opened_by", "opened_terminal", "cash_station")
             .filter(pk=cash_register_id, restaurant=order.restaurant))
    deste = todos.filter(opened_by=user)
    cash_register = deste.filter(status=CashRegister.STATUS_OPEN).first()
    if cash_register is None and turno_fechado:
        cash_register = deste.filter(FECHADO).select_for_update(of=("self",)).first()
        if cash_register is None and terminal is not None:
            # Turno de outro operador, aberto NESTE terminal: a venda assinada entra nele.
            outro = (todos.filter(opened_terminal=terminal).exclude(opened_by=user)
                     .filter(Q(status=CashRegister.STATUS_OPEN) | FECHADO).select_for_update(of=("self",)).first())
            if outro is not None:
                record_audit(action=AuditLog.ACTION_UPDATED, instance=outro, actor=user, metadata={
                    "event": "late_sale_sent_by_other_operator", "order": str(order.pk), "sequence": order.sequence,
                    "owner": str(outro.opened_by_id), "sent_by": str(getattr(user, "pk", ""))})
                outro.dono_da_venda_atrasada = outro.opened_by  # o movimento fica em nome dele (`operador`)
                return outro
    if cash_register is None:
        raise ValidationError(NAO_ABERTO)
    # O dinheiro entra na gaveta de UM terminal. Aceitar o recebimento
    # de outra máquina somaria ao saldo de uma sessão que não é dela.
    assert_session_owner(cash_register, user=user, terminal=terminal, installation_id=installation_id)
    return cash_register


def operador(cash_register, user):
    """Em nome de quem fica o movimento: de quem recebe, ou do dono do turno na venda atrasada de outro operador."""
    return getattr(cash_register, "dono_da_venda_atrasada", None) or user


def recontar(cash_register, order, user):
    """Turno já fechado que recebeu a venda atrasada: esperado e diferença com ela."""
    if cash_register is None or cash_register.status == CashRegister.STATUS_OPEN or cash_register.actual_amount is None:
        return
    antes = cash_register.difference_amount
    esperado = cash_register.movements.filter(status="approved").aggregate(value=Sum("amount"))["value"] or 0
    cash_register.expected_amount = esperado
    cash_register.difference_amount = cash_register.actual_amount - esperado
    cash_register.save(update_fields=["expected_amount", "difference_amount", "updated_at"])
    record_audit(action=AuditLog.ACTION_UPDATED, instance=cash_register, actor=user, metadata={
        "event": "late_sale_on_closed_register", "order": str(order.pk), "sequence": order.sequence,
        "difference_before": str(antes), "difference_after": str(cash_register.difference_amount)})
