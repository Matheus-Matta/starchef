"""O que impede a entrada de uma NF-e no estoque."""
from apps.inbound_nfe.models import InboundNFe


def exigir_nota_recebivel(invoice):
    """Chamado com a nota já travada: o estado lido aqui é o que vale."""
    if invoice.status == InboundNFe.STATUS_RECEIVED:
        raise ValueError("Esta NF-e já foi recebida e aplicada ao estoque.")
    if invoice.status == InboundNFe.STATUS_CANCELLED or invoice.fiscal_status == InboundNFe.FISCAL_CANCELLED:
        raise ValueError("Não é possível receber uma NF-e cancelada.")
    if invoice.fiscal_status == InboundNFe.FISCAL_DENIED:
        raise ValueError("Esta NF-e foi denegada pela SEFAZ e não vale como compra.")
    if invoice.fiscal_status == InboundNFe.FISCAL_UNKNOWN:
        raise ValueError(
            "Falta confirmar que esta NF-e está autorizada. Use 'Verificar Situação SEFAZ' e tente de novo.")
    if invoice.status == InboundNFe.STATUS_IGNORED:
        raise ValueError("Esta NF-e está marcada como ignorada e não pode ser recebida no estoque. "
                         "Reative a nota para prosseguir.")
