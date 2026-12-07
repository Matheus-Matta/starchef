"""O "Emitir nota" da venda do StarChef Desktop pede ao terminal que refaça (`refazer_no_terminal.py`)."""
import pytest

from apps.core.models import AuditLog
from apps.invoices.models import FiscalConfig, Invoice
from apps.orders.models import Order
from apps.orders.services import create_order

pytestmark = pytest.mark.django_db
EMITIR, REFAZER = "/api/v1/invoices/emit/", "/api/v1/invoices/desktop-redo/"


@pytest.fixture
def pedido(account, restaurant, branch, manager_user):
    account.enabled_modules = ["financeiro"]
    account.save(update_fields=["enabled_modules"])
    FiscalConfig.objects.create(
        account=account, restaurant=restaurant, branch=branch, provider="acbrlib", environment="2",
        cnpj="11.222.333/0001-81", corporate_name="Loja", series=1, crt="1",
    )
    order = create_order(restaurant=restaurant, branch=branch, order_type=Order.TYPE_COUNTER, user=manager_user)
    Order.all_objects.filter(pk=order.pk).update(fiscal_by_terminal=True)
    return order


def test_emitir_pede_ao_terminal_e_ele_lista_e_responde(api_client, pedido, restaurant):
    r = api_client.post(EMITIR, {"order": str(pedido.pk)}, format="json")
    assert r.status_code == 200, r.data
    assert (r.data["emitted"], r.data["fiscal_state"]) == (False, "requested_to_terminal")
    assert not Invoice.all_objects.filter(order=pedido).exists(), "a nuvem nunca emite a nota do terminal"

    lista = api_client.get(REFAZER, {"restaurant": str(restaurant.pk)})
    assert [p["order"] for p in lista.data["results"]] == [str(pedido.pk)]

    ok = api_client.post(REFAZER, {"order": str(pedido.pk), "resultado": "nao_refeita", "motivo": "Venda cancelada"}, format="json")
    assert ok.status_code == 200, ok.data
    assert api_client.get(REFAZER, {"restaurant": str(restaurant.pk)}).data["results"] == []
    assert AuditLog.all_objects.filter(metadata__event="desktop_invoice_redo_answered", reason="Venda cancelada").exists()
    assert api_client.post(REFAZER, {"order": str(pedido.pk), "resultado": "refeita"}, format="json").status_code == 400


def test_venda_que_nao_e_do_terminal_segue_o_caminho_de_sempre(api_client, pedido):
    Order.all_objects.filter(pk=pedido.pk).update(fiscal_by_terminal=False)
    r = api_client.post(EMITIR, {"order": str(pedido.pk)}, format="json")
    assert r.data.get("fiscal_state") != "requested_to_terminal"
    assert "refazer_nota" not in Order.all_objects.get(pk=pedido.pk).metafields
