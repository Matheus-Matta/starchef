"""Confirmação (210200), Desconhecimento (210220) e Operação não Realizada
(210240): a manifestação que vale como declaração fiscal.

Nunca é automática. As regras (Ajuste SINIEF 07/05): 90 dias da autorização,
no máximo dois registros de cada tipo, e corrigir só até 30 dias depois da
primeira. Vale sempre a última.
"""
from datetime import timedelta

from django.utils import timezone

from apps.inbound_nfe.models import InboundNFe, NFeEvent, NFeIssue, NFeManifestation
from apps.inbound_nfe.services import prazos
from apps.inbound_nfe.services.eventos_de_manifestacao import (
    CSTAT_PRAZO_VENCIDO,
    buscar_xml_depois,
    mensagem_da_rejeicao,
    transmitir_evento,
)

ESTADO = {
    "confirm": ("210200", InboundNFe.MANIFEST_CONFIRMED, "Confirmação da Operação"),
    "unknown": ("210220", InboundNFe.MANIFEST_UNKNOWN, "Desconhecimento da Operação"),
    "not_performed": ("210240", InboundNFe.MANIFEST_NOT_PERFORMED, "Operação não Realizada"),
}
MAXIMO_POR_TIPO = 2


class ManifestacaoRecusada(Exception):
    """A manifestação não pode ser enviada; `code` diz à tela o porquê."""

    def __init__(self, mensagem, code, status=409):
        super().__init__(mensagem)
        self.code, self.status = code, status


def conclusivas_registradas(invoice):
    """`{(código, sequência): data}`: as enviadas daqui e as que a SEFAZ
    distribuiu (feitas no portal ou por outro sistema)."""
    codigos = [codigo for codigo, _, _ in ESTADO.values()]
    achadas = {}
    for codigo, seq, quando in NFeEvent.all_objects.filter(
        account=invoice.account, access_key=invoice.access_key, event_code__in=codigos,
        sefaz_cstat__in=("", "135", "136"),
    ).values_list("event_code", "sequence", "event_datetime"):
        achadas[(codigo, seq)] = quando
    for codigo, seq, quando in NFeManifestation.all_objects.filter(
        invoice=invoice, event_code__in=codigos, status=NFeManifestation.STATUS_ACCEPTED,
    ).values_list("event_code", "sequence", "registered_at"):
        achadas.setdefault((codigo, seq), quando)
    return achadas


def registrar_conclusiva(invoice, tipo, *, motivo="", user=None):
    """Envia a manifestação. Devolve a mensagem para a tela."""
    if tipo not in ESTADO:
        raise ManifestacaoRecusada("Tipo de manifestação desconhecido.", "invalid_event", 400)
    motivo = (motivo or "").strip()
    if tipo == "not_performed" and not 15 <= len(motivo) <= 255:
        raise ManifestacaoRecusada("Explique o motivo com 15 a 255 letras.", "reason_required", 400)
    codigo, estado, nome = ESTADO[tipo]
    if invoice.manifestation_status == estado:
        xml = _obter_xml(invoice) if tipo == "confirm" else ""
        return f"{nome} já estava registrada para esta nota. {xml}".strip()
    anteriores = conclusivas_registradas(invoice)
    _conferir_prazos(invoice, codigo, nome, anteriores)
    _conferir_situacao(invoice, user)

    sequencia = max((seq for cod, seq in anteriores if cod == codigo), default=0) + 1
    registro, resposta = transmitir_evento(invoice, tipo, sequencia=sequencia, motivo=motivo, user=user)
    if not resposta.is_success:
        vencido = resposta.event_cstat == CSTAT_PRAZO_VENCIDO
        raise ManifestacaoRecusada(
            mensagem_da_rejeicao(resposta), "conclusive_deadline_expired" if vencido else "sefaz_rejected")

    invoice.manifestation_status = estado
    invoice.save(update_fields=["manifestation_status"])
    protocolo = f" (Prot: {registro.protocol})" if registro.protocol else ""
    if tipo != "confirm":
        _pedir_revisao(invoice, nome, user)
        return f"{nome} registrada{protocolo}."
    return f"{nome} registrada{protocolo}. {_obter_xml(invoice, vinculado=resposta.event_cstat != "136")}".strip()


def _conferir_prazos(invoice, codigo, nome, anteriores):
    if prazos.prazo_vencido(invoice, "conclusive"):
        raise ManifestacaoRecusada(
            f"O prazo de {prazos.DIAS_CONCLUSIVA} dias para manifestar esta nota terminou.",
            "conclusive_deadline_expired")
    if sum(1 for cod, _ in anteriores if cod == codigo) >= MAXIMO_POR_TIPO:
        raise ManifestacaoRecusada(
            f"{nome} já foi registrada {MAXIMO_POR_TIPO} vezes, o máximo permitido.", "too_many_events")
    datas = [quando for quando in anteriores.values() if quando]
    if datas and timezone.now() > min(datas) + timedelta(days=prazos.DIAS_RETIFICACAO):
        raise ManifestacaoRecusada(
            f"A correção só é aceita até {prazos.DIAS_RETIFICACAO} dias depois da primeira manifestação.",
            "rectification_expired")


def _conferir_situacao(invoice, user):
    """Pergunta à SEFAZ se a nota ainda vale. Sem resposta, segue: a consulta é
    da SEFAZ do estado e o evento vai para a nacional, que recusa nota cancelada."""
    from apps.inbound_nfe.services import status_query

    if invoice.fiscal_status != InboundNFe.FISCAL_CANCELLED:
        status_query.query_nfe_status_sefaz(invoice, actor=user)
        invoice.refresh_from_db()
    if invoice.fiscal_status in (InboundNFe.FISCAL_CANCELLED, InboundNFe.FISCAL_DENIED):
        raise ManifestacaoRecusada("Esta nota está cancelada ou denegada na SEFAZ.", "invoice_not_authorized")


def _obter_xml(invoice, *, vinculado=True):
    from apps.inbound_nfe.services import manifestation

    if invoice.xml_status == InboundNFe.XML_STATUS_FULL_XML_AVAILABLE:
        return ""
    invoice.xml_status = InboundNFe.XML_STATUS_FULL_XML_PENDING
    invoice.save(update_fields=["xml_status"])
    # 136: a SEFAZ ainda vai vincular o evento à nota; pedir já não adianta.
    if vinculado and manifestation.fetch_full_xml(invoice):
        return "XML completo obtido: a nota está pronta para a conferência."
    if invoice.xml_status == InboundNFe.XML_STATUS_DISTRIBUTION_EXPIRED:
        return "A SEFAZ não distribui mais o XML desta nota: importe o arquivo do fornecedor."
    buscar_xml_depois(invoice)
    return "Aguardando a SEFAZ liberar o XML."


def _pedir_revisao(invoice, nome, user):
    """Mercadoria já lançada NÃO é estornada sozinha: abre uma pendência."""
    if invoice.status != InboundNFe.STATUS_RECEIVED:
        return
    NFeIssue.all_objects.create(
        account=invoice.account, restaurant=invoice.restaurant, branch=invoice.branch, nfe=invoice,
        issue_type=NFeIssue.TYPE_STATUS_INCONSISTENCY, created_by=user,
        description=f"{nome} registrada numa nota que já deu entrada. Revise o estoque e o pagamento.")
