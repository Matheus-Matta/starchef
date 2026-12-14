"""As duas chaves de recibo do restaurante chegam aos terminais da loja.

Campo novo não tem trava automática na sincronização: sem este teste, o
painel da nuvem desligaria o recibo e a loja continuaria imprimindo.
"""
import pytest

from apps.synchronization.catalog import registry
from apps.synchronization.services.serialization import serialize

pytestmark = pytest.mark.django_db


def test_chaves_de_recibo_do_restaurante_vao_no_payload(restaurant):
    restaurant.auto_print_receipt = False
    restaurant.print_cancellation_receipt = True
    restaurant.save(update_fields=["auto_print_receipt", "print_cancellation_receipt"])

    payload = serialize(restaurant, registry.require("restaurant"))

    assert payload["auto_print_receipt"] is False
    assert payload["print_cancellation_receipt"] is True


def test_padroes_recibo_ligado_e_cancelamento_desligado(restaurant):
    """Recibo automático era o único comportamento; o de cancelamento é novo."""
    assert restaurant.auto_print_receipt is True
    assert restaurant.print_cancellation_receipt is False


def test_pergunta_do_danfe_vai_no_payload_e_nasce_desligada(restaurant):
    """Sem o campo no payload, ligar a pergunta na nuvem não chegaria ao PDV da loja."""
    assert restaurant.ask_print_danfe is False
    restaurant.ask_print_danfe = True
    restaurant.save(update_fields=["ask_print_danfe"])

    payload = serialize(restaurant, registry.require("restaurant"))

    assert payload["ask_print_danfe"] is True


def test_modo_de_emissao_da_nota_vai_no_payload(restaurant):
    """Sem o campo no payload, a loja seguiria emitindo no pagamento depois de
    o painel da nuvem mudar para "ao confirmar a impressão"."""
    restaurant.nfce_emission_mode = "on_print"
    restaurant.save(update_fields=["nfce_emission_mode"])

    payload = serialize(restaurant, registry.require("restaurant"))

    assert payload["nfce_emission_mode"] == "on_print"
