import hashlib
import hmac
from decimal import Decimal

from django.contrib.auth.hashers import check_password
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone

from apps.core.access import has_role_at_least, is_tenant_admin
from apps.core.audit import record_audit
from apps.core.models import AuditLog
from apps.core.numbers import parse_money
from apps.core.tenant import tenant_context
from apps.orders.models import Order
from apps.orders.signals import order_fully_paid
from apps.payments import recebimento_por_uuid
from apps.payments.models import CashMovement, CashRegister, CashStation, Payment, PaymentMethod
from apps.payments.troco import conferir_troco
from apps.payments.terminals import (
    CashSessionConflict,
    active_session_for_station,
    active_session_for_user,
    assert_session_owner,
    occupied_message,
    operator_label,
    terminal_label_of,
)
from apps.restaurants.models import Restaurant, Table


def get_open_cash_register(restaurant, user=None, station=None):
    with tenant_context(restaurant.account):
        qs = CashRegister.objects.filter(restaurant=restaurant, status=CashRegister.STATUS_OPEN)
        if user is not None:
            qs = qs.filter(opened_by=user)
        if station:
            qs = qs.filter(station=station)
        return qs.order_by("-opened_at").first()


@transaction.atomic
def open_cash_register(
    *,
    restaurant=None,
    user,
    opening_amount=Decimal("0.00"),
    notes="",
    station="PDV principal",
    device_identifier="",
    branch=None,
    cash_station=None,
    terminal=None,
):
    """Abre a sessão do caixa — a única não finalizada que ele pode ter.

    Toda a decisão acontece dentro de UMA transação que começa travando a linha
    do `CashStation`. A sequência antiga ("consulta e depois cria") deixava duas
    aberturas simultâneas lerem "livre" antes de qualquer uma gravar; o
    `select_for_update` serializa as duas, e a `UniqueConstraint` parcial do
    modelo é a rede de segurança para o que escapar daqui (outro processo, um
    script, o replay da fila offline).
    """
    # `branch` existe apenas para compatibilidade durante a migração; todo o
    # escopo operacional é resolvido pelo restaurante.
    restaurant = restaurant or getattr(branch, "restaurant", None)
    if restaurant is None:
        raise ValidationError("Informe o restaurante do caixa.")
    with tenant_context(restaurant.account):
        # 1. Trava a linha do caixa: a partir daqui, uma segunda abertura do
        #    mesmo caixa espera esta transação terminar em vez de correr com ela.
        #    Sem caixa cadastrado (cadastros antigos e scripts internos) a trava
        #    é a do restaurante — ainda serializa, só com granularidade maior.
        if cash_station is not None:
            cash_station = CashStation.objects.select_for_update().get(pk=cash_station.pk)
            if cash_station.restaurant_id != restaurant.id or not cash_station.is_active:
                raise ValidationError("O caixa selecionado não pertence ao restaurante ou está inativo.")
            if not cash_station.operators.filter(pk=user.pk).exists():
                raise ValidationError("O operador não está vinculado a este caixa.")
            station = cash_station.name
        else:
            Restaurant.objects.select_for_update().filter(pk=restaurant.pk).first()

        # 2. Alguma sessão ainda ocupa este caixa?
        existing = active_session_for_station(cash_station, for_update=True) if cash_station else None
        if existing:
            raise CashSessionConflict(occupied_message(existing), session=existing)

        # 3. E o operador, já está em outro caixa?
        operator_session = active_session_for_user(restaurant, user)
        if operator_session:
            current_name = (
                operator_session.cash_station.name
                if operator_session.cash_station_id
                else operator_session.station
            )
            raise CashSessionConflict(
                f"Você já possui uma sessão em andamento no caixa {current_name}. "
                "Feche-a antes de abrir outro caixa.",
                session=operator_session,
            )

        # Abertura com "cem reais" digitado no campo virava `InvalidOperation`;
        # com o campo vazio, `Decimal("None")`. Os dois eram 500.
        counted = parse_money(opening_amount, field="opening_amount", default=0)
        previous = (
            CashRegister.objects.filter(
                restaurant=restaurant,
                cash_station=cash_station,
                status__in=[CashRegister.STATUS_CLOSED, CashRegister.STATUS_CLOSED_DIFFERENCE],
            )
            .order_by("-closed_at")
            .first()
        )
        expected = previous.actual_amount if previous and previous.actual_amount is not None else counted
        is_initial = previous is None
        matches = counted == expected
        # 4. Registra usuário e terminal antes de criar — o retrato do nome do
        #    terminal fica gravado na sessão para a auditoria sobreviver a um
        #    "Balcão 01" renomeado depois.
        cash_register = CashRegister.objects.create(
            account=restaurant.account,
            restaurant=restaurant,
            opened_by=user,
            station=station,
            cash_station=cash_station,
            device_identifier=(getattr(terminal, "installation_id", "") or device_identifier)[:255],
            opened_terminal=terminal,
            opened_terminal_label=(terminal.label if terminal is not None else "")[:160],
            opening_amount=counted,
            expected_amount=expected,
            actual_amount=counted,
            difference_amount=counted - expected,
            opening_is_initial=is_initial,
            status=CashRegister.STATUS_OPEN if (is_initial or matches) else CashRegister.STATUS_PENDING_APPROVAL,
            pending_operation="" if (is_initial or matches) else "opening",
            notes=notes,
            created_by=user,
            updated_by=user,
        )
        # 5. A abertura e seu movimento nascem juntos, na mesma transação.
        CashMovement.objects.create(
            account=restaurant.account,
            restaurant=restaurant,
            cash_register=cash_register,
            operator=user,
            movement_type=CashMovement.TYPE_OPENING,
            amount=counted,
            reason="Saldo inicial criado" if is_initial else "Conferência cega de abertura",
            metadata={"event": "INITIAL_BALANCE_CREATED"} if is_initial else {},
            created_by=user,
            updated_by=user,
        )
        record_audit(
            action=AuditLog.ACTION_CREATED,
            instance=cash_register,
            actor=user,
            metadata={
                "event": "open_cash",
                "terminal": getattr(terminal, "installation_id", "") or device_identifier,
                "terminal_label": cash_register.opened_terminal_label,
            },
        )
        return cash_register


