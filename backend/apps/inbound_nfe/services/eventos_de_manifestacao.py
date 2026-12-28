"""O envio de um evento de manifestação e o registro de cada tentativa.

A linha é gravada ANTES de falar com a SEFAZ, e a conversa acontece fora da
transação: se o processo cair no meio, fica escrito que houve um envio.
"""
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.inbound_nfe.models import InboundNFe, NFeManifestation
from apps.inbound_nfe.services.identidade_fiscal import identidade_da_nota

EM_VOO = timedelta(minutes=2)
CSTAT_PRAZO_VENCIDO = "596"


class EnvioEmAndamento(RuntimeError):
    """Outra pessoa está enviando o mesmo evento agora."""


class SemCnpj(ValueError):
    """A loja não tem CNPJ no perfil fiscal."""


def _tentativa_anterior(m):
    return {
        "attempt_at": timezone.now().isoformat(),
        "status": m.status,
        "sefaz_batch_status": m.sefaz_batch_status,
        "sefaz_batch_reason": m.sefaz_batch_reason,
        "sefaz_event_status": m.sefaz_event_status,
        "sefaz_event_reason": m.sefaz_event_reason,
        "protocol": m.protocol,
        "request_xml": m.request_xml,
        "response_xml": m.response_xml,
    }


def _abrir_registro(invoice, tipo, codigo, sequencia, motivo, user):
    with transaction.atomic():
        InboundNFe.all_objects.select_for_update().get(pk=invoice.pk)
        registro = NFeManifestation.all_objects.filter(
            invoice=invoice, event_code=codigo, sequence=sequencia).first()
        if registro is None:
            return NFeManifestation.all_objects.create(
                account=invoice.account, branch=invoice.branch, restaurant=invoice.restaurant,
                invoice=invoice, access_key=invoice.access_key, event_type=tipo, event_code=codigo,
                sequence=sequencia, event_datetime=timezone.now(), reason=motivo, created_by=user)
        if registro.status == NFeManifestation.STATUS_ACCEPTED:
            raise EnvioEmAndamento("Este evento acabou de ser registrado na SEFAZ. Atualize a nota.")
        em_voo = registro.status == NFeManifestation.STATUS_PENDING
        if em_voo and timezone.now() - registro.event_datetime < EM_VOO:
            raise EnvioEmAndamento("Este evento já está sendo enviado à SEFAZ. Aguarde um instante.")
        registro.history = [*(registro.history or []), _tentativa_anterior(registro)]
        registro.status = NFeManifestation.STATUS_PENDING
        registro.event_datetime = timezone.now()
        registro.reason = motivo
        registro.save()
        return registro


def transmitir_evento(invoice, tipo, *, sequencia=1, motivo="", user=None):
    """Envia e grava o resultado. Devolve `(registro, resposta)`.

    Falha de comunicação fica no registro como ERROR e sobe para quem chamou.
    """
    from apps.inbound_nfe.services import manifestation  # os testes trocam `manifest_nfe` lá

    cnpj, environment = identidade_da_nota(invoice)
    if not cnpj:
        raise SemCnpj("CNPJ não configurado no perfil fiscal para manifestação.")
    codigo = manifestation.EVENT_CONFIG[tipo]["code"]
    registro = _abrir_registro(invoice, tipo, codigo, sequencia, motivo, user)
    try:
        resposta = manifestation.manifest_nfe(
            account=invoice.account, cnpj=cnpj, access_key=invoice.access_key, event_type=tipo,
            environment=environment, restaurant_id=invoice.restaurant_id, reason=motivo, seq=sequencia)
    except Exception as exc:
        registro.status = NFeManifestation.STATUS_ERROR
        registro.sefaz_event_reason = str(exc)
        registro.save()
        raise
    registro.sefaz_batch_status = resposta.batch_cstat
    registro.sefaz_batch_reason = resposta.batch_reason
    registro.sefaz_event_status = resposta.event_cstat or ""
    registro.sefaz_event_reason = resposta.event_reason or ""
    registro.protocol = resposta.protocol or ""
    registro.request_xml = resposta.request_xml
    registro.response_xml = resposta.raw_xml
    registro.registered_at = (resposta.registered_at or timezone.now()) if resposta.is_success else None
    registro.status = NFeManifestation.STATUS_ACCEPTED if resposta.is_success else NFeManifestation.STATUS_REJECTED
    registro.save()
    return registro, resposta


def mensagem_da_rejeicao(resposta):
    motivo = resposta.event_reason or resposta.batch_reason or "Rejeição desconhecida na SEFAZ."
    return f"Rejeição SEFAZ ({resposta.event_cstat or resposta.batch_cstat}): {motivo}"


def buscar_xml_depois(invoice):
    """Enfileira a busca do XML; sem fila, a sincronização por NSU o traz."""
    import logging

    from apps.inbound_nfe.tasks import fetch_full_xml_task

    try:
        fetch_full_xml_task.delay(str(invoice.id))
    except Exception as exc:  # noqa: BLE001 — o evento já foi aceito; a fila é só atalho
        logging.getLogger(__name__).warning("Não foi possível enfileirar a busca do XML: %s", exc)
