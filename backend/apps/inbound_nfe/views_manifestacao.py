"""As ações de manifestação da NF-e de entrada e as opções de cada unidade."""
from rest_framework import serializers, status
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from apps.core.audit import record_audit
from apps.core.permissions import effective_permission_codes
from apps.inbound_nfe.models import InboundNFe, InboundNFeSettings
from apps.inbound_nfe.services.eventos_de_manifestacao import EnvioEmAndamento, SemCnpj
from apps.inbound_nfe.services.manifestacao_conclusiva import ManifestacaoRecusada, registrar_conclusiva
from apps.inbound_nfe.services.sefaz_na_nuvem import SefazSoNaNuvem, exigir_que_fale_com_a_sefaz
from apps.inbound_nfe.tenant_scope import restaurante_escolhido


def exigir_permissao_de_manifestar(user):
    """Manifestar é declaração fiscal: gerente ou acima (`stock.manage`)."""
    codigos = effective_permission_codes(user)
    if "*" not in codigos and "stock.manage" not in codigos:
        raise PermissionDenied("Você não tem permissão para manifestar notas fiscais na SEFAZ.")


def _recusa(code, mensagem, http=status.HTTP_409_CONFLICT):
    return Response({"code": code, "message": mensagem}, status=http)


class ManifestRequestSerializer(serializers.Serializer):
    event = serializers.ChoiceField(choices=["confirm", "unknown", "not_performed"])
    reason = serializers.CharField(required=False, allow_blank=True, default="", max_length=255)
    # O "sim, recebi" de quem confirma: nunca se confirma só para baixar o XML.
    goods_received = serializers.BooleanField(required=False, default=False)


class InboundNFeSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = InboundNFeSettings
        fields = ["auto_science", "science_alert_days", "conclusive_alert_days", "mandatory_sector"]
        extra_kwargs = {
            "science_alert_days": {"min_value": 1, "max_value": 9},
            "conclusive_alert_days": {"min_value": 1, "max_value": 60},
        }


class ManifestacaoActionsMixin:
    """Entra no `InboundNFeViewSet`."""

    @action(detail=True, methods=["post"], url_path="register-science")
    def register_science_action(self, request, pk=None, *args, **kwargs):
        """Ciência (210210) e, se aceita, a busca imediata do XML completo."""
        from apps.inbound_nfe.services.ciencia_vencida import ciencia_vencida
        from apps.inbound_nfe.services.manifestacao_final import SEM_REENVIO, ja_tem_manifestacao_final
        from apps.inbound_nfe.services.manifestation import register_science

        exigir_permissao_de_manifestar(request.user)
        invoice = self.get_object()
        if ja_tem_manifestacao_final(invoice):
            return Response({**SEM_REENVIO, "invoice": self.get_serializer(invoice).data})
        success, message = register_science(invoice, user=request.user)
        invoice.refresh_from_db()
        if not success and ciencia_vencida(invoice):
            return _recusa("science_deadline_expired", message)
        if not success:
            return _recusa("science_rejected", message, status.HTTP_400_BAD_REQUEST)
        return Response({"success": True, "message": message, "invoice": self.get_serializer(invoice).data})

    @action(detail=True, methods=["post"], url_path="fetch-full-xml")
    def fetch_full_xml_action(self, request, pk=None, *args, **kwargs):
        """Busca o XML completo pela chave de acesso (consChNFe)."""
        from apps.inbound_nfe.services.manifestation import fetch_full_xml

        invoice = self.get_object()
        success = fetch_full_xml(invoice)
        invoice.refresh_from_db()
        if success:
            message = "XML completo obtido com sucesso da SEFAZ!"
        elif invoice.xml_status == InboundNFe.XML_STATUS_DISTRIBUTION_EXPIRED:
            message = "A SEFAZ não distribui mais o XML desta nota. Importe o arquivo do fornecedor."
        else:
            message = "A SEFAZ ainda não liberou o XML completo. Tente novamente mais tarde."
        return Response({"success": success, "message": message, "invoice": self.get_serializer(invoice).data})

    @action(detail=True, methods=["post"])
    def manifest(self, request, pk=None, *args, **kwargs):
        """Confirmação, Desconhecimento ou Operação não Realizada."""
        exigir_permissao_de_manifestar(request.user)
        invoice = self.get_object()
        pedido = ManifestRequestSerializer(data=request.data)
        pedido.is_valid(raise_exception=True)
        evento, motivo = pedido.validated_data["event"], pedido.validated_data["reason"]
        if evento == "confirm" and not pedido.validated_data["goods_received"]:
            return _recusa("receipt_not_confirmed", "Confirme que recebeu as mercadorias desta nota.",
                           status.HTTP_400_BAD_REQUEST)
        try:
            exigir_que_fale_com_a_sefaz()
            message = registrar_conclusiva(invoice, evento, motivo=motivo, user=request.user)
        except ManifestacaoRecusada as exc:
            return _recusa(exc.code, str(exc), exc.status)
        except SefazSoNaNuvem as exc:
            return _recusa("sefaz_na_nuvem", str(exc))
        except EnvioEmAndamento as exc:
            return _recusa("event_in_flight", str(exc))
        except SemCnpj as exc:
            return _recusa("missing_cnpj", str(exc), status.HTTP_400_BAD_REQUEST)
        except Exception as exc:  # noqa: BLE001 — certificado ou rede: a tentativa já ficou gravada
            return _recusa("sefaz_unavailable", f"Não foi possível falar com a SEFAZ: {exc}",
                           status.HTTP_503_SERVICE_UNAVAILABLE)
        record_audit(action="inbound_nfe.manifest", instance=invoice, actor=request.user, reason=motivo,
                     metadata={"event": evento, "access_key": invoice.access_key}, request=request)
        invoice.refresh_from_db()
        return Response({"success": True, "message": message, "invoice": self.get_serializer(invoice).data})

    @action(detail=False, methods=["get", "put"], url_path="settings")
    def unit_settings(self, request, *args, **kwargs):
        """As opções de manifestação da unidade escolhida."""
        from apps.restaurants.models import Restaurant

        loja = Restaurant.all_objects.filter(
            account=request.account, pk=restaurante_escolhido(request), deleted_at__isnull=True).first()
        if loja is None:
            return _recusa("restaurant_required", "Escolha a unidade.", status.HTTP_400_BAD_REQUEST)
        opcoes = InboundNFeSettings.da_loja(request.account, loja.pk)
        if request.method == "PUT":
            exigir_permissao_de_manifestar(request.user)
            dados = InboundNFeSettingsSerializer(opcoes, data=request.data, partial=True)
            dados.is_valid(raise_exception=True)
            dados.save(updated_by=request.user)
        return Response(InboundNFeSettingsSerializer(opcoes).data)
