"""A NFC-e do StarChef Desktop junto da venda: um envio, uma resposta (`venda_inteira_api._nota_junto`)."""
import pytest

from apps.invoices.models import Invoice
from apps.invoices.tests.test_nota_do_desktop import montar
from apps.orders.tests.nota_da_venda import notas_do, venda

pytestmark = pytest.mark.django_db


def test_a_nota_autorizada_vai_junto_e_fica_registrada(caixa, restaurant, produto, dinheiro):
    chave, xml = montar()
    corpo = venda(restaurant, produto, dinheiro, nota_no_terminal=True, nota={"xml": xml})

    r = caixa.concluir(corpo)

    assert r.status_code == 201, r.content
    assert r.data["nota"] == {"registrada": True, "chave": chave, "status": Invoice.STATUS_ISSUED}
    nota = notas_do(corpo["id"]).get()
    assert (nota.provider, nota.access_key) == ("desktop", chave), "a nuvem não emitiu outra"


def test_a_recusa_vai_junto(caixa, restaurant, produto, dinheiro):
    corpo = venda(restaurant, produto, dinheiro, nota_no_terminal=True,
                  nota={"recusa": {"situacao": "blocked", "motivo": "Sem perfil fiscal: cenoura."}})

    r = caixa.concluir(corpo)

    assert r.status_code == 201, r.content
    assert r.data["nota"] == {"registrada": True}
    assert not notas_do(corpo["id"]).exists()


def test_nota_que_nao_confere_nao_desfaz_a_venda(caixa, restaurant, produto, dinheiro):
    _chave, xml = montar(amb="1")  # nota de produção, a loja está em homologação
    corpo = venda(restaurant, produto, dinheiro, nota_no_terminal=True, nota={"xml": xml})

    r = caixa.concluir(corpo)

    assert r.status_code == 201, r.content
    assert r.data["nota"]["registrada"] is False and r.data["nota"]["detail"]
    assert r.data["order"]["id"] == corpo["id"], "a venda ficou; o desktop manda a nota pelo /invoices/register/"


def test_sem_nota_a_resposta_e_a_de_sempre(caixa, restaurant, produto, dinheiro):
    r = caixa.concluir(venda(restaurant, produto, dinheiro))
    assert r.status_code == 201 and "nota" not in r.data
