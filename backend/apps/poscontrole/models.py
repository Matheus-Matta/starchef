"""A integração com a POS Controle, por restaurante.

Cada loja do cliente na POS Controle tem o próprio login: é ele que diz de
qual loja são os produtos enviados e as vendas lidas. Por isso a integração é
um registro por RESTAURANTE, não por conta. Ver `docs/INTEGRACAO_POSCONTROLE.md`.
"""
import secrets

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.core.models import TenantModel, TimeStampedModel

# V2New: a versão mais nova de produtos e vendas (mesmo contrato da V2 em todos
# os endpoints que a integração usa, conferido endpoint a endpoint). A V3New
# NÃO os tem: ela traz pedidos, cardápio e impressão, no mesmo host
# (`Cliente(..., versao="v3New")`).
URL_PADRAO = "https://api.poscontrole.com.br/v2New"


def novo_token_do_webhook():
    return secrets.token_urlsafe(32)


class Integracao(TenantModel):
    url_base = models.URLField(default=URL_PADRAO)
    usuario = models.CharField(max_length=120, blank=True)
    senha = models.CharField(max_length=255, blank=True)
    chave_da_assinatura = models.CharField(
        max_length=255, blank=True, help_text="Ocp-Apim-Subscription-Key, do portal de API da POS Controle.")
    ativa = models.BooleanField(default=False)
    # Quem aparece como autor dos pedidos importados. Venda sem autor não
    # existe no StarChef (auditoria, relatório por operador).
    operador = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    token_do_webhook = models.CharField(max_length=64, unique=True, default=novo_token_do_webhook)
    buscar_vendas = models.BooleanField(
        default=True, help_text="Consulta /sales de tempos em tempos, além do webhook.")
    vendas_buscadas_ate = models.DateTimeField(null=True, blank=True)
    enviar_para_cozinha = models.BooleanField(default=True)
    # Os códigos das tabelas da POS Controle (/statustypes, /producttypes,
    # /unittypes, /paymenttypes) não são publicados: variam por cliente e o
    # botão "Testar conexão" mostra os de cada um.
    status_ativo = models.CharField(max_length=20, default="1")
    status_inativo = models.CharField(max_length=20, default="2")
    tipo_de_produto = models.CharField(max_length=20, default="1")
    unidades = models.JSONField(
        default=dict, blank=True, help_text='Unidade do StarChef -> UnitTypeID. Ex.: {"UN": "1", "KG": "2"}.')
    formas_de_pagamento = models.JSONField(
        default=dict, blank=True,
        help_text='PaymentTypeID -> forma do StarChef. Ex.: {"1": {"forma": "<id>", "cartao": "credit"}}.')
    ultimo_envio_em = models.DateTimeField(null=True, blank=True)
    ultimo_erro = models.TextField(blank=True)
    # O que a V3New respondeu no "Testar V3New", por endpoint. A documentação
    # dela não traz o formato dos pedidos: é por aqui que ele é visto numa
    # loja real antes de alguém escrever o `/pedidos/newPrint` (`v3new.py`).
    amostras_v3 = models.JSONField(default=dict, blank=True)
    # Smart TEF (`docs/INTEGRACAO_POSCONTROLE.md` §6): cobrar e imprimir na
    # maquininha. Outra API (api.smarttef.mobi), com credenciais próprias da loja.
    smarttef_url = models.URLField(default="https://api.smarttef.mobi")
    smarttef_token = models.TextField(blank=True, help_text="Token da loja (Bearer) no Smart TEF.")
    smarttef_chave = models.CharField(max_length=255, blank=True, help_text="Gateway Token (ocp-apim-subscription-key).")
    # Vai no endereço do webhook E no `authorization_token` que o Smart TEF
    # devolve no cabeçalho: um endereço vazado em log, sozinho, não basta.
    smarttef_segredo = models.CharField(max_length=64, unique=True, default=novo_token_do_webhook)
    smarttef_serial_pos = models.CharField(
        max_length=40, blank=True, help_text="Terminal padrão das cobranças e impressões (serial do POS).")
    smarttef_formas = models.JSONField(
        default=dict, blank=True, help_text='payment_type -> forma do StarChef. Ex.: {"CREDIT": "Cartao de credito"}.')

    class Meta:
        verbose_name = "integração POS Controle"
        verbose_name_plural = "integrações POS Controle"
        constraints = [
            # Dois logins para a mesma loja importariam cada venda duas vezes.
            models.UniqueConstraint(
                fields=["restaurant"], condition=Q(deleted_at__isnull=True),
                name="poscontrole_uma_integracao_por_restaurante"),
        ]

    def __str__(self):
        return f"POS Controle - {self.restaurant}"


