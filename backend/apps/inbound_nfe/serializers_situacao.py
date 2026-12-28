"""Quatro situações que NÃO são a mesma coisa: a nota na SEFAZ, o XML, a
manifestação e a entrada. Um prazo de ciência vencido não trava as outras.

Tudo aqui é calculado do que já está gravado; nada disto é coluna.
"""
from rest_framework import serializers

from apps.inbound_nfe.models import InboundNFe, InboundNFeSettings, NFeManifestation
from apps.inbound_nfe.services.ciencia_vencida import ciencia_vencida
from apps.inbound_nfe.services.dados_do_xml import dados_da_nota
from apps.inbound_nfe.services.manifestacao_final import ESTADOS_FINAIS
from apps.inbound_nfe.services.prazos import prazo_obrigatorio, prazo_vencido, prazos_da_nota

CONFIRMADA_PELO_PRAZO = "confirmed_by_deadline"

_ENTRADA = {
    InboundNFe.STATUS_PENDING_MAPPING: "PENDING_MAPPING",
    InboundNFe.STATUS_PENDING_RECEIPT: "PENDING_REVIEW",
    InboundNFe.STATUS_RECEIVED: "COMPLETED",
}


class SituacaoFiscalMixin(serializers.Serializer):
    deadlines = serializers.SerializerMethodField()
    science_status = serializers.SerializerMethodField()
    manifestation_situation = serializers.SerializerMethodField()
    entry_status = serializers.SerializerMethodField()
    fiscal_details = serializers.SerializerMethodField()

    CAMPOS = ["xml_source", "xml_warnings", "deadlines", "science_status", "manifestation_situation",
              "entry_status", "fiscal_details"]

    def _tentativas(self, obj):
        # A listagem pré-carrega (`com_contagens`).
        if not hasattr(obj, "_manifestacoes"):
            obj._manifestacoes = list(NFeManifestation.all_objects.filter(invoice=obj).order_by("-created_at"))
        return obj._manifestacoes

    def get_deadlines(self, obj):
        return prazos_da_nota(obj)

    def get_science_status(self, obj):
        tentativas = [m for m in self._tentativas(obj) if m.event_code == "210210"]
        if any(m.status == NFeManifestation.STATUS_ACCEPTED for m in tentativas):
            return "registered"
        if ciencia_vencida(obj, tentativas):
            return "deadline_expired"
        return "rejected" if tentativas and tentativas[0].status == NFeManifestation.STATUS_REJECTED else "pending"

    def get_manifestation_situation(self, obj):
        """O registrado; sem conclusiva e com os 90 dias passados, a lei a
        presume confirmada. É só classificação: não há protocolo da SEFAZ."""
        if obj.manifestation_status in ESTADOS_FINAIS:
            return obj.manifestation_status
        if obj.fiscal_status == InboundNFe.FISCAL_AUTHORIZED and prazo_vencido(obj, "conclusive"):
            return CONFIRMADA_PELO_PRAZO
        if obj.manifestation_status == InboundNFe.MANIFEST_SCIENCE_REGISTERED:
            return obj.manifestation_status
        return "pending"

    def get_entry_status(self, obj):
        if obj.status == InboundNFe.STATUS_CANCELLED and obj.stock_applied_at:
            return "REVERSED"
        return _ENTRADA.get(obj.status, "NOT_STARTED")

    def get_fiscal_details(self, obj):
        """Só no detalhe: abre o XML inteiro."""
        if getattr(self.context.get("view"), "action", None) == "list":
            return None
        dados = dados_da_nota(obj)
        opcoes = InboundNFeSettings.da_loja(obj.account, obj.restaurant_id)
        vencido = prazo_vencido(obj, "conclusive")
        return {
            "operation": dados.natureza if dados else "",
            "operation_type": dados.tipo_de_operacao if dados and dados.completo else None,
            "recipient_document": dados.destinatario if dados else "",
            "installments": dados.duplicatas if dados else [],
            "mandatory_deadline": prazo_obrigatorio(obj, dados, opcoes.mandatory_sector),
            # Mais de 90 dias: o mês fiscal provavelmente já foi entregue.
            "fiscal_period_review": vencido and obj.status != InboundNFe.STATUS_RECEIVED,
            "attempts": [
                {
                    "id": str(m.pk), "event_type": m.event_type, "event_label": m.get_event_type_display(),
                    "event_code": m.event_code, "sequence": m.sequence, "status": m.status,
                    "cstat": m.sefaz_event_status or m.sefaz_batch_status,
                    "message": m.sefaz_event_reason or m.sefaz_batch_reason,
                    "protocol": m.protocol, "at": m.event_datetime, "previous_attempts": len(m.history or []),
                }
                for m in self._tentativas(obj)
            ],
        }
