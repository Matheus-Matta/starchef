from rest_framework import serializers

from apps.poscontrole.models import CardSmartTef

ROTULOS = {
    "PDT": "Aguardando na maquininha", "PROC_PAG": "Pagando", "CNC": "Pago", "CAN_ERP": "Cancelado aqui",
    "REJ_PAG": "Recusado", "SOL_EST": "Estorno pedido", "PROC_EST": "Estornando", "EST": "Estornado",
    "REJ_EST": "Estorno recusado", "PARTIAL_PAG": "Pago em parte", "PARTIAL_EST": "Estornado em parte",
    "PROC": "Imprimindo", "IMP": "Impresso", "REJ": "Impressão recusada",
}


class CardSmartTefSerializer(serializers.ModelSerializer):
    tipo_label = serializers.CharField(source="get_tipo_display", read_only=True)
    status_label = serializers.SerializerMethodField()
    pedido_numero = serializers.IntegerField(source="pedido.sequence", read_only=True, default=None)
    pagamento_status = serializers.CharField(source="pagamento.status", read_only=True, default=None)

    class Meta:
        model = CardSmartTef
        fields = [
            "id", "restaurant", "tipo", "tipo_label", "identificador", "pedido", "pedido_numero", "valor",
            "forma_pedida", "serial_pos", "status", "status_label", "em_andamento", "motivo", "pagamento",
            "pagamento_status", "parte", "created_at", "updated_at",
        ]
        read_only_fields = fields

    def get_status_label(self, obj):
        # CNC é "concluído" nos dois tipos; na impressão, a maquininha terminou.
        if obj.tipo == CardSmartTef.TIPO_IMPRESSAO and obj.status == "CNC":
            return "Concluído"
        return ROTULOS.get(obj.status, obj.status)
