"""Tarefas da manifestação: a ciência automática e o aviso de prazo."""
import logging

from celery import shared_task
from django.db.models import Q

from apps.inbound_nfe.models import InboundNFe, InboundNFeSettings
from apps.inbound_nfe.services.prazos import prazo_vencido, prazos_da_nota

logger = logging.getLogger(__name__)


def dar_ciencia_se_a_loja_quiser(invoice):
    """Só com a opção ligada: a ciência cria a obrigação de manifestar depois."""
    if not InboundNFeSettings.da_loja(invoice.account, invoice.restaurant_id).auto_science:
        return
    if prazo_vencido(invoice, "science"):
        return
    try:
        registrar_ciencia_task.delay(str(invoice.pk))
    except Exception as exc:  # noqa: BLE001 — a nota já está na tela; dá-se à mão
        logger.warning("Ciência automática não enfileirada para %s: %s", invoice.access_key, exc)


@shared_task
def registrar_ciencia_task(invoice_id):
    from apps.inbound_nfe.services.manifestation import register_science

    invoice = InboundNFe.all_objects.filter(pk=invoice_id).first()
    # Pode ter sido manifestada à mão ou cancelada enquanto esperava a fila.
    if (invoice is None or invoice.manifestation_status != InboundNFe.MANIFEST_NONE
            or invoice.fiscal_status != InboundNFe.FISCAL_AUTHORIZED):
        return
    ok, mensagem = register_science(invoice)
    if not ok:
        logger.warning("Ciência automática recusada para %s: %s", invoice.access_key, mensagem)


@shared_task
def avisar_prazos_de_manifestacao():
    """Uma vez por dia, um aviso por loja com o que está para vencer."""
    from apps.inbound_nfe.services.sefaz_na_nuvem import esta_instalacao_fala_com_a_sefaz

    if not esta_instalacao_fala_com_a_sefaz():
        return
    contagem, regras = {}, {}
    for nota in _sem_conclusiva().iterator(chunk_size=200):
        prazos = prazos_da_nota(nota)
        if prazos is None:
            continue
        loja = nota.restaurant
        if loja.pk not in regras:
            regras[loja.pk] = InboundNFeSettings.da_loja(nota.account, loja.pk)
        ciencia, conclusiva = contagem.get(loja, (0, 0))
        sem_ciencia = (nota.xml_status != InboundNFe.XML_STATUS_FULL_XML_AVAILABLE
                       and nota.manifestation_status != InboundNFe.MANIFEST_SCIENCE_REGISTERED)
        ciencia += sem_ciencia and _perto(prazos["science"], regras[loja.pk].science_alert_days)
        conclusiva += _perto(prazos["conclusive"], regras[loja.pk].conclusive_alert_days)
        contagem[loja] = (ciencia, conclusiva)
    for loja, (ciencia, conclusiva) in contagem.items():
        _avisar(loja, ciencia, conclusiva)


def _sem_conclusiva():
    from datetime import timedelta

    from django.utils import timezone

    from apps.inbound_nfe.services.manifestacao_final import ESTADOS_FINAIS
    from apps.inbound_nfe.services.prazos import DIAS_CONCLUSIVA

    # A autorização pode ser depois da emissão; a folga cobre a contingência.
    desde = timezone.now() - timedelta(days=DIAS_CONCLUSIVA + 10)
    return (
        InboundNFe.all_objects.select_related("account", "restaurant")
        .filter(deleted_at__isnull=True, issue_date__gte=desde, fiscal_status=InboundNFe.FISCAL_AUTHORIZED)
        .exclude(Q(manifestation_status__in=ESTADOS_FINAIS) | Q(status=InboundNFe.STATUS_CANCELLED))
    )


def _perto(janela, dias):
    return int(not janela["expired"] and janela["days_left"] <= dias)


def _avisar(loja, ciencia, conclusiva):
    from apps.notifications.models import Notification
    from apps.notifications.services import managers_of_account, notify

    partes = []
    if ciencia:
        partes.append(f"{ciencia} nota(s) com o prazo de ciência acabando")
    if conclusiva:
        partes.append(f"{conclusiva} nota(s) com o prazo de confirmação acabando")
    if not partes:
        return
    notify(
        recipients=managers_of_account(loja.account_id), account=loja.account,
        category=Notification.CATEGORY_STOCK, level=Notification.LEVEL_WARNING,
        title=f"Prazo de manifestação de NF-e — {loja.trade_name}",
        body=" e ".join(partes) + ".", url="/inbound-nfe/", entity="inbound_nfe",
    )