@transaction.atomic
def close_cash_register(*, cash_register, user, actual_amount, notes="", terminal=None, installation_id=""):
    with tenant_context(cash_register.account):
        cash_register = (
            CashRegister.objects.select_related("opened_by", "opened_terminal", "cash_station")
            .select_for_update(of=("self",))
            .get(pk=cash_register.pk)
        )
        if cash_register.is_finished:
            raise ValidationError("O caixa já está fechado.")
        # Fechar é uma operação de dono: outro operador (ou a mesma pessoa em
        # outra máquina) precisa passar por uma transferência gerencial.
        assert_session_owner(cash_register, user=user, terminal=terminal, installation_id=installation_id)

        expected = cash_register.movements.filter(status="approved").aggregate(value=Sum("amount"))["value"] or Decimal(
            "0.00"
        )
        # O valor conferido na gaveta é o que fecha o dia: texto ou campo
        # ausente aqui derrubava o fechamento com 500 em vez de pedir o valor.
        actual_amount = parse_money(actual_amount, field="actual_amount")
        cash_register.expected_amount = expected
        cash_register.actual_amount = actual_amount
        cash_register.difference_amount = actual_amount - expected
        # A margem do restaurante decide SE precisa de gerente; não mexe em
        # quanto foi contado nem na diferença, que ficam gravados como são.
        margem = cash_register.restaurant.cash_closing_tolerance
        dentro_da_margem = abs(cash_register.difference_amount) <= margem
        cash_register.status = CashRegister.STATUS_CLOSED if dentro_da_margem else CashRegister.STATUS_PENDING_APPROVAL
        cash_register.pending_operation = "" if dentro_da_margem else "closing"
        cash_register.closed_by = user
        cash_register.closed_at = timezone.now() if dentro_da_margem else None
        cash_register.closed_terminal = terminal or cash_register.opened_terminal
        cash_register.closed_terminal_label = (
            (terminal.label if terminal is not None else cash_register.opened_terminal_label) or ""
        )[:160]
        cash_register.notes = notes
        cash_register.updated_by = user
        cash_register.save()

        CashMovement.objects.create(
            account=cash_register.account,
            restaurant=cash_register.restaurant,
            branch=cash_register.branch,
            cash_register=cash_register,
            operator=user,
            movement_type=CashMovement.TYPE_CLOSING,
            amount=Decimal("0.00"),
            reason="Cash register closed",
            created_by=user,
            updated_by=user,
        )
        record_audit(
            action=AuditLog.ACTION_UPDATED, instance=cash_register, actor=user, metadata={"event": "close_cash"}
        )
        return cash_register


def _require_manager(user):
    if not has_role_at_least(user, "manager"):
        raise ValidationError("Esta operação exige um gerente ou supervisor.")


def _can_self_approve(user):
    """Administrador da conta — ou superusuário da plataforma — pode aprovar a
    própria divergência/sangria, dispensando a validação de segregação.

    Antes da unificação de "perfil de acesso" em cargo único, só o "owner"
    tinha esse bypass (nunca o "admin"); como os dois já eram tratados como
    equivalentes em todo o resto do sistema, o bypass passa a valer para
    qualquer usuário com cargo admin.
    """
    return bool(user.is_superuser or is_tenant_admin(user))


