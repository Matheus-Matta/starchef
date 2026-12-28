"""O certificado A1 da NFC-e para o StarChef Desktop: `GET /fiscal/config/{id}/desktop-certificate/`.

O desktop emite pelo Comunicador Fiscal que vem no instalador dele. O A1 e a
senha eram escolhidos e digitados em CADA caixa, e de novo em cada caixa a
cada renovação do certificado. O cadastro fiscal daqui já guarda os dois (é
com eles que a nota da nuvem é assinada): esta rota os entrega ao caixa, que os
passa direto ao comunicador dele — o PDV não grava o arquivo.

Quem pode: o administrador da conta, ou gerente (ou acima) da MESMA loja da
configuração. Operador de caixa não exporta o A1: o caixa recebe o certificado
quando um gerente entra nele (uma vez, e de novo só quando o A1 mudar). Terminal
revogado não recebe. Cada entrega fica na auditoria (quem, de que terminal).

`?chave=<X25519 base64>`: a chave pública do comunicador daquele caixa. Com ela (e com `STARCHEF_A1_ENVELOPE_KEY`
configurada no servidor), o A1 e a senha voltam num envelope assinado que só aquele comunicador abre
(`envelope_do_certificado.py`): o PDV repassa sem ver nada. Sem ela (comunicador anterior) ou sem a chave do servidor,
voltam abertos, como antes, pela conexão HTTPS.

`?tenho=<sha256>`: o caixa já tem este arquivo. Igual ao de agora, a resposta
não traz o certificado (`mudou: false`) e nada vai para a auditoria — o caixa
pergunta a cada login de gerente sem tirar uma cópia nova toda vez.
"""
import hashlib
import re

from rest_framework import status
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.core.access import has_role_at_least, is_tenant_admin
from apps.core.audit import record_audit
from apps.core.models import AuditLog


def pode_exportar(user, config):
    if is_tenant_admin(user):
        return True
    profile = getattr(user, "profile", None)
    da_loja = bool(profile and profile.restaurant_id and str(profile.restaurant_id) == str(config.restaurant_id))
    return da_loja and has_role_at_least(user, "manager")


class CertificadoDoDesktopMixin:
    @action(detail=True, methods=["get"], url_path="desktop-certificate")
    def desktop_certificate(self, request, pk=None):
        """O A1 (base64) e a senha desta configuração. 404 fora da loja; 403 para quem não é gerente."""
        import base64

        from apps.invoices.emission_secrets import segredos_de
        from apps.payments.models import PdvTerminal
        from apps.payments.terminals import installation_id_from_request

        config = self.get_object()
        if not pode_exportar(request.user, config):
            profile = getattr(request.user, "profile", None)
            da_loja = is_tenant_admin(request.user) or bool(profile and str(profile.restaurant_id) == str(config.restaurant_id))
            if not da_loja:
                return Response({"detail": "Configuracao fiscal nao encontrada."}, status=status.HTTP_404_NOT_FOUND)
            return Response({"detail": "So gerente ou administrador baixa o certificado para o caixa."}, status=status.HTTP_403_FORBIDDEN)
        instalacao = installation_id_from_request(request)
        if instalacao and PdvTerminal.all_objects.filter(account=config.account, installation_id=instalacao).exclude(
                is_active=True, revoked_at__isnull=True).exists():
            return Response({"detail": "Este terminal foi revogado no StarChef."}, status=status.HTTP_403_FORBIDDEN)
        segredos = segredos_de(config)
        pfx = segredos.certificate_base64
        if not pfx:
            return Response({"configurado": False}, status=status.HTTP_200_OK)
        digest = hashlib.sha256(base64.b64decode(pfx)).hexdigest()
        vence = config.certificate_valid_until.isoformat() if config.certificate_valid_until else None
        if request.query_params.get("tenho") == digest:
            return Response({"configurado": True, "mudou": False, "sha256": digest, "vence_em": vence})
        from apps.invoices.envelope_do_certificado import chave_de_assinatura, chave_de_destino, fechar

        bruta = request.query_params.get("chave")
        destino = chave_de_destino(bruta) if bruta else None
        if bruta and destino is None:
            return Response({"detail": "Chave do comunicador invalida."}, status=status.HTTP_400_BAD_REQUEST)
        # Envelope só assinado: sem a chave do StarChef configurada no servidor, o A1 vai como antes.
        assinante = chave_de_assinatura() if destino is not None else None
        if assinante is None:
            destino = None
        record_audit(action=AuditLog.ACTION_PRINTED, instance=config, actor=request.user, request=request,
                     reason="Certificado A1 entregue ao StarChef Desktop",
                     metadata={"event": "desktop_certificate_delivered", "terminal": instalacao, "sha256": digest,
                               "cifrado": destino is not None})
        corpo = {"configurado": True, "mudou": True, "sha256": digest, "vence_em": vence}
        if destino is not None:
            # O CNPJ do emitente como o comunicador grava: o da configuração fiscal, ou o do restaurante.
            cnpj = re.sub(r"[^0-9A-Z]", "", (config.cnpj or config.restaurant.cnpj or "").upper())
            corpo["envelope"] = fechar(destino, cnpj, config.pk, instalacao, pfx, segredos.certificate_password, assinante)
        else:
            corpo.update(pfx_base64=pfx, senha=segredos.certificate_password)
        resposta = Response(corpo)
        # O A1 e a senha não ficam em cache nenhum (proxy da loja, navegador).
        resposta["Cache-Control"] = "no-store"
        resposta["Pragma"] = "no-cache"
        return resposta
