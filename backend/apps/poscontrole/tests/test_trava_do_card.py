"""A trava do card não pode juntar relação que pode ser nula."""
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.poscontrole import smarttef_cobranca as cobranca
from apps.poscontrole.smarttef_status import aplicar


def test_a_trava_do_card_nao_junta_pedido_nem_pagamento(integracao, pedido, manager_user, smarttef, cartao):
    """O Postgres recusa FOR UPDATE com LEFT JOIN: a maquininha aprovava o cartão e o recebimento dava 500.

    O SQLite ignora a trava e escondia o defeito; por isso a conferência é no SQL.
    """
    card = cobranca.cobrar(integracao=integracao, pedido=pedido, usuario=manager_user, cliente=smarttef,
                           forma="CREDIT")
    corpo = smarttef.concluir(card.identificador)
    with CaptureQueriesContext(connection) as consultas:
        aplicar(card, corpo, cliente=smarttef)

    do_card = [c["sql"] for c in consultas if 'FROM "poscontrole_cardsmarttef"' in c["sql"]]
    assert do_card, "a consulta do card não foi capturada"
    assert not [sql for sql in do_card if "LEFT OUTER JOIN" in sql]
