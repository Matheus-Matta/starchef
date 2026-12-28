"""A lista de terminais é relida por todo caixa: o custo não pode crescer com a loja."""
import uuid

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.core.tenant import tenant_context
from apps.payments.models import PdvTerminal
from apps.payments.serializers import PdvTerminalSerializer

pytestmark = pytest.mark.django_db


def test_a_configuracao_fiscal_e_lida_uma_vez_por_loja(account, restaurant):
    restaurant.refresh_from_db()
    for _ in range(6):
        PdvTerminal.objects.create(
            account=account, restaurant=restaurant, installation_id=str(uuid.uuid4()), reported_at=timezone.now(),
            report={"restaurant_rules": restaurant.updated_at.isoformat(), "fiscal_rules": "2026-01-01T00:00:00Z"})
    terminais = list(PdvTerminal.all_objects.filter(account=account).select_related("restaurant"))
    with tenant_context(account), CaptureQueriesContext(connection) as consultas:
        dados = PdvTerminalSerializer(terminais, many=True).data
    assert {d["rules_status"] for d in dados} == {"em_dia"}
    assert len([c for c in consultas if "invoices_fiscalconfig" in c["sql"]]) == 1
