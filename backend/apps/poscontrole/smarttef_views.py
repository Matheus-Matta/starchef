"""A API do Smart TEF: os botões do pedido (cobrar, imprimir) e o webhook."""
import hmac
import uuid

from django.db.models import Q
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.access import has_role_at_least, is_tenant_admin
from apps.core.viewsets import ReadOnlyTenantViewSet
from apps.orders.models import Order
from apps.poscontrole import smarttef_cobranca as cobranca
from apps.poscontrole.models import CardSmartTef, Integracao
from apps.poscontrole.smarttef_cliente import SmartTefErro
from apps.poscontrole.smarttef_serializers import CardSmartTefSerializer
from apps.poscontrole.smarttef_status import aplicar

ERROS = {cobranca.CobrancaInvalida: status.HTTP_400_BAD_REQUEST,
         cobranca.SmartTefConflito: status.HTTP_409_CONFLICT,
         # 502: quem recusou foi o Smart TEF, não o pedido de quem clicou.
         cobranca.SmartTefRecusou: status.HTTP_502_BAD_GATEWAY, SmartTefErro: status.HTTP_502_BAD_GATEWAY}


def integracao_do_restaurante(request, restaurante_id):
    """A integração do restaurante, se ele está no alcance de quem pede: o
    administrador, na própria conta; os outros, só no próprio restaurante."""
    if not restaurante_id:
        return None
    perfil = getattr(request.user, "profile", None)
    if not is_tenant_admin(request.user) and str(getattr(perfil, "restaurant_id", "")) != str(restaurante_id):
        return None
    return Integracao.all_objects.filter(account=getattr(request, "account", None), restaurant_id=restaurante_id,
                                         deleted_at__isnull=True).first()


class CardSmartTefViewSet(ReadOnlyTenantViewSet):
    serializer_class = CardSmartTefSerializer
    queryset = CardSmartTef.objects.select_related("pedido", "pagamento").all()
    filterset_fields = ["tipo", "status", "pedido"]
    search_fields = ["identificador", "motivo", "serial_pos"]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        # Cobrar é coisa do caixa; o garçom chama o caixa.
        if not has_role_at_least(request.user, "cashier"):
            raise PermissionDenied("Só caixa, gerente ou administrador usam a maquininha pelo StarChef.")

    def handle_exception(self, exc):
        for tipo, codigo in ERROS.items():
            if isinstance(exc, tipo):
                return Response({"detail": str(exc)}, status=codigo)
        return super().handle_exception(exc)

    def _pedido_e_integracao(self, request):
        try:
            pedido_id = uuid.UUID(str(request.data.get("pedido")))
        except ValueError:
            raise NotFound("Pedido não encontrado.") from None
        pedido = Order.all_objects.filter(pk=pedido_id, account=getattr(request, "account", None)).first()
        perfil = getattr(request.user, "profile", None)
        if pedido is None or not (is_tenant_admin(request.user)
                                  or getattr(perfil, "restaurant_id", None) == pedido.restaurant_id):
            raise NotFound("Pedido não encontrado.")
        integracao = integracao_do_restaurante(request, pedido.restaurant_id)
        if integracao is None or not integracao.smarttef_token:
            raise cobranca.CobrancaInvalida("O Smart TEF não está configurado neste restaurante.")
        return pedido, integracao

    @action(detail=False, methods=["get"])
    def disponivel(self, request):
        """A tela do pedido pergunta antes de mostrar os botões da maquininha."""
        integracao = integracao_do_restaurante(request, request.query_params.get("restaurant"))
        pronto = bool(integracao and integracao.smarttef_token and integracao.smarttef_chave)
        return Response({"disponivel": pronto, "serial_pos": integracao.smarttef_serial_pos if pronto else ""})

    @action(detail=False, methods=["post"])
    def cobrar(self, request):
        pedido, integracao = self._pedido_e_integracao(request)
        dados = request.data
        card = cobranca.cobrar(integracao=integracao, pedido=pedido, usuario=request.user, valor=dados.get("valor"),
                               forma=dados.get("forma"), parcelas=dados.get("parcelas") or 1,
                               serial_pos=dados.get("serial_pos") or None)
        return Response(self.get_serializer(card).data, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=["post"])
    def imprimir(self, request):
        pedido, integracao = self._pedido_e_integracao(request)
        cards = cobranca.imprimir(integracao=integracao, pedido=pedido, usuario=request.user,
                                  serial_pos=request.data.get("serial_pos") or None)
        return Response(self.get_serializer(cards, many=True).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"])
    def consultar(self, request, pk=None):
        return Response(self.get_serializer(aplicar(self.get_object())).data)

    @action(detail=True, methods=["post"])
    def cancelar(self, request, pk=None):
        return Response(self.get_serializer(cobranca.cancelar(self.get_object())).data)

    @action(detail=True, methods=["post"])
    def estornar(self, request, pk=None):
        if not has_role_at_least(request.user, "manager"):
            raise PermissionDenied("Estorno pede gerente ou administrador.")
        return Response(self.get_serializer(cobranca.estornar(self.get_object())).data)


class SmartTefWebhookView(APIView):
    """`POST .../smarttef/webhook/<segredo>/`: o Smart TEF avisa que a maquininha
    mexeu num card. O segredo vem no endereço E no `Authorization` (é o
    `authorization_token` configurado). Mesmo assim o corpo não é confiado:
    `aplicar` consulta o card no Smart TEF antes de lançar dinheiro."""

    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request, segredo):
        integracao = Integracao.all_objects.filter(smarttef_segredo=segredo, deleted_at__isnull=True).first()
        # Em bytes: `compare_digest` levanta TypeError com texto acentuado, e o aviso daria 500.
        if integracao is None or not hmac.compare_digest(
                request.headers.get("Authorization", "").encode(), f"Bearer {segredo}".encode()):
            return Response({"detail": "Webhook Smart TEF não encontrado."}, status=status.HTTP_404_NOT_FOUND)
        corpo = request.data if isinstance(request.data, dict) else {}
        identificador = corpo.get("payment_identifier") or corpo.get("print_identifier") or corpo.get("identifier")
        card = CardSmartTef.all_objects.filter(
            Q(identificador=identificador), integracao=integracao).first() if identificador else None
        if card is None:
            # Card criado por outro sistema na mesma loja: não é nosso. 200 para
            # o Smart TEF não insistir.
            return Response({"ignorado": True})
        try:
            card = aplicar(card, corpo)
        except SmartTefErro as falha:
            # Sem conseguir confirmar, não lança nada; 503 faz o Smart TEF
            # tentar de novo, e a consulta a cada 2 minutos cobre o resto.
            return Response({"detail": str(falha)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        return Response({"status": card.status, "pagamento": str(card.pagamento_id or "") or None})
