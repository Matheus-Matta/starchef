"""Cada card enviado ao Smart TEF: uma cobrança ou uma impressão na maquininha.

O Smart TEF devolve o estado pelo webhook (e pela consulta, de reserva). O card
guarda o último estado e, na cobrança concluída, o recebimento que ela gerou —
é esse vínculo que impede o mesmo pagamento de entrar duas vezes quando o
webhook chega repetido (a documentação avisa que ele pode chegar).
"""
from django.db import models
from django.db.models import Q

from apps.core.models import TenantModel

#: Estados em que o card ainda pode mudar sozinho (o POS está com ele).
EM_ANDAMENTO = ("PDT", "PROC_PAG", "SOL_EST", "PROC_EST", "PROC", "PARTIAL_PAG")
#: Cobrança que o cliente ainda pode pagar: só UMA por pedido.
AGUARDANDO = ("PDT", "PROC_PAG", "PARTIAL_PAG")


class CardSmartTef(TenantModel):
    TIPO_PAGAMENTO = "PAYMENT"
    TIPO_IMPRESSAO = "PRINT"
    TIPOS = [(TIPO_PAGAMENTO, "Cobrança"), (TIPO_IMPRESSAO, "Impressão")]
    AGUARDANDO = AGUARDANDO

    integracao = models.ForeignKey("poscontrole.Integracao", on_delete=models.CASCADE, related_name="cards")
    tipo = models.CharField(max_length=10, choices=TIPOS)
    # O `payment_identifier`/`print_identifier` que o Smart TEF gera.
    identificador = models.CharField(max_length=64, unique=True)
    pedido = models.ForeignKey("orders.Order", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    valor = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    forma_pedida = models.CharField(max_length=10, blank=True)
    serial_pos = models.CharField(max_length=40, blank=True)
    # PDT, PROC_PAG, CNC, REJ_PAG, CAN_ERP, SOL_EST, EST... (§ Referência do Smart TEF).
    status = models.CharField(max_length=12, default="PDT")
    motivo = models.TextField(blank=True)
    pagamento = models.ForeignKey(
        "payments.Payment", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    # Impressão longa vai em partes (o Smart TEF aceita até 2000px de altura).
    parte = models.PositiveSmallIntegerField(default=1)
    dados = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["integracao", "status"])]
        constraints = [
            # Dois caixas cobrando o mesmo pedido ao mesmo tempo: a trava do
            # pedido enfileira, e este índice é a defesa que o `if` não é.
            models.UniqueConstraint(
                fields=["pedido"], condition=Q(tipo="PAYMENT", status__in=AGUARDANDO, deleted_at__isnull=True),
                name="smarttef_uma_cobranca_aguardando_por_pedido"),
        ]

    @property
    def em_andamento(self):
        return self.status in EM_ANDAMENTO

    def __str__(self):
        return f"Smart TEF {self.get_tipo_display()} {self.identificador}"
