"""Um XML completo entra na nota SEMPRE por aqui, venha de onde vier.

Eram três cópias (distribuição, busca por chave e arquivo importado), e cada
uma mexia no status do seu jeito. Duas reabriam nota já recebida: importar à
mão, dar entrada e depois confirmar a operação faz a SEFAZ distribuir o mesmo
XML — a nota voltava para "pronta para entrada" e o estoque podia entrar em
dobro.
"""
import logging

from django.db import transaction

from apps.inbound_nfe.models import InboundNFe, InboundNFeItem
from apps.inbound_nfe.services.matching import apply_mapping_to_item
from apps.inbound_nfe.services.suppliers import ensure_supplier_from_nfe

logger = logging.getLogger(__name__)

# Nestes o XML só completa o registro; o andamento da nota não muda.
_ENCERRADOS = (InboundNFe.STATUS_RECEIVED, InboundNFe.STATUS_CANCELLED, InboundNFe.STATUS_IGNORED)
_CABECALHO = ("number", "series", "issue_date", "supplier_cnpj", "supplier_name", "total_products", "total_invoice")
_DO_ITEM = (
    "item_number", "supplier_code", "ean", "description", "ncm", "cfop", "commercial_unit",
    "commercial_quantity", "commercial_unit_value", "taxable_unit", "taxable_quantity",
    "taxable_unit_value", "product_total", "discount", "freight", "insurance", "other_expenses",
    "ean_trib", "cest", "tax_data",
)


def aplicar_xml_completo(invoice, parsed, xml, *, origem, nsu="", provado=True, avisos=()):
    """Completa a nota com o XML, cria os itens que faltam e acerta o status."""
    ensure_supplier_from_nfe(parsed, account=invoice.account, restaurant=invoice.restaurant)
    with transaction.atomic():
        InboundNFe.all_objects.select_for_update().get(pk=invoice.pk)
        invoice.refresh_from_db()
        for campo in _CABECALHO:
            setattr(invoice, campo, getattr(parsed, campo) or getattr(invoice, campo))
        _guardar_xml(invoice, xml, origem, avisos)
        invoice.distribution_type = InboundNFe.DISTRIBUTION_FULL
        invoice.xml_status = InboundNFe.XML_STATUS_FULL_XML_AVAILABLE
        if nsu and (not invoice.nsu or invoice.nsu == "MANUAL"):
            invoice.nsu = nsu
        if provado and invoice.fiscal_status == InboundNFe.FISCAL_UNKNOWN:
            invoice.fiscal_status = InboundNFe.FISCAL_AUTHORIZED
        if parsed.items:
            _criar_itens(invoice, parsed.items)
        if invoice.status not in _ENCERRADOS:
            invoice.status = _status_pelos_vinculos(invoice)
        invoice.save()
    return invoice


def _guardar_xml(invoice, xml, origem, avisos):
    # O original fica: só um XML com protocolo substitui um que não o tinha.
    if invoice.full_xml and ("protNFe" in invoice.full_xml or "protNFe" not in xml):
        return
    invoice.full_xml = xml
    invoice.xml_source = origem
    invoice.xml_warnings = list(avisos)


def _criar_itens(invoice, itens):
    existentes = set(InboundNFeItem.all_objects.filter(invoice=invoice).values_list("item_number", flat=True))
    for parsed in itens:
        if parsed.item_number in existentes:
            continue  # o vínculo que alguém já fez não se perde
        item = InboundNFeItem.all_objects.create(
            account=invoice.account, restaurant=invoice.restaurant, branch=invoice.branch, invoice=invoice,
            **{campo: getattr(parsed, campo) for campo in _DO_ITEM},
        )
        try:
            with transaction.atomic():
                apply_mapping_to_item(item, invoice.supplier_cnpj)
        except Exception as exc:  # noqa: BLE001 — sem vínculo automático, vincula-se à mão
            logger.warning("Vínculo automático falhou para '%s': %s", item.description, exc)


def _status_pelos_vinculos(invoice):
    itens = InboundNFeItem.all_objects.filter(invoice=invoice)
    sem_vinculo = itens.filter(is_ignored=False, ingredient__isnull=True, product__isnull=True)
    if itens.exists() and not sem_vinculo.exists():
        return InboundNFe.STATUS_PENDING_RECEIPT
    return InboundNFe.STATUS_PENDING_MAPPING
