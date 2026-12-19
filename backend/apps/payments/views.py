from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.db.models import Prefetch
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle

from apps.core.requests import required_field
from apps.core.access import is_tenant_admin
from apps.core.modules import MODULE_FINANCEIRO
from apps.core.viewsets import BaseTenantViewSet, ReadOnlyTenantViewSet
from apps.payments.cash_session_admin import force_release_cash_session
from apps.payments.cash_session_statement import cash_session_statement
from apps.payments.models import CashMovement, CashRegister, CashStation, PdvTerminal, Payment, PaymentMethod
from apps.payments.serializers import (
    CashMovementSerializer,
    CashRegisterSerializer,
    CashStationSerializer,
    PaymentMethodSerializer,
    PaymentSerializer,
    PdvTerminalSerializer,
)
from apps.payments.services import (
    approve_cash_operation,
    close_cash_register,
    create_cash_movement,
    open_cash_register,
    transfer_cash_session,
)
from apps.payments.terminals import (
    CashSessionConflict,
    CashSessionForbidden,
    active_session_for_station,
    installation_id_from_request,
    occupied_message,
    other_terminal_message,
    session_belongs_to,
    session_conflict_payload,
    terminal_from_request,
)

User = get_user_model()


def _texto(valor):
    """Campo de texto do corpo: qualquer coisa que não seja string vira vazio."""
    return valor if isinstance(valor, str) else ""


def cash_session_error_response(exc):
    """Converte os erros de posse/conflito no envelope que a tela consome.

    A mensagem é sempre a da exceção — ela sabe se o caso é "este caixa está
    com outra pessoa" ou "você já está em outro caixa". O bloco `session` vai
    junto para a tela conseguir montar o aviso (e o botão de transferência)
    sem reinterpretar texto.
    """
    session = getattr(exc, "session", None)
    payload = session_conflict_payload(session) if session is not None else {"session": None}
    payload["code"] = getattr(exc, "error_code", "invalid")
    payload["message"] = " ".join(exc.messages)
    payload["detail"] = payload["message"]
    http_status = (
        status.HTTP_409_CONFLICT if isinstance(exc, CashSessionConflict) else status.HTTP_403_FORBIDDEN
    )
    return Response(payload, status=http_status)


class CashApprovalRateThrottle(UserRateThrottle):
    """Limita tentativas de senha sem reduzir o tráfego normal do PDV."""

    scope = "cash_approval"


class PaymentMethodViewSet(BaseTenantViewSet):
    serializer_class = PaymentMethodSerializer
    queryset = PaymentMethod.objects.select_related("restaurant", "branch").all()
    filterset_fields = ["method_type", "is_active"]
    search_fields = ["name"]
    # `uso` = recebimentos aprovados dos últimos 90 dias (`formas_por_uso`):
    # o PDV pede `-uso,name` para abrir na forma do dia a dia.
    ordering_fields = ["name", "uso", "created_at"]

    def get_queryset(self):
        # Depois do mixin de tenant: ele remonta o queryset a partir do model
        # e descartaria uma anotação feita antes.
        from apps.payments.formas_por_uso import anotar_uso

        return anotar_uso(super().get_queryset())


class PaymentViewSet(ReadOnlyTenantViewSet):
    required_module = MODULE_FINANCEIRO  # historico analitico de pagamentos (o recebimento em si e do PDV/base)
    serializer_class = PaymentSerializer
    queryset = Payment.objects.select_related("restaurant", "branch", "order", "payment_method").all()
    filterset_fields = ["order", "payment_method", "status"]
    ordering_fields = ["paid_at", "amount"]


