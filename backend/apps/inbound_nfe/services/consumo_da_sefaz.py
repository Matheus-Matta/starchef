"""Não estourar o limite da SEFAZ: 20 consultas pontuais por hora por CNPJ, e
silêncio pelo tempo exigido depois de um 656 (consumo indevido).

O castigo é do CNPJ inteiro: insistir numa nota bloqueia também a
sincronização por NSU. Por isso o 656 da busca por chave grava no mesmo
`DFeSyncState` que a sincronização consulta.
"""
from datetime import timedelta

from django.core.cache import cache
from django.utils import timezone

from apps.inbound_nfe.models import DFeSyncState

CONSULTAS_POR_HORA = 20
MINUTOS_APOS_656 = 65


class ConsultaSuspensa(RuntimeError):
    """A SEFAZ não deve ser consultada agora."""


def _estados(account, restaurant_id):
    return DFeSyncState.all_objects.filter(account=account, restaurant_id=restaurant_id)


def exigir_consulta_liberada(account, restaurant_id, cnpj):
    """Conta esta consulta pontual; levanta `ConsultaSuspensa` se não puder."""
    bloqueio = _estados(account, restaurant_id).filter(
        last_cstat="656", next_allowed_at__gt=timezone.now()).first()
    if bloqueio:
        hora = timezone.localtime(bloqueio.next_allowed_at).strftime("%H:%M")
        raise ConsultaSuspensa(f"A SEFAZ suspendeu as consultas deste CNPJ (656). Tente depois das {hora}.")
    chave = f"dfe:pontual:{cnpj}:{timezone.now():%Y%m%d%H}"
    cache.add(chave, 0, timeout=3600)
    if cache.incr(chave) > CONSULTAS_POR_HORA:
        raise ConsultaSuspensa(
            f"Limite de {CONSULTAS_POR_HORA} consultas por hora deste CNPJ atingido. Tente na próxima hora.")


def registrar_656(account, restaurant_id, resposta):
    base = resposta.dh_resp or timezone.now()
    for estado in _estados(account, restaurant_id):
        estado.last_cstat, estado.last_reason = "656", resposta.reason or ""
        estado.next_allowed_at = base + timedelta(minutes=MINUTOS_APOS_656)
        estado.save(update_fields=["last_cstat", "last_reason", "next_allowed_at"])