@transaction.atomic
def create_cash_movement(
    *, cash_register, user, movement_type, amount, reason, destination="", terminal=None, installation_id=""
):
    with tenant_context(cash_register.account):
        cash_register = (
            CashRegister.objects.select_related("opened_by", "opened_terminal", "cash_station")
            .select_for_update(of=("self",))
            .get(pk=cash_register.pk)
        )
        if cash_register.status != CashRegister.STATUS_OPEN:
            raise ValidationError("O caixa precisa estar aberto para registrar movimentações.")
        # Sangria e suprimento mexem no dinheiro da sessão: mesma regra do
        # fechamento. Travar só o botão de abrir não impediria a chamada direta.
        assert_session_owner(cash_register, user=user, terminal=terminal, installation_id=installation_id)
        # Sangria sem valor, com texto no lugar do número ou negativa chegavam
        # aqui e estouravam `InvalidOperation` (500) antes desta checagem — ou,
        # com valor ausente, viravam `Decimal("None")`. Erro de preenchimento é
        # 400 com a razão.
        amount = parse_money(amount, field="amount")
        # O motivo é opcional: com fila no caixa, o operador digitava "." só
        # para passar, e o campo obrigatório não registrava nada de útil.
        if amount <= 0:
            raise ValidationError("Informe um valor maior que zero.")
        needs_approval = movement_type in {CashMovement.TYPE_WITHDRAWAL, CashMovement.TYPE_SUPPLY}
        movement = CashMovement.objects.create(
            account=cash_register.account,
            restaurant=cash_register.restaurant,
            branch=cash_register.branch,
            cash_register=cash_register,
            operator=user,
            movement_type=movement_type,
            amount=-amount if movement_type == CashMovement.TYPE_WITHDRAWAL else amount,
            reason=str(reason or "").strip(),
            destination=destination,
            status="pending" if needs_approval else "approved",
            # De onde o lancamento partiu: o relatorio de caixa mostra o
            # terminal, e a sessao pode ter sido transferida de maquina.
            metadata={
                "terminal_installation_id": str(installation_id or ""),
                "terminal_name": (terminal.label if terminal is not None else "") or "",
            },
            created_by=user,
            updated_by=user,
        )
        record_audit(action=AuditLog.ACTION_CREATED, instance=movement, actor=user, metadata={"event": movement_type})
        return movement


