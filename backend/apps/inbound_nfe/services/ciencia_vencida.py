"""A Ciência (210210) tem 10 dias. Vencida, a SEFAZ devolve 596 para sempre.

Insistir não muda nada: o caminho é confirmar a operação (se a mercadoria
chegou) ou importar o XML do fornecedor.
"""
from apps.inbound_nfe.models import NFeManifestation
from apps.inbound_nfe.services.eventos_de_manifestacao import CSTAT_PRAZO_VENCIDO
from apps.inbound_nfe.services.prazos import DIAS_CIENCIA, prazo_vencido

MENSAGEM = (
    f"O prazo de {DIAS_CIENCIA} dias para registrar a ciência desta nota terminou. "
    "Se recebeu a mercadoria, confirme a operação; ou importe o XML do fornecedor."
)


def ciencia_vencida(invoice, registros=None):
    """Pela data de autorização ou por um 596 que a SEFAZ já devolveu.

    `registros` evita a consulta quando quem chama já carregou as tentativas.
    """
    if prazo_vencido(invoice, "science"):
        return True
    if registros is None:
        registros = NFeManifestation.all_objects.filter(invoice=invoice)
    return any(r.event_code == "210210" and r.sefaz_event_status == CSTAT_PRAZO_VENCIDO for r in registros)
