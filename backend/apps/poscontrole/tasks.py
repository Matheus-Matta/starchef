"""As rodadas agendadas (`CELERY_BEAT_SCHEDULE`): vendas, catálogo e maquininha.

Uma integração com problema (senha trocada, POS fora do ar) não pode parar as
outras: cada uma roda no próprio `try`, e o erro fica gravado nela.
"""
import logging

from celery import shared_task
from celery.exceptions import SoftTimeLimitExceeded

from apps.poscontrole.busca import buscar_vendas, integracoes_ativas
from apps.poscontrole.catalogo import enviar_catalogo
from apps.poscontrole.cliente import PosControleErro
from apps.poscontrole.venda_formato import VendaInvalida

logger = logging.getLogger(__name__)


def _uma_por_vez(integracoes, executar, o_que):
    for integracao in integracoes:
        try:
            executar(integracao)
        except SoftTimeLimitExceeded:
            raise  # o tempo é da rodada inteira
        except (PosControleErro, VendaInvalida) as falha:
            logger.warning("POS Controle %s: %s falhou: %s", integracao.pk, o_que, falha)
        except Exception:  # defeito inesperado numa loja: com o rastro no log, e as outras seguem
            logger.exception("POS Controle %s: %s parou com erro inesperado", integracao.pk, o_que)


@shared_task(name="poscontrole.buscar_vendas", soft_time_limit=300, time_limit=360)
def buscar_vendas_de_todas():
    _uma_por_vez(integracoes_ativas(buscar_vendas=True), buscar_vendas, "busca de vendas")


@shared_task(name="poscontrole.enviar_catalogos", soft_time_limit=600, time_limit=660)
def enviar_catalogos():
    _uma_por_vez(integracoes_ativas(), enviar_catalogo, "envio do catálogo")


@shared_task(name="poscontrole.smarttef_consultar", soft_time_limit=300, time_limit=360)
def consultar_cards_da_maquininha():
    """Reserva do webhook: o aviso que não chegou (servidor fora do ar, rede)
    não deixa a cobrança paga sem recebimento. Só os cards ainda em andamento
    e de até 24h — passado isso o cliente já foi embora e alguém olhou."""
    from datetime import timedelta

    from django.utils import timezone

    from apps.poscontrole.models import CardSmartTef
    from apps.poscontrole.models_smarttef import EM_ANDAMENTO
    from apps.poscontrole.smarttef_cliente import SmartTefErro
    from apps.poscontrole.smarttef_status import aplicar

    pendentes = CardSmartTef.all_objects.filter(
        deleted_at__isnull=True, status__in=EM_ANDAMENTO,
        created_at__gte=timezone.now() - timedelta(hours=24)).select_related("integracao")
    fora_do_ar = set()
    for card in pendentes:
        if card.integracao_id in fora_do_ar:
            continue
        try:
            aplicar(card)
        except SoftTimeLimitExceeded:
            raise
        except SmartTefErro as falha:
            if falha.http is None:
                # Sem resposta: cada card desta loja esperaria os mesmos 20s, e a rodada acabaria nela.
                fora_do_ar.add(card.integracao_id)
            logger.warning("Smart TEF %s: consulta do card %s falhou: %s", card.integracao_id, card.pk, falha)
        except Exception:  # um card estranho não deixa as outras cobranças sem recebimento
            logger.exception("Smart TEF %s: card %s parou com erro inesperado", card.integracao_id, card.pk)
