"""Os prazos da manifestação do destinatário, contados da AUTORIZAÇÃO da NF-e.

Regra geral vigente desde 01/06/2026 (Ajuste SINIEF 14/2026, NT 2020.001
v1.60): ciência em 10 dias, manifestação conclusiva em 90 (eram 180).

Os prazos menores do Anexo II do Ajuste SINIEF 07/05 são obrigação de quem
compra, não trava da SEFAZ: aqui viram AVISO ("o prazo legal é tal"). Quem
recusa evento fora do prazo é a SEFAZ, e só o prazo geral impede o envio.
"""
from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from apps.inbound_nfe.services.dados_do_xml import data_de_autorizacao

DIAS_CIENCIA = 10
DIAS_CONCLUSIVA = 90
DIAS_RETIFICACAO = 30

# (dentro do estado, interestadual). O interestadual para área incentivada
# (70 dias) não é detectável pelo XML; vale o menor, que nunca perde o prazo.
PRAZOS_OBRIGATORIOS = {
    "confirm": (20, 35),
    "not_performed": (20, 35),
    "unknown": (10, 15),
}
# Combustíveis, álcool, cigarros, bebidas alcoólicas, refrigerante e água.
NCM_OBRIGATORIOS = ("2201", "2202", "2203", "2204", "2205", "2206", "2207", "2208", "2402", "2710", "2711")
# Hipóteses estaduais: UF do destinatário → valor acima do qual é obrigatória.
VALOR_OBRIGATORIO_POR_UF = {"RJ": Decimal("100000")}


def _janela(autorizada, dias, agora):
    limite = autorizada + timedelta(days=dias)
    return {"deadline": limite, "days_left": max(0, (limite - agora).days), "expired": agora > limite}


def prazos_da_nota(invoice, agora=None):
    """As duas janelas da nota; `None` quando não há data nenhuma."""
    autorizada, estimada = data_de_autorizacao(invoice)
    if autorizada is None:
        return None
    agora = agora or timezone.now()
    return {
        "authorized_at": autorizada,
        "estimated": estimada,
        "science": _janela(autorizada, DIAS_CIENCIA, agora),
        "conclusive": _janela(autorizada, DIAS_CONCLUSIVA, agora),
    }


def prazo_vencido(invoice, qual, agora=None):
    """Vencido COM CERTEZA. Prazo estimado não impede: quem decide é a SEFAZ."""
    prazos = prazos_da_nota(invoice, agora)
    return bool(prazos and not prazos["estimated"] and prazos[qual]["expired"])


def prazo_obrigatorio(invoice, dados, setor_obrigado=False, agora=None):
    """O prazo legal menor, se a operação cai numa hipótese obrigatória."""
    if dados is None or not dados.completo:
        return None
    motivos = []
    if setor_obrigado and any(ncm.startswith(NCM_OBRIGATORIOS) for ncm in dados.ncms):
        motivos.append("produto de manifestação obrigatória para o seu ramo")
    limite_da_uf = VALOR_OBRIGATORIO_POR_UF.get(dados.uf_destinatario)
    if limite_da_uf is not None and invoice.total_invoice > limite_da_uf:
        motivos.append(f"operação acima do valor previsto em {dados.uf_destinatario}")
    autorizada, _ = data_de_autorizacao(invoice)
    if not motivos or autorizada is None:
        return None
    interestadual = int(dados.uf_emitente != dados.uf_destinatario)
    agora = agora or timezone.now()
    return {
        "reasons": motivos,
        "events": {evento: _janela(autorizada, dias[interestadual], agora)
                   for evento, dias in PRAZOS_OBRIGATORIOS.items()},
    }