@transaction.atomic
def _cash_password_proof(stored_hash, cash_register_id, nonce):
    """HMAC do hash da senha do caixa sobre a operação — ver docstring acima."""
    return hmac.new(
        str(stored_hash or "").encode("utf-8"),
        f"{cash_register_id}:{nonce}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


# Transação PRÓPRIA: aprovar pela web vem sem `Idempotency-Key` e o
# `select_for_update` da sessão virava 500 (ver test_trava_sem_transacao_no_web).
@transaction.atomic
def approve_cash_operation(
    *,
    cash_register,
    user,
    reason,
    movement=None,
    cash_password=None,
    cash_password_proof=None,
    proof_nonce="",
):
    """Autoriza uma divergência de caixa ou uma movimentação pendente.

    A autorização por SENHA do caixa (definida no restaurante) substitui a
    exigência de um gerente logado — habilita a autorização mesmo sem outro
    gerente presente. Sem senha nem prova → exige gerente, como antes.

    ``cash_password_proof`` existe para o PDV que autorizou **offline**. O
    terminal guarda o hash PBKDF2 da senha (é assim que ele já verifica sem
    rede) e prova que o possui devolvendo um HMAC-SHA256 desse hash sobre
    ``{cash_register_id}:{proof_nonce}``. Assim a senha em texto nunca é
    gravada na fila local nem trafega no replay — guardá-la em disco seria pior
    do que a espera que a autorização offline evita.
    """
    authorized_by_password = False
    if cash_password_proof:
        stored = cash_register.restaurant.cash_action_password
        expected = _cash_password_proof(stored, cash_register.pk, proof_nonce)
        if not stored or not hmac.compare_digest(expected, str(cash_password_proof)):
            raise ValidationError("Autorização offline do caixa não pôde ser verificada.")
        authorized_by_password = True
    elif cash_password:
        stored = cash_register.restaurant.cash_action_password
        if not stored or not check_password(cash_password, stored):
            raise ValidationError("Senha de ações do caixa inválida.")
        authorized_by_password = True
    else:
        _require_manager(user)

    reason = reason.strip() if isinstance(reason, str) else ""
    if not reason:
        raise ValidationError("A justificativa gerencial é obrigatória.")
    with tenant_context(cash_register.account):
        cash_register = CashRegister.objects.select_for_update().get(pk=cash_register.pk)
        if movement:
            movement = CashMovement.objects.select_for_update().get(pk=movement.pk, cash_register=cash_register)
            # Relido DEPOIS do lock: cancelada enquanto a senha era digitada,
            # ela não pode voltar a valer por aprovação. Já aprovada é reenvio
            # da mesma autorização, e responde igual.
            if movement.status == "approved":
                return movement
            if movement.status != "pending":
                raise ValidationError("Esta movimentação foi cancelada e não pode mais ser autorizada.")
            # A senha do restaurante já é a autorização — dispensa a segregação operador≠aprovador.
            if not authorized_by_password and movement.operator_id == user.id and not _can_self_approve(user):
                raise ValidationError("O operador não pode aprovar a própria sangria.")
            movement.status = "approved"
            movement.authorized_by = user
            movement.approved_at = timezone.now()
            movement.metadata = {
                **movement.metadata,
                "manager_reason": reason,
                "authorized_by_cash_password": authorized_by_password,
            }
            movement.save()
            return movement
        if not authorized_by_password and cash_register.opened_by_id == user.id and not _can_self_approve(user):
            raise ValidationError("O operador não pode aprovar a própria divergência.")
        cash_register.approved_by = user
        cash_register.approved_at = timezone.now()
        cash_register.approval_reason = reason
        cash_register.status = (
            CashRegister.STATUS_OPEN
            if cash_register.pending_operation == "opening"
            else CashRegister.STATUS_CLOSED_DIFFERENCE
        )
        if cash_register.status == CashRegister.STATUS_CLOSED_DIFFERENCE:
            cash_register.closed_at = timezone.now()
            cash_register.closed_by = user
        cash_register.pending_operation = ""
        cash_register.save()
        return cash_register


@transaction.atomic
def transfer_cash_session(
    *,
    cash_register,
    manager,
    reason,
    new_operator=None,
    terminal=None,
    cash_password=None,
):
    """Passa a sessão para outro operador e/ou outra máquina, com autorização.

    É a saída prevista para o que a regra de dono torna impossível sozinho: o
    computador que abriu quebrou, o operador foi embora, o navegador perdeu os
    dados, o terminal foi reinstalado. Sem esta ação, a exclusividade viraria
    um caixa travado até alguém mexer no banco.

    A autorização segue o mesmo desenho do resto do caixa: senha de ações do
    restaurante OU um gerente autenticado — nunca só o pedido do operador que
    quer assumir. A justificativa é obrigatória e tudo vai para a auditoria.
    """
    authorized_by_password = False
    if cash_password:
        stored = cash_register.restaurant.cash_action_password
        if not stored or not check_password(cash_password, stored):
            raise ValidationError("Senha de ações do caixa inválida.")
        authorized_by_password = True
    else:
        _require_manager(manager)

    if not str(reason or "").strip():
        raise ValidationError("A justificativa da transferência é obrigatória.")

    with tenant_context(cash_register.account):
        cash_register = (
            CashRegister.objects.select_related("opened_by", "opened_terminal", "cash_station", "restaurant")
            .select_for_update(of=("self",))
            .get(pk=cash_register.pk)
        )
        if cash_register.is_finished:
            raise ValidationError("Esta sessão já foi finalizada; não há o que transferir.")

        new_operator = new_operator or cash_register.opened_by
        if new_operator.pk != cash_register.opened_by_id:
            if cash_register.cash_station_id and not cash_register.cash_station.operators.filter(
                pk=new_operator.pk
            ).exists():
                raise ValidationError("O novo operador não está vinculado a este caixa.")
            # O destino não pode estar com outro caixa aberto — senão a
            # transferência criaria a segunda sessão que tudo isso evita.
            conflicting = active_session_for_user(cash_register.restaurant, new_operator)
            if conflicting and conflicting.pk != cash_register.pk:
                raise CashSessionConflict(occupied_message(conflicting), session=conflicting)

        previous = {
            "operator": operator_label(cash_register.opened_by),
            "operator_id": str(cash_register.opened_by_id),
            "terminal": terminal_label_of(cash_register),
            "terminal_id": str(cash_register.opened_terminal_id) if cash_register.opened_terminal_id else None,
        }

        cash_register.opened_by = new_operator
        if terminal is not None:
            cash_register.opened_terminal = terminal
            cash_register.opened_terminal_label = terminal.label[:160]
            cash_register.device_identifier = terminal.installation_id[:255]
        cash_register.approval_reason = str(reason).strip()
        cash_register.approved_by = manager
        cash_register.approved_at = timezone.now()
        cash_register.updated_by = manager
        cash_register.save(
            update_fields=[
                "opened_by",
                "opened_terminal",
                "opened_terminal_label",
                "device_identifier",
                "approval_reason",
                "approved_by",
                "approved_at",
                "updated_by",
                "updated_at",
            ]
        )
        CashMovement.objects.create(
            account=cash_register.account,
            restaurant=cash_register.restaurant,
            branch=cash_register.branch,
            cash_register=cash_register,
            operator=new_operator,
            movement_type=CashMovement.TYPE_ADJUSTMENT,
            amount=Decimal("0.00"),
            reason=f"Transferência de sessão: {str(reason).strip()}",
            authorized_by=manager,
            approved_at=timezone.now(),
            metadata={
                "event": "cash_session_transferred",
                "previous_operator": previous["operator"],
                "previous_terminal": previous["terminal"],
                "new_operator": operator_label(new_operator),
                "new_terminal": cash_register.opened_terminal_label or terminal_label_of(cash_register),
                "authorized_by_cash_password": authorized_by_password,
            },
            created_by=manager,
            updated_by=manager,
        )
        record_audit(
            action=AuditLog.ACTION_UPDATED,
            instance=cash_register,
            actor=manager,
            reason=str(reason).strip(),
            metadata={
                "event": "cash_session_transferred",
                "previous_operator": previous["operator"],
                "previous_operator_id": previous["operator_id"],
                "previous_terminal": previous["terminal"],
                "previous_terminal_id": previous["terminal_id"],
                "new_operator": operator_label(new_operator),
                "new_operator_id": str(new_operator.pk),
                "new_terminal": cash_register.opened_terminal_label,
                "new_terminal_id": (
                    str(cash_register.opened_terminal_id) if cash_register.opened_terminal_id else None
                ),
                "authorized_by_cash_password": authorized_by_password,
            },
        )
        return cash_register


@transaction.atomic
def register_payment(
    *,
    order,
    user,
    payment_method_id,
    amount,
    idempotency_key=None,
    metadata=None,
    cash_register_id=None,
    terminal=None,
    installation_id="",
    payment_id=None,
    client_updated_at=None,
    sem_gaveta=False,
):
    # `sem_gaveta`: a venda foi cobrada FORA do StarChef (POS Controle). O
    # dinheiro não entrou em gaveta nenhuma daqui: nem caixa aberto, nem
    # exigência de caixa aberto.
    with tenant_context(order.account):
        # PostgreSQL rejeita FOR UPDATE quando o JOIN inclui o lado nullable.
        # O `of` mantém o eager loading, mas restringe o lock ao pedido.
        order = Order.objects.select_related("branch").select_for_update(of=("self",)).get(pk=order.pk)
        # O UUID do PDV é conferido DEPOIS da trava do pedido — dois envios
        # simultâneos do mesmo UUID se enfileiram aqui e o segundo encontra o
        # primeiro — e ANTES do "pedido já pago": o reenvio do recebimento que
        # quitou o pedido é o mesmo recebimento (`recebimento_por_uuid.py`).
        ja_existe, refazer = recebimento_por_uuid.conciliar(
            order, payment_id, payment_method_id=payment_method_id, amount=amount,
            metadata=metadata, client_updated_at=client_updated_at, user=user,
        )
        if ja_existe is not None and not refazer:
            return ja_existe
        if refazer:
            # A versão anterior foi desfeita (`cancel_payment`): o pedido
            # mudou de estado, e a nova é reaplicada na MESMA linha.
            order.refresh_from_db()
        # A chave antiga vem DEPOIS do UUID: conferida antes, ela devolvia o
        # recebimento sem olhar horário nem valor (o PDV manda as duas). Segue
        # valendo para o terminal que ainda não manda UUID.
        if idempotency_key and ja_existe is None:
            existing = Payment.objects.filter(idempotency_key=idempotency_key).first()
            if existing:
                recebimento_por_uuid.guardar_reenvio_pela_chave(
                    existing, payment_method_id, amount, metadata, user)
                return existing
        if order.status in {Order.STATUS_CANCELLED, Order.STATUS_REFUNDED}:
            raise ValidationError("Pedidos cancelados ou estornados não podem ser pagos.")
        if order.payment_status == Order.PAYMENT_PAID:
            # Com o pedido, o PDV abre a venda paga em vez de mostrar o erro.
            from apps.orders.conflitos import ConflitoComDestino, destino

            raise ConflitoComDestino("O pedido já foi pago.", code="pedido_ja_pago",
                                     **destino(order.pk))

        # `.get()` aqui transformava um id inválido — forma inativa, de outro
        # restaurante ou que nunca existiu — em `DoesNotExist` e 500. O id vem
        # do cliente (o PDV monta o recebimento com o cadastro que ele tem em
        # cache, que pode estar velho), então é erro de entrada: 400 com a
        # razão, para o operador escolher outra forma.
        try:
            payment_method = PaymentMethod.objects.filter(
                pk=payment_method_id,
                restaurant=order.restaurant,
                is_active=True,
            ).first()
        except (ValueError, ValidationError):
            payment_method = None
        if payment_method is None:
            raise ValidationError(
                "Forma de pagamento inválida, inativa ou de outro restaurante."
            )
        payment_metadata = dict(metadata or {})
        card_subtype = str(payment_metadata.get("card_subtype") or "").strip().lower()
        if payment_method.method_type == PaymentMethod.TYPE_CARD:
            if card_subtype not in {Payment.CARD_DEBIT, Payment.CARD_CREDIT}:
                raise ValidationError("Selecione débito ou crédito para pagamento com cartão.")
        else:
            # Clientes antigos podem mandar a chave vazia para todos os meios.
            # Para PIX/dinheiro/voucher ela nao pertence ao registro fiscal.
            card_subtype = ""
        if sem_gaveta:
            cash_register = None
        elif cash_register_id:
            cash_register = (
                CashRegister.objects.select_related("opened_by", "opened_terminal", "cash_station")
                .filter(
                    pk=cash_register_id,
                    restaurant=order.restaurant,
                    opened_by=user,
                    status=CashRegister.STATUS_OPEN,
                )
                .first()
            )
            if cash_register is None:
                raise ValidationError(
                    "A sessão de caixa usada neste pagamento não está mais aberta "
                    "para este operador. Revise a venda antes de sincronizar."
                )
            # O dinheiro entra na gaveta de UM terminal. Aceitar o recebimento
            # de outra máquina somaria ao saldo de uma sessão que não é dela.
            assert_session_owner(cash_register, user=user, terminal=terminal, installation_id=installation_id)
        else:
            cash_register = get_open_cash_register(order.restaurant, user=user)
        if order.restaurant.require_open_cash_register and not cash_register and not sem_gaveta:
            raise ValidationError("É necessário ter um caixa aberto para receber o pagamento.")

        # Valor do recebimento vindo do corpo: "vinte reais" estourava
        # `InvalidOperation` (500) antes de chegar na checagem abaixo.
        amount = parse_money(amount, field="amount")
        if amount <= 0:
            raise ValidationError("Informe um valor de pagamento maior que zero.")
        paid_before = order.payments.filter(status=Payment.STATUS_APPROVED).aggregate(value=Sum("amount"))[
            "value"
        ] or Decimal("0.00")
        remaining = order.total - paid_before
        # Qualquer forma de pagamento pode receber acima do restante e devolver
        # troco. A restricao a dinheiro parava o caixa em situacoes reais — a
        # maquininha cobrou um valor redondo, o cliente pediu parte em especie
        # de volta — e a unica saida era refazer a venda. O troco sai da
        # gaveta (retirada abaixo), e o restaurante pode limita-lo ao dinheiro.
        change_amount = max(amount - remaining, Decimal("0.00"))
        conferir_troco(restaurant=order.restaurant, payment_method=payment_method,
                       change_amount=change_amount, remaining=remaining)
        accepted_amount = amount - change_amount
        payment_metadata = {
            **payment_metadata,
            "received_amount": str(amount),
            "applied_amount": str(accepted_amount),
            "change_amount": str(change_amount),
        }
        if cash_register is not None:
            # So o dinheiro vira `CashMovement`; cartao, PIX e voucher nao
            # passam pela gaveta e ficavam sem vinculo com a sessao. O
            # relatorio de fechamento precisa de TODAS as formas (ver
            # `CashRegisterSerializer.sales`).
            payment_metadata["cash_register"] = str(cash_register.pk)

        recebimento_por_uuid.marcar_horario(payment_metadata, client_updated_at)
        campos = {
            "payment_method": payment_method,
            "card_subtype": card_subtype,
            "amount": accepted_amount,
            "change_amount": change_amount,
            "metadata": payment_metadata,
            "updated_by": user,
        }
        if ja_existe is not None:
            # Versão nova do MESMO recebimento: mesma linha, mesmo UUID, e a
            # chave de idempotência que ele já tinha.
            payment = ja_existe
            for campo, valor in campos.items():
                setattr(payment, campo, valor)
            payment.status = Payment.STATUS_APPROVED
            payment.save(update_fields=[*campos, "status", "updated_at"])
        else:
            try:
                with transaction.atomic():
                    payment = Payment.objects.create(
                        **({"id": payment_id} if payment_id else {}),
                        account=order.account,
                        restaurant=order.restaurant,
                        branch=order.branch,
                        order=order,
                        idempotency_key=idempotency_key,
                        created_by=user,
                        **campos,
                    )
            except IntegrityError:
                # O UUID chegou pela sincronização entre a conferência e a
                # inserção: o recebimento existe, e ele é a resposta.
                existente = recebimento_por_uuid.chegou_no_mesmo_instante(
                    order, payment_id, payment_method_id, amount, metadata, user)
                if existente is None:
                    raise
                return existente

        if cash_register and payment_method.method_type == PaymentMethod.TYPE_CASH:
            CashMovement.objects.create(
                account=order.account,
                restaurant=order.restaurant,
                branch=order.branch,
                cash_register=cash_register,
                payment=payment,
                operator=user,
                movement_type=CashMovement.TYPE_SALE,
                amount=accepted_amount,
                reason=f"Order {order.sequence} payment",
                created_by=user,
                updated_by=user,
            )
        elif cash_register and change_amount > 0:
            # Troco de uma forma que NAO alimenta a gaveta: o dinheiro sai dela
            # sem que nenhuma venda em especie tenha entrado. Sem registrar,
            # a conferencia do fechamento acusaria uma falta que ninguem
            # explicaria — o valor simplesmente teria evaporado do caixa.
            CashMovement.objects.create(
                account=order.account,
                restaurant=order.restaurant,
                branch=order.branch,
                cash_register=cash_register,
                payment=payment,
                operator=user,
                movement_type=CashMovement.TYPE_WITHDRAWAL,
                # NEGATIVO, como toda retirada aqui (ver `register_cash_movement`):
                # o saldo esperado e a soma direta dos movimentos aprovados.
                amount=-change_amount,
                reason=f"Troco do pedido {order.sequence} ({payment_method.name})",
                created_by=user,
                updated_by=user,
            )

        paid_total = paid_before + accepted_amount
        paid_in_full = paid_total >= order.total
        if paid_in_full:
            order.payment_status = Order.PAYMENT_PAID
            order.status = Order.STATUS_PAID
            order.closed_at = order.closed_at or timezone.now()
        else:
            # O PRIMEIRO recebimento é o que põe o pedido em pagamento: entrar
            # na tela de pagamento (`/checkout/`) não muda o estado.
            order.payment_status = Order.PAYMENT_PARTIAL
            order.status = Order.STATUS_AWAITING_PAYMENT

        order.updated_by = user
        order.save(update_fields=["payment_status", "status", "closed_at", "updated_by", "updated_at"])

        if paid_in_full:
            # AS ANOTAÇÕES SAEM DA COMANDA COMO VENDA — e isto tem de vir
            # ANTES de tentar liberar o cartão.
            #
            # Faltava aqui. Havia dois caminhos para um pedido virar pago e só
            # o outro (`orders.services`, fechamento com ajuste de taxa)
            # concluía as anotações; este, que é por onde o caixa passa de
            # verdade, não. O resultado: pago, e as anotações seguiam
            # `pending`. `free_command_if_empty` via pendência, recusava
            # liberar, e o cartão ficava ocupado com a conta do cliente que já
            # foi embora — pronta para ser cobrada de novo no próximo
            # pagamento.
            from apps.orders.command_billing import conclude_items_of_order

            conclude_items_of_order(order, billed=True)
            # O RESGATE DO CUPOM NASCE AQUI, pelo mesmo motivo do paragrafo
            # acima: sao DOIS caminhos para um pedido virar pago, e o resgate
            # estava so no outro (`orders.services`, no fechamento de um pedido
            # ja pago). Este e o caminho que o caixa percorre de verdade —
            # fecha a conta, depois cobra.
            #
            # O teste de carga mediu o tamanho do estrago: ZERO resgates
            # gravados para seis vendas pagas com o mesmo cupom de uso unico.
            # Sem resgate, `usos_do_cupom` responde zero para sempre, e
            # "compra unica por cliente", "usos por cliente" e "limite total"
            # nao valiam nada — o cupom era infinito.
            #
            # Ele pode RECUSAR (limite esgotado na janela entre fechar e pagar),
            # e recusa dentro desta transacao: o recebimento que esta sendo
            # gravado agora e desfeito junto, e nada de dinheiro se move.
            from apps.promotions.coupon_redemption import registrar_resgate

            registrar_resgate(order)
            if order.table_id:
                from apps.orders.services import free_table_if_empty

                free_table_if_empty(order.table)
            # Comanda: zera e libera para reuso (padrao self-service).
            from apps.orders.services import free_command_for_order

            free_command_for_order(order)
            # CONTA AGRUPADA: o destino nao tem comanda, entao a linha acima e
            # um no-op nele. Sem isto, os quatro cartoes da familia ficariam
            # ocupados para sempre — a venda paga e o salao travado. Roda DENTRO
            # desta transacao de proposito: liberar num segundo commit abriria a
            # janela "pago mas preso".
            if order.restaurant.stock_deduction_timing == "payment":
                from apps.stock.services import deduct_order_stock

                deduct_order_stock(order=order, user=user)

        record_audit(action=AuditLog.ACTION_PAYMENT, instance=payment, actor=user, metadata={"order": str(order.id)})
        if paid_in_full:
            # QUEM PEDIU IMPRIME. Um terminal identificado tem para onde
            # mandar o papel, e e ele quem decide a hora:
            #
            # * PDV desktop imprime nas impressoras locais dele, no gesto de
            #   "Concluir pedido" (`home_page.dart::_completePaidOrder`) —
            #   recibo e DANFE juntos, na master do terminal;
            # * a web imprime no proprio navegador (`showReceipt`), com o
            #   dialogo de impressao do sistema.
            #
            # Criar um PrintJob aqui mandaria o papel para a fila do agente
            # local — a impressora do caixa — para uma venda que talvez tenha
            # sido fechada por alguem na retaguarda, do outro lado da cidade.
            # Alem disso duplicava o cupom do desktop: o job automatico saia
            # no instante do ultimo pagamento (sempre ANTES do clique em
            # Concluir) e, quando o agente local ja o tivesse entregue, o
            # clique nao achava mais nada para reaproveitar
            # (`claim_pending_job`) e criava um cupom NOVO.
            #
            # Sem terminal identificado nao ha para onde devolver o documento
            # (integracao, cliente antigo): o comportamento automatico segue
            # valendo, senao a venda ficaria sem cupom nenhum.
            #
            # A nota sai nos dois casos; a SEFAZ nao fica presa ao clique.
            auto_print = terminal is None
            transaction.on_commit(
                lambda: order_fully_paid.send(sender=Order, order=order, user=user, auto_print=auto_print),
                robust=True,  # venda gravada nunca responde 500 (test_venda_paga_nunca_vira_500)
            )
        return payment


def cancel_cash_movements_of(payment, *, user):
    """Cancela os movimentos de caixa de um recebimento, UM A UM.

    Um a um, e não por `QuerySet.update()`, porque a atualização em massa não
    dispara `post_save` — e sem o signal a sincronização não registra evento
    nenhum (ver o docstring de `apps/synchronization/signals.py`). O
    cancelamento ficava só na loja, e a nuvem seguia somando uma venda que foi
    desfeita.

    O custo é irrisório: um recebimento tem no máximo dois movimentos (a venda
    em dinheiro e, quando há, a retirada do troco).
    """
    movimentos = list(payment.cash_movements.select_for_update().filter(status="approved"))
    for movimento in movimentos:
        movimento.status = "cancelled"
        movimento.updated_by = user
        movimento.save(update_fields=["status", "updated_by", "updated_at"])
    return movimentos


@transaction.atomic
def cancel_payment(*, payment, user):
    """Cancela um recebimento lançado no PDV e desfaz seus efeitos operacionais."""
    with tenant_context(payment.account):
        order = (
            Order.objects.select_related("restaurant", "table", "command")
            .select_for_update(of=("self",))
            .get(pk=payment.order_id)
        )
        if order.status in {Order.STATUS_CANCELLED, Order.STATUS_REFUNDED}:
            raise ValidationError("Este pedido já está cancelado ou estornado.")
        payment = (
            Payment.objects.select_for_update()
            .get(pk=payment.pk)
        )
        if payment.status != Payment.STATUS_APPROVED:
            raise ValidationError("Este pagamento já foi cancelado ou estornado.")
        was_paid = order.payment_status == Order.PAYMENT_PAID

        payment.status = Payment.STATUS_CANCELLED
        payment.updated_by = user
        payment.save(update_fields=["status", "updated_by", "updated_at"])
        cancel_cash_movements_of(payment, user=user)

        paid_total = order.payments.filter(status=Payment.STATUS_APPROVED).aggregate(value=Sum("amount"))[
            "value"
        ] or Decimal("0.00")
        # Sem nenhum recebimento o pedido volta a ABERTO — ninguém está pagando.
        # Desconto, taxa e CPF ficam: são as escolhas da próxima tentativa.
        order.payment_status = Order.PAYMENT_PARTIAL if paid_total > 0 else Order.PAYMENT_PENDING
        order.status = Order.STATUS_AWAITING_PAYMENT if paid_total > 0 else Order.STATUS_OPEN
        order.closed_at = None
        order.updated_by = user
        order.save(update_fields=["payment_status", "status", "closed_at", "updated_by", "updated_at"])

        if was_paid:
            from apps.orders.comanda_do_estorno import reabrir_anotacoes  # o cartão volta a estar em uso

            reabrir_anotacoes(order)
            if order.order_type == Order.TYPE_TABLE and order.table_id:
                # Apenas para reabrir registros legados; novas vendas de salão
                # são sempre comandas vinculadas a uma mesa.
                table = Table.objects.select_for_update().get(pk=order.table_id)
                table.status = Table.STATUS_OCCUPIED
                table.current_order_id = order.id
                table.save(update_fields=["status", "current_order_id", "updated_at"])
            if order.command_id:
                from apps.restaurants.models import Command

                command = Command.objects.select_for_update().get(pk=order.command_id)
                command.current_order_id = order.id
                command.customer_name = order.customer.name if order.customer_id else ""
                command.current_table = order.table
                command.save(
                    update_fields=[
                        "current_order_id",
                        "customer_name",
                        "current_table",
                        "updated_at",
                    ]
                )
                if order.table_id:
                    table = Table.objects.select_for_update().get(pk=order.table_id)
                    table.status = Table.STATUS_OCCUPIED
                    table.current_order_id = None
                    table.save(update_fields=["status", "current_order_id", "updated_at"])

            if order.restaurant.stock_deduction_timing == "payment":
                # `revert_order_stock` vive em `apps.stock.services` e é a
                # ÚNICA reversão: ela casa os movimentos por tipo (não por
                # texto do motivo), grava `reversal_of` e é idempotente por
                # construção. O estorno da conta agrupada usa a mesma.
                from apps.stock.services import revert_order_stock

                revert_order_stock(
                    order=order,
                    user=user,
                    reason=f"Cancelamento do recebimento do pedido {order.sequence}",
                )

        record_audit(
            action=AuditLog.ACTION_CANCELLED,
            instance=payment,
            actor=user,
            metadata={"order": str(order.id), "event": "payment_cancelled"},
        )
        return payment