class Vinculo(TimeStampedModel):
    """O id da POS Controle de um produto ou grupo nosso, e o que foi enviado."""

    TIPO_PRODUTO = "produto"
    TIPO_GRUPO = "grupo"
    TIPOS = [(TIPO_PRODUTO, "Produto"), (TIPO_GRUPO, "Grupo")]

    integracao = models.ForeignKey(Integracao, on_delete=models.CASCADE, related_name="vinculos")
    tipo = models.CharField(max_length=10, choices=TIPOS)
    local_id = models.UUIDField()
    externo_id = models.CharField(max_length=64, blank=True)
    # Hash do último corpo enviado: produto que não mudou não vai de novo.
    assinatura = models.CharField(max_length=64, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["integracao", "tipo", "local_id"], name="poscontrole_vinculo_unico"),
        ]
        indexes = [models.Index(fields=["integracao", "tipo", "externo_id"])]


class VendaRecebida(TenantModel):
    """Cada venda da POS Controle que chegou aqui, importada ou não.

    A trava contra importar duas vezes é a restrição única (integração, venda):
    o webhook e a busca podem trazer a mesma venda no mesmo segundo.
    """

    SITUACAO_IMPORTADA = "importada"
    SITUACAO_ERRO = "erro"
    # Cancelada na POS (`/canceledSales`): o pedido, se houve, foi estornado,
    # e a venda nunca mais é importada — nem pelo webhook, nem pelo Reprocessar.
    SITUACAO_CANCELADA = "cancelada"
    SITUACOES = [(SITUACAO_IMPORTADA, "Importada"), (SITUACAO_ERRO, "Com erro"),
                 (SITUACAO_CANCELADA, "Cancelada na POS")]
    ORIGEM_WEBHOOK = "webhook"
    ORIGEM_BUSCA = "busca"
    ORIGEM_REPROCESSO = "reprocesso"
    ORIGENS = [(ORIGEM_WEBHOOK, "Webhook"), (ORIGEM_BUSCA, "Busca"), (ORIGEM_REPROCESSO, "Reprocesso")]

    integracao = models.ForeignKey(Integracao, on_delete=models.CASCADE, related_name="vendas")
    venda_id = models.CharField(max_length=80)
    pedido = models.ForeignKey(
        "orders.Order", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    situacao = models.CharField(max_length=12, choices=SITUACOES)
    erro = models.TextField(blank=True)
    origem = models.CharField(max_length=12, choices=ORIGENS)
    tentativas = models.PositiveIntegerField(default=0)
    total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    # O que a POS cobrou menos o que o StarChef calcula para os mesmos itens:
    # negativo entrou como desconto, positivo como taxa de serviço.
    ajuste = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    vendida_em = models.CharField(max_length=40, blank=True)
    dados = models.JSONField(default=dict)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["integracao", "venda_id"], name="poscontrole_venda_unica"),
        ]

    def __str__(self):
        return f"Venda POS Controle {self.venda_id}"


from apps.poscontrole.models_smarttef import CardSmartTef  # noqa: E402,F401  (o Django acha o model por aqui)
