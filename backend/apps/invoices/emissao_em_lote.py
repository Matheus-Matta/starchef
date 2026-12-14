"""Emitir a NFC-e de VÁRIOS pedidos pagos de uma vez, no worker.

Para as vendas que ficaram sem nota: o "não" no modo "emitir ao confirmar a
impressão", o modo "nunca emitir", a SEFAZ fora do ar, o cadastro fiscal que
faltava e foi corrigido depois. O pedido continua pago e válido sem a nota; é
aqui que a retaguarda a emite depois, sem abrir pedido por pedido.

Vai para o worker (`BulkJob`) porque cada nota pode esperar a SEFAZ inteira
(até 40 s): cem delas numa requisição derrubavam o gunicorn por timeout. O
resultado chega pelo sino de notificações.

A emissão daqui é PEDIDA por alguém, como o botão "Emitir NFC-e" do pedido:
vale em qualquer modo de emissão (`apps/restaurants/emissao_da_nota.py`).
"""
from django.core.exceptions import ValidationError

from apps.bulk_jobs.models import BulkJob
from apps.bulk_jobs.services import enqueue_bulk_job

#: Cada nota pode levar a SEFAZ inteira; o worker é recuperado aos 35 min
#: (`bulk_jobs.tasks.recover_bulk_jobs`). Cem cabem com folga.
MAXIMO = 100


def enfileirar(request, pedidos_visiveis):
    """Cria o lote com os pedidos que este usuário enxerga. Uma consulta só."""
    ids = request.data.get("ids") or []
    if not isinstance(ids, list) or not ids or len(ids) > MAXIMO:
        raise ValidationError(f"Selecione de 1 a {MAXIMO} pedidos para emitir a NFC-e.")
    ids = list(dict.fromkeys(str(pk) for pk in ids))
    visiveis = pedidos_visiveis.filter(pk__in=ids).values_list("pk", flat=True)
    return enqueue_bulk_job(
        account=request.account, user=request.user, action=BulkJob.INVOICE_EMIT,
        payload={"ids": ids, "visible_ids": [str(pk) for pk in visiveis]}, total=len(ids),
    )


def _motivo_para_pular(pedido):
    """Por que este pedido não entra na emissão; `None` = emite."""
    from apps.invoices.models import Invoice
    from apps.invoices.services import fiscal_emission_skipped_reason
    from apps.orders.models import Order

    if pedido.status != Order.STATUS_PAID:
        return "O pedido não está pago."
    nota = getattr(pedido, "invoice", None)
    if nota is not None and nota.status in (Invoice.STATUS_PENDING, Invoice.STATUS_ISSUED):
        return "já tem nota"
    if nota is not None and nota.status == Invoice.STATUS_CANCELLED:
        return "A nota deste pedido foi cancelada."
    return fiscal_emission_skipped_reason(pedido) or None


def run_invoice_emit_job(job):
    from apps.invoices.models import Invoice
    from apps.invoices.services import emit_fiscal_invoice, mark_terminal_prints
    from apps.orders.models import Order

    ids = job.payload["ids"]
    pedidos = {
        str(p.pk): p
        for p in Order.objects.select_related("restaurant", "branch", "invoice").filter(
            pk__in=job.payload["visible_ids"])
    }
    resultado = {"requested": len(ids), "emitted": 0, "skipped_issued": 0, "failed": 0, "errors": []}
    for pedido_id in ids:
        pedido = pedidos.get(pedido_id)
        motivo = "Pedido não encontrado." if pedido is None else _motivo_para_pular(pedido)
        if motivo == "já tem nota":
            resultado["skipped_issued"] += 1
            continue
        if motivo:
            _falha(resultado, pedido_id, motivo)
            continue
        try:
            nota = emit_fiscal_invoice(pedido, user=job.requested_by)
        except ValidationError as exc:
            _falha(resultado, pedido_id, exc.messages[0])
            continue
        except Exception as exc:  # noqa: BLE001 — um pedido não para o lote inteiro
            _falha(resultado, pedido_id, f"Erro inesperado: {exc}")
            continue
        # Venda antiga: o DANFE não sai sozinho numa impressora da loja horas
        # depois. A marca impede o cupom automático quando a SEFAZ autorizar;
        # quem quiser o papel imprime pelo pedido.
        if mark_terminal_prints(nota):
            nota.save(update_fields=["fiscal_payload", "updated_at"])
        if nota.status == Invoice.STATUS_ERROR:
            _falha(resultado, pedido_id, nota.error_message or "A SEFAZ recusou a nota.")
            continue
        resultado["emitted"] += 1
    return resultado


def resumo(job):
    """Título, texto, se tem aviso e o link do sino (`bulk_jobs.services`)."""
    resultado = job.result
    falhas = resultado.get("failed", 0)
    texto = (f"{resultado.get('emitted', 0)} emitida(s), {resultado.get('skipped_issued', 0)} já tinham nota, "
             f"{falhas} com falha.")
    erros = resultado.get("errors", [])
    if erros:
        texto = f"{texto} Primeiro motivo: {erros[0]['message']}"
    return "Emissão de NFC-e em lote concluída", texto, bool(falhas), "/pedidos"


def _falha(resultado, pedido_id, mensagem):
    resultado["failed"] += 1
    resultado["errors"].append({"id": str(pedido_id), "message": mensagem})