class CashStationViewSet(BaseTenantViewSet):
    serializer_class = CashStationSerializer
    queryset = CashStation.objects.select_related("restaurant").prefetch_related(
        "operators",
        Prefetch(
            "sessions",
            # `all_objects`: este queryset é montado no import, sem conta
            # corrente, e o TenantManager devolveria `none()` para sempre. O
            # escopo já vem do caixa, que o mixin filtrou pela conta.
            queryset=CashRegister.all_objects.filter(deleted_at__isnull=True)
            .select_related("opened_by").order_by("-opened_at"),
            to_attr="prefetched_sessions",
        ),
    ).all()
    filterset_fields = ["is_active"]
    search_fields = ["name", "code"]
    ordering_fields = ["name", "code", "created_at"]

    def destroy(self, request, *args, **kwargs):
        station = self.get_object()
        if station.sessions.exclude(status__in=[
            CashRegister.STATUS_CLOSED,
            CashRegister.STATUS_CLOSED_DIFFERENCE,
            CashRegister.STATUS_CANCELLED,
        ]).exists():
            return Response(
                {"detail": "Feche o caixa antes de excluí-lo."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return super().destroy(request, *args, **kwargs)


class CashRegisterViewSet(BaseTenantViewSet):
    serializer_class = CashRegisterSerializer
    queryset = CashRegister.objects.select_related("restaurant", "branch", "opened_by", "closed_by").prefetch_related("movements").all()
    # `cash_station`: o PDV reimprime a última abertura/fechamento DESTA estação.
    filterset_fields = ["status", "opened_by", "station", "cash_station"]
    ordering_fields = ["opened_at", "closed_at"]

    @action(detail=True, methods=["get"], url_path="statement")
    def statement(self, request, pk=None):
        """Complete session statement for the web detail/print view."""
        return Response(
            cash_session_statement(
                self.get_object(),
                context={"request": request},
            )
        )

    @action(detail=False, methods=["post"], url_path="open")
    def open(self, request):
        station = CashStation.objects.filter(
            pk=request.data.get("cash_station"),
            account=getattr(request, "account", None),
        ).select_related("restaurant").first()
        if station is None:
            return Response({"detail": "Selecione um caixa cadastrado no restaurante."}, status=status.HTTP_400_BAD_REQUEST)
        profile = getattr(request.user, "profile", None)
        if not is_tenant_admin(request.user) and getattr(profile, "restaurant_id", None) != station.restaurant_id:
            return Response({"detail": "O caixa selecionado não pertence ao seu restaurante."}, status=status.HTTP_403_FORBIDDEN)
        terminal = terminal_from_request(request, restaurant=station.restaurant)
        try:
            cash_register = open_cash_register(
                restaurant=station.restaurant,
                cash_station=station,
                user=request.user,
                opening_amount=request.data.get("opening_amount", 0),
                notes=request.data.get("notes", ""),
                station=request.data.get("station", "PDV principal"),
                device_identifier=installation_id_from_request(request),
                terminal=terminal,
            )
        except (CashSessionConflict, CashSessionForbidden) as exc:
            return cash_session_error_response(exc)
        except IntegrityError:
            # A `UniqueConstraint` parcial pegou uma corrida que escapou da
            # trava (outro processo, replay da fila). O caixa está ocupado —
            # nunca um 500.
            occupied = active_session_for_station(station)
            if occupied is not None:
                return cash_session_error_response(
                    CashSessionConflict(occupied_message(occupied), session=occupied)
                )
            return Response(
                {"detail": "Não foi possível abrir o caixa agora. Tente novamente."},
                status=status.HTTP_409_CONFLICT,
            )
        except ValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        return Response(self.get_serializer(cash_register).data, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=["get"], url_path="current")
    def current(self, request):
        """A sessão DESTE operador NESTE terminal — e nada além disso.

        Antes, qualquer operador vinculado ao caixa retomava a sessão que outra
        pessoa tinha aberto: logout não fecha o caixa, mas isso não faz da
        sessão um bem coletivo. Agora a retomada exige o mesmo dono (regra 4:
        reiniciar o terminal ou logar de novo continua funcionando), e uma
        sessão de terceiro vira um 409 explicando quem está com o caixa.
        """
        queryset = self.get_queryset()
        restaurant_id = request.query_params.get("restaurant")
        if restaurant_id:
            queryset = queryset.filter(restaurant_id=restaurant_id)
        installation_id = installation_id_from_request(request)

        active = CashRegister.active_sessions(queryset).select_related(
            "opened_by", "opened_terminal", "cash_station"
        )
        register = active.filter(opened_by=request.user).order_by("-opened_at").first()
        if register is not None:
            if session_belongs_to(register, user=request.user, installation_id=installation_id):
                return Response(self.get_serializer(register).data)
            # Mesma pessoa, outra máquina: bloqueia e explica (regra 5).
            return cash_session_error_response(
                CashSessionForbidden(
                    other_terminal_message(register),
                    session=register,
                    code="cash_session_other_terminal",
                )
            )

        occupied = (
            active.filter(cash_station__operators=request.user, cash_station__is_active=True)
            .order_by("-opened_at")
            .first()
        )
        if occupied is not None:
            return cash_session_error_response(
                CashSessionConflict(occupied_message(occupied), session=occupied)
            )
        # Sem filtro por restaurante, o caixa aberto em outra unidade aparecia
        # como "aberto" ao trocar de restaurante no PDV — o caixa é físico e
        # pertence a uma única unidade.
        return Response(
            {"detail": "O operador não possui uma sessão de caixa em andamento."},
            status=status.HTTP_404_NOT_FOUND,
        )

    @action(detail=True, methods=["post"], url_path="close")
    def close(self, request, pk=None):
        cash_register = self.get_object()
        try:
            cash_register = close_cash_register(
                cash_register=cash_register,
                user=request.user,
                actual_amount=required_field(
                    request,
                    "actual_amount",
                    "Informe o valor conferido na gaveta para fechar o caixa.",
                ),
                notes=request.data.get("notes", ""),
                terminal=terminal_from_request(request, restaurant=cash_register.restaurant),
                installation_id=installation_id_from_request(request),
            )
        except (CashSessionConflict, CashSessionForbidden) as exc:
            return cash_session_error_response(exc)
        except ValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        return Response(self.get_serializer(cash_register).data)

    def _movement(self, request, movement_type, destination_field):
        cash_register = self.get_object()
        try:
            movement = create_cash_movement(
                cash_register=cash_register,
                user=request.user,
                movement_type=movement_type,
                amount=request.data.get("amount", 0),
                reason=request.data.get("reason", ""),
                destination=request.data.get(destination_field, ""),
                terminal=terminal_from_request(request, restaurant=cash_register.restaurant),
                installation_id=installation_id_from_request(request),
            )
        except (CashSessionConflict, CashSessionForbidden) as exc:
            return cash_session_error_response(exc)
        except ValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        return Response(CashMovementSerializer(movement).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"], url_path="withdrawal")
    def withdrawal(self, request, pk=None):
        return self._movement(request, CashMovement.TYPE_WITHDRAWAL, "destination")

    @action(detail=True, methods=["post"], url_path="supply")
    def supply(self, request, pk=None):
        return self._movement(request, CashMovement.TYPE_SUPPLY, "source")

    @action(detail=True, methods=["post"], url_path="cancel-pending")
    def cancel_pending(self, request, pk=None):
        """Desiste do fechamento divergente ou da movimentação pendente."""
        from apps.payments.cash_pending_cancel import NadaPendente, cancel_pending_cash_operation

        cash_register = self.get_object()
        try:
            result = cancel_pending_cash_operation(
                cash_register=cash_register,
                user=request.user,
                movement_id=request.data.get("movement") or None,
                terminal=terminal_from_request(request, restaurant=cash_register.restaurant),
                installation_id=installation_id_from_request(request),
            )
        except (CashSessionConflict, CashSessionForbidden) as exc:
            return cash_session_error_response(exc)
        except NadaPendente as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_409_CONFLICT)
        if isinstance(result, CashMovement):
            return Response(CashMovementSerializer(result).data)
        return Response(self.get_serializer(result).data)

    @action(detail=True, methods=["get"], url_path="print-document")
    def print_document(self, request, pk=None):
        """Comprovante do caixa em texto, pronto para a impressora do terminal.

        O PDV nao monta mais esse papel: ele e o dono da impressora, nao do
        conteudo. Duas implementacoes do mesmo relatorio divergiriam no
        primeiro ajuste de regra, e a divergencia apareceria justamente no
        documento que o operador assina.

        `document` diz qual comprovante deve ser montado. Sangria e suprimento
        precisam de `movement`, o identificador do lancamento registrado.
        """
        from apps.printers import cash_documents

        cash_register = self.get_object()
        document = (request.query_params.get("document") or "closing").strip()
        operator_name = (request.query_params.get("operator_name") or "").strip()

        if document == "opening":
            content = cash_documents.opening_text(cash_register, operator_name=operator_name)
        elif document == "opening_divergence":
            if (
                cash_register.status != CashRegister.STATUS_OPEN
                or cash_register.opening_is_initial
                or not cash_register.difference_amount
                or not cash_register.approved_at
                or not cash_register.approval_reason
            ):
                return Response(
                    {"detail": "A divergência de abertura ainda não foi autorizada."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            content = cash_documents.opening_divergence_text(cash_register, operator_name=operator_name)
        elif document == "closing":
            content = cash_documents.closing_text(cash_register, operator_name=operator_name)
        elif document in {"withdrawal", "supply"}:
            movement = cash_register.movements.filter(pk=request.query_params.get("movement")).first()
            if movement is None:
                return Response(
                    {"detail": "Informe o lançamento ('movement') desta sessão de caixa."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            content = cash_documents.movement_text(
                movement,
                operator_name=operator_name,
                authorized_by=(request.query_params.get("authorized_by") or "").strip(),
                manager_reason=(request.query_params.get("manager_reason") or "").strip(),
            )
        else:
            return Response(
                {"detail": "Documento inválido. Use opening, opening_divergence, withdrawal, supply ou closing."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response({"document": document, "text_content": content})

    @action(
        detail=True,
        methods=["post"],
        url_path="transfer",
        throttle_classes=[CashApprovalRateThrottle],
    )
    def transfer(self, request, pk=None):
        """Transferência gerencial da sessão para outro operador/terminal.

        É a válvula de escape da regra de dono: computador quebrado, operador
        ausente, navegador sem os dados, terminal reinstalado. Exige gerente
        (ou a senha de ações do caixa) e justificativa, e fica na auditoria.
        """
        cash_register = self.get_object()
        new_operator = None
        if request.data.get("new_operator"):
            new_operator = User.objects.filter(
                pk=request.data["new_operator"],
                profile__account=getattr(request, "account", None),
            ).first()
            if new_operator is None:
                return Response(
                    {"detail": "Selecione um operador desta conta para receber a sessão."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        try:
            transferred = transfer_cash_session(
                cash_register=cash_register,
                manager=request.user,
                reason=request.data.get("reason", ""),
                new_operator=new_operator,
                terminal=terminal_from_request(request, restaurant=cash_register.restaurant),
                cash_password=request.data.get("cash_password") or None,
            )
        except (CashSessionConflict, CashSessionForbidden) as exc:
            return cash_session_error_response(exc)
        except ValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        return Response(self.get_serializer(transferred).data)

    @action(detail=True, methods=["post"], url_path="force-release")
    def force_release(self, request, pk=None):
        """Release an orphaned cash session without impersonating its terminal."""
        if not is_tenant_admin(request.user):
            return Response(
                {"detail": "Somente um administrador da conta pode forçar a liberação do caixa."},
                status=status.HTTP_403_FORBIDDEN,
            )
        try:
            released = force_release_cash_session(
                cash_register=self.get_object(),
                administrator=request.user,
                reason=request.data.get("reason", ""),
            )
        except ValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        return Response(self.get_serializer(released).data)

    @action(
        detail=True,
        methods=["post"],
        url_path="approve",
        throttle_classes=[CashApprovalRateThrottle],
    )
    def approve(self, request, pk=None):
        movement = None
        if request.data.get("movement"):
            movement = CashMovement.objects.filter(pk=request.data["movement"], cash_register=self.get_object()).first()
        try:
            result = approve_cash_operation(
                cash_register=self.get_object(), user=request.user,
                reason=_texto(request.data.get("reason")), movement=movement,
                cash_password_proof=_texto(request.data.get("cash_password_proof")) or None,
                proof_nonce=_texto(request.data.get("proof_nonce")),
                cash_password=_texto(request.data.get("cash_password")) or None,
            )
        except ValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        serializer = CashMovementSerializer(result) if movement else self.get_serializer(result)
        return Response(serializer.data)


class PdvTerminalViewSet(BaseTenantViewSet):
    """Terminais (instalações) que já operaram nesta conta.

    Serve para dar nome ao que hoje é só um UUID ("Balcão 01") e para revogar
    uma instalação que não deve mais abrir caixa. O cadastro em si nasce
    sozinho na primeira operação do terminal — pedir cadastro prévio deixaria
    um caixa novo sem conseguir abrir no primeiro dia.
    """

    serializer_class = PdvTerminalSerializer
    queryset = PdvTerminal.objects.select_related("restaurant").all()
    filterset_fields = ["is_active", "device_type", "role"]
    search_fields = ["name", "installation_id"]
    ordering_fields = ["name", "last_seen_at", "created_at"]
    ordering = ["name"]

    @action(detail=False, methods=["post"], url_path="report")
    def report(self, request):
        """O terminal (X-Terminal-Id) conta o que está valendo nele: versões, regras aplicadas e chave da rede local."""
        from apps.core.audit import record_audit
        from apps.core.models import AuditLog
        from apps.payments.relatorio_do_terminal import registrar
        from apps.payments.terminals import terminal_from_request

        # A loja do terminal: a que o caixa diz estar operando, se o usuário tem acesso a ela (o administrador escolhe a
        # loja no caixa); senão, a do perfil de quem está logado.
        from apps.restaurants.models import Restaurant

        perfil = getattr(request.user, "profile", None)
        loja = getattr(perfil, "restaurant", None)
        pedida = request.data.get("restaurant") if isinstance(request.data, dict) else None
        if pedida:
            try:
                escolhida = Restaurant.objects.filter(pk=pedida, account=getattr(request, "account", None)).first()
            except (ValueError, ValidationError):
                escolhida = None  # não é um id de loja: fica a do perfil
            if escolhida is not None and (is_tenant_admin(request.user) or getattr(perfil, "restaurant_id", None) == escolhida.pk):
                loja = escolhida
        terminal = terminal_from_request(request, restaurant=loja)
        if terminal is None:
            return Response({"detail": "Sem a identificacao do terminal (X-Terminal-Id)."}, status=status.HTTP_400_BAD_REQUEST)
        if not terminal.is_active or terminal.revoked_at is not None:
            return Response({"detail": "Este terminal foi revogado no StarChef."}, status=status.HTTP_403_FORBIDDEN)
        from apps.core.access import has_role_at_least

        trocada, recusada = registrar(terminal, request.data,
                                      pode_trocar_chave=is_tenant_admin(request.user) or has_role_at_least(request.user, "manager"))
        if trocada:
            # Uma instalação que troca a chave da rede (reinstalada, cofre perdido) fica registrada.
            record_audit(action=AuditLog.ACTION_UPDATED, instance=terminal, actor=request.user, request=request,
                         reason="Chave da rede local do terminal trocada",
                         metadata={"event": "terminal_lan_key_changed", "anterior": trocada[:12]})
        corpo = {"terminal": str(terminal.pk), "reported_at": terminal.reported_at}
        if recusada:
            corpo["lan_key"] = "precisa_gerente"  # o desktop mostra: um gerente entra neste caixa para trocar a chave da rede
        return Response(corpo)
