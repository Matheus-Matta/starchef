"""REFAZER NO TERMINAL a nota que o StarChef Desktop não conseguiu emitir.

A NFC-e da venda do desktop é dele (`order.fiscal_by_terminal`): só ele tem o
Comunicador Fiscal, o certificado e a série própria. Quando ela sai com erro
(recusada pela SEFAZ, bloqueada por cadastro incompleto), a retaguarda via
"Nota fiscal não emitida" e não tinha o que fazer: corrigia o produto aqui e
precisava ir até o caixa apertar Refazer.

Agora o "Emitir nota" do pedido, nessa venda, PEDE ao terminal: marca o pedido
(`metafields["refazer_nota"]`) e o desktop, na próxima sincronização, baixa o
cadastro de agora, refaz a nota no MESMO número e responde. A nuvem nunca emite
a nota do terminal: duas notas para a mesma venda seriam piores que nenhuma.

    GET  /invoices/desktop-redo/?restaurant=  → os pedidos marcados (o desktop)
    POST /invoices/desktop-redo/ {order, resultado, motivo} → o desktop respondeu
"""
from django.utils import timezone
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.audit import record_audit
from apps.core.models import AuditLog

CHAVE = "refazer_nota"
RESULTADOS = {"refeita", "reenviada", "na_fila", "nao_refeita"}


def pedir(order, user):
    """O pedido é do terminal e está sem nota (o `/emit/` já respondeu a que existe): marca para ele refazer.
    Devolve a resposta do `/emit/`, ou None."""
    if not getattr(order, "fiscal_by_terminal", False):
        return None
    order.metafields = {**(order.metafields or {}), CHAVE: timezone.now().isoformat()}
    order.save(update_fields=["metafields", "updated_at"])
    record_audit(action=AuditLog.ACTION_UPDATED, instance=order, actor=user, metadata={"event": "desktop_invoice_redo_requested"})
    return {
        "emitted": False, "fiscal_state": "requested_to_terminal", "printable": False,
        "message": ("A nota desta venda é do terminal (StarChef Desktop). Pedido enviado: o PDV que fez a venda "
                    "refaz a nota com o cadastro de agora assim que sincronizar (ele precisa estar ligado)."),
    }


class RefazerNoTerminalView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def _pedidos(self, request):
        from apps.orders.models import Order

        pedidos = Order.all_objects.filter(account=request.account, fiscal_by_terminal=True, deleted_at__isnull=True,
                                           metafields__has_key=CHAVE)
        restaurante = request.query_params.get("restaurant") or (request.data.get("restaurant") if request.method == "POST" else None)
        return pedidos.filter(restaurant_id=restaurante) if restaurante else pedidos

    def get(self, request):
        pedidos = self._pedidos(request).order_by("created_at")[:50]
        return Response({"results": [{"order": str(p.pk), "sequence": p.sequence, "requested_at": p.metafields.get(CHAVE)} for p in pedidos]})

    def post(self, request):
        from apps.core.tenant import tenant_context

        pedido = self._pedidos(request).filter(pk=request.data.get("order")).first()
        resultado = str(request.data.get("resultado") or "")
        if pedido is None or resultado not in RESULTADOS:
            return Response({"detail": "Pedido sem refazer pendente, ou resultado inválido."}, status=status.HTTP_400_BAD_REQUEST)
        with tenant_context(pedido.account):
            pedido.metafields = {k: v for k, v in (pedido.metafields or {}).items() if k != CHAVE}
            pedido.save(update_fields=["metafields", "updated_at"])
            record_audit(action=AuditLog.ACTION_UPDATED, instance=pedido, actor=request.user,
                         reason=str(request.data.get("motivo") or "")[:300],
                         metadata={"event": "desktop_invoice_redo_answered", "resultado": resultado})
        return Response({"ok": True})
