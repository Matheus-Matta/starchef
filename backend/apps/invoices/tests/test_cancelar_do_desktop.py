"""Cancelar daqui (web, outro PDV) a NFC-e que o StarChef Desktop emitiu (`cancelar_do_desktop.py`)."""
from unittest import mock

import pytest

from apps.invoices.models import FiscalConfig, Invoice
from apps.invoices.tests.test_nota_do_desktop import enviar, montar, pedido  # noqa: F401 — `pedido` é fixture

pytestmark = pytest.mark.django_db


def _cancelada(invoice, _reason):
    invoice.status = Invoice.STATUS_CANCELLED
    return invoice


def test_com_acbr_na_nuvem_a_nota_do_desktop_e_cancelada_daqui(api_client, pedido):  # noqa: F811
    chave, xml = montar()
    assert enviar(api_client, pedido, xml).status_code == 201
    FiscalConfig.all_objects.update(provider=FiscalConfig.PROVIDER_ACBRLIB)
    nota = Invoice.all_objects.get(order=pedido)
    with mock.patch("apps.invoices.acbrlib.provider.AcbrLibProvider.cancel", side_effect=_cancelada) as cancelar:
        r = api_client.post(f"/api/v1/invoices/{nota.pk}/cancel/", {"reason": "cliente desistiu da compra"}, format="json")
    assert r.status_code == 200, r.data
    assert cancelar.call_count == 1
    nota.refresh_from_db()
    assert (nota.status, nota.access_key, nota.provider) == (Invoice.STATUS_CANCELLED, chave, "desktop")


def test_com_outro_emissor_continua_no_terminal(api_client, pedido):  # noqa: F811
    assert enviar(api_client, pedido, montar()[1]).status_code == 201
    FiscalConfig.all_objects.update(provider=FiscalConfig.PROVIDER_FOCUS_NFE)
    nota = Invoice.all_objects.get(order=pedido)
    r = api_client.post(f"/api/v1/invoices/{nota.pk}/cancel/", {"reason": "cliente desistiu da compra"}, format="json")
    assert r.status_code in (400, 409) and "terminal que a emitiu" in str(r.data)
    nota.refresh_from_db()
    assert nota.status == Invoice.STATUS_ISSUED
