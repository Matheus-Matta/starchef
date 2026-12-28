from django.db import transaction
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.access import is_tenant_admin
from apps.core.viewsets import BaseTenantViewSet, ReadOnlyTenantViewSet
from apps.poscontrole.busca import buscar_vendas
from apps.poscontrole.catalogo import enviar_catalogo
from apps.poscontrole.cliente import Cliente, PosControleErro
from apps.poscontrole.models import Integracao, VendaRecebida, novo_token_do_webhook
from apps.poscontrole.serializers import IntegracaoSerializer, VendaRecebidaSerializer
from apps.poscontrole.smarttef_acoes import configurar_webhook, testar_smarttef
from apps.poscontrole.v3new import ler_amostras
from apps.poscontrole.venda_formato import VendaInvalida
from apps.poscontrole.venda_recebida import receber_corpo, reprocessar


def _falha_na_pos(falha):
    # 502: quem falhou foi a POS Controle, não o pedido de quem clicou.
    return Response({"detail": str(falha)}, status=status.HTTP_502_BAD_GATEWAY)


class IntegracaoViewSet(BaseTenantViewSet):
    """O cadastro da integração: credenciais, mapas e os botões de ação."""

    serializer_class = IntegracaoSerializer
    queryset = Integracao.objects.select_related("restaurant", "operador").all()
    filterset_fields = ["ativa"]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if not is_tenant_admin(request.user):
            raise PermissionDenied("Apenas administradores da conta configuram a POS Controle.")

    @action(detail=True, methods=["post"])
    def testar(self, request, pk=None):
        """Entra com as credenciais e traz as tabelas de códigos da loja."""
        try:
            return Response({"ok": True, "tabelas": Cliente(self.get_object()).tabelas()})
        except PosControleErro as falha:
            return _falha_na_pos(falha)

    @action(detail=True, methods=["post"], url_path="testar-v3new")
    def testar_v3new(self, request, pk=None):
        """Lê pedidos e impressão na V3New e guarda a resposta (`amostras_v3`).
        Falha de um endpoint fica no resumo dele, não derruba o outro."""
        return Response(ler_amostras(self.get_object()))

    @action(detail=True, methods=["post"], url_path="enviar-catalogo")
    def enviar_catalogo(self, request, pk=None):
        try:
            resumo = enviar_catalogo(self.get_object(), forcar=bool(request.data.get("forcar")))
        except PosControleErro as falha:
            return _falha_na_pos(falha)
        return Response(resumo)

    @action(detail=True, methods=["post"], url_path="sincronizar-produtos")
    def sincronizar_produtos(self, request, pk=None):
        """Cria na POS o que falta e atualiza o que já existe lá (casado pelo código)."""
        integracao = self.get_object()
        if not (integracao.usuario and integracao.senha and integracao.chave_da_assinatura):
            return Response({"detail": "Preencha usuário, senha e chave da assinatura antes de sincronizar."},
                            status=status.HTTP_400_BAD_REQUEST)
        try:
            return Response(enviar_catalogo(integracao, sincronizar=True))
        except PosControleErro as falha:
            return _falha_na_pos(falha)

    @action(detail=True, methods=["post"], url_path="buscar-vendas")
    def buscar_vendas(self, request, pk=None):
        try:
            return Response(buscar_vendas(self.get_object()))
        except PosControleErro as falha:
            return _falha_na_pos(falha)

    @action(detail=True, methods=["post"], url_path="novo-token")
    def novo_token(self, request, pk=None):
        """O endereço do webhook vazou: o antigo para de valer na hora."""
        integracao = self.get_object()
        integracao.token_do_webhook = novo_token_do_webhook()
        integracao.save(update_fields=["token_do_webhook", "updated_at"])
        return Response(self.get_serializer(integracao).data)


    @action(detail=True, methods=["post"], url_path="configurar-smarttef")
    def configurar_smarttef(self, request, pk=None):
        """Diz ao Smart TEF para onde mandar os avisos da maquininha."""
        return configurar_webhook(self.get_object(), request, novo_segredo=bool(request.data.get("novo_segredo")))

    @action(detail=True, methods=["post"], url_path="testar-smarttef")
    def testar_smarttef(self, request, pk=None):
        return testar_smarttef(self.get_object())


class VendaRecebidaViewSet(ReadOnlyTenantViewSet):
    serializer_class = VendaRecebidaSerializer
    queryset = VendaRecebida.objects.select_related("pedido").all()
    filterset_fields = ["situacao", "origem"]
    search_fields = ["venda_id", "erro"]

    @action(detail=True, methods=["post"])
    def reprocessar(self, request, pk=None):
        registro = reprocessar(self.get_object())
        return Response(self.get_serializer(registro).data)


class WebhookView(APIView):
    """Onde a POS Controle entrega as vendas: `POST .../webhook/<token>/`.

    O token no endereço é a credencial (64 caracteres aleatórios, um por
    restaurante). Responde 200 com o resultado de cada venda: a venda com
    erro de cadastro fica registrada aqui e não adianta a POS reenviar.
    """

    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request, token):
        integracao = (Integracao.all_objects.select_related("restaurant", "operador")
                      .filter(token_do_webhook=token, deleted_at__isnull=True).first())
        if integracao is None or not integracao.ativa:
            return Response({"detail": "Webhook POS Controle não encontrado."}, status=status.HTTP_404_NOT_FOUND)
        try:
            with transaction.atomic():
                registros = receber_corpo(integracao, request.data, VendaRecebida.ORIGEM_WEBHOOK)
        except VendaInvalida as falha:
            return Response({"detail": " ".join(falha.messages)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"vendas": [
            {"SaleID": r.venda_id, "situacao": r.situacao, "erro": r.erro,
             "pedido": str(r.pedido_id) if r.pedido_id else None} for r in registros]})
