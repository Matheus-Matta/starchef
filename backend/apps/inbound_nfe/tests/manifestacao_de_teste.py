"""Apoio dos testes de manifestação: a resposta da SEFAZ e os atalhos da API."""
import datetime
from unittest.mock import MagicMock

from django.utils import timezone


def resposta(cstat, motivo="motivo da SEFAZ"):
    r = MagicMock(batch_cstat="128", batch_reason="Lote processado", event_cstat=cstat, event_reason=motivo,
                  protocol="891260000000001", raw_xml="<ret/>", request_xml="<req/>",
                  registered_at=timezone.now())
    r.is_success = cstat in ("135", "136", "573")
    return r


def ha(dias):
    return timezone.now() - datetime.timedelta(days=dias)


def manifestar(client, nf, **corpo):
    return client.post(f"/api/v1/inbound-nfe/{nf.pk}/manifest/", corpo, format="json")


def erro(resp):
    return resp.json()["error"]
