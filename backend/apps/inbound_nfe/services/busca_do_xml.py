"""Busca o XML completo (procNFe) na SEFAZ pela chave de acesso (consChNFe)."""
import logging
import unicodedata

from django.utils import timezone

from apps.inbound_nfe.models import DFeDistributionDocument, InboundNFe
from apps.inbound_nfe.services.aplicar_xml import aplicar_xml_completo
from apps.inbound_nfe.services.config_fiscal import config_da_nota
from apps.inbound_nfe.services.consumo_da_sefaz import ConsultaSuspensa, exigir_consulta_liberada, registrar_656
from apps.inbound_nfe.services.identidade_fiscal import identidade_da_nota
from apps.inbound_nfe.services.sefaz_client import NFeDistribuicaoClient
from apps.inbound_nfe.services.xml_parser import parse_nfe_xml

logger = logging.getLogger(__name__)

CSTAT_FORA_DO_PRAZO = "632"


def fetch_full_xml(invoice) -> bool:
    """`True` quando o XML completo entrou na nota.

    `False` é "ainda não" (a SEFAZ demora a liberar depois da manifestação),
    salvo com `xml_status = distribution_expired`: aí não há o que tentar.
    """
    from apps.inbound_nfe.tasks import _resolve_uf_code

    if not invoice or not invoice.access_key:
        return False
    cnpj, environment = identidade_da_nota(invoice)
    if not cnpj:
        logger.error("fetch_full_xml: CNPJ não encontrado para %s", invoice.access_key)
        return False
    config = config_da_nota(invoice)
    client = NFeDistribuicaoClient(account=invoice.account, restaurant_id=invoice.restaurant_id, environment=environment)
    try:
        exigir_consulta_liberada(invoice.account, invoice.restaurant_id, cnpj)
        resposta = client.fetch_by_access_key(
            cnpj=cnpj, uf_code=_resolve_uf_code(config.uf if config else "RJ"), access_key=invoice.access_key)
        for doc in resposta.documents:
            if _e_nota_completa(doc):
                _receber(invoice, doc)
                return True
    except ConsultaSuspensa as exc:
        logger.warning("fetch_full_xml adiado para %s: %s", invoice.access_key, exc)
        return False
    except Exception as exc:  # noqa: BLE001 — a busca se repete; a nota não pode travar
        logger.error("Erro no fetch_full_xml para %s: %s", invoice.access_key, exc, exc_info=True)
        return False
    if resposta.cstat == "656":
        registrar_656(invoice.account, invoice.restaurant_id, resposta)
    invoice.xml_status = (InboundNFe.XML_STATUS_DISTRIBUTION_EXPIRED if _fora_do_prazo(resposta)
                          else InboundNFe.XML_STATUS_FULL_XML_PENDING)
    invoice.save(update_fields=["xml_status"])
    return False


def _fora_do_prazo(resposta):
    # O texto junto do código: a tabela de cStat é compartilhada entre
    # documentos, e o mesmo número já quis dizer outra coisa.
    motivo = unicodedata.normalize("NFKD", str(resposta.reason or "")).lower()
    return resposta.cstat == CSTAT_FORA_DO_PRAZO and "prazo" in motivo


def _e_nota_completa(doc):
    return (doc.schema.startswith("procNFe") or "<nfeProc" in doc.xml
            or ("<infNFe" in doc.xml and "<det" in doc.xml))


def _receber(invoice, doc):
    _guardar_documento(invoice, doc)
    aplicar_xml_completo(invoice, parse_nfe_xml(doc.xml), doc.xml, origem=InboundNFe.XML_SOURCE_SEFAZ, nsu=doc.nsu)
    from apps.inbound_nfe.services.notifications import notify_new_inbound_nfe

    notify_new_inbound_nfe(invoice)


def _guardar_documento(invoice, doc):
    documentos = DFeDistributionDocument.all_objects.filter(account=invoice.account)
    nsu = doc.nsu or invoice.nsu
    guardado = (documentos.filter(nsu=nsu).first() if nsu else None) or documentos.filter(
        access_key=invoice.access_key).first()
    if not guardado:
        guardado = DFeDistributionDocument(
            account=invoice.account, restaurant=invoice.restaurant, branch=invoice.branch,
            # Único por conta: "CONS_CHAVE" fixo só cabia UMA nota na conta.
            access_key=invoice.access_key, nsu=nsu or f"CH{invoice.access_key[-13:]}")
    guardado.schema = doc.schema or "procNFe_v4.00.xsd"
    guardado.xml = doc.xml
    guardado.document_type = DFeDistributionDocument.DOC_PROC_NFE
    guardado.processing_status = DFeDistributionDocument.PROCESSING_OK
    guardado.processed_at = timezone.now()
    guardado.save()
