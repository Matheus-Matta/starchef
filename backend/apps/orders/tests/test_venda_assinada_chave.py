"""A chave do terminal na venda assinada: outra chave, terminal revogado, troca pelo gerente (`venda_assinada.py`)."""
# ruff: noqa: F811 — a fixture `caixa` vem do outro módulo e o pytest a injeta pelo nome do parâmetro.
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from apps.orders.tests.test_venda_assinada import TERMINAL, URL, _assinar, _eventos, _venda, caixa  # noqa: F401
from apps.payments.models import PdvTerminal


def test_outra_chave_na_mesma_instalacao_nao_vale(
    caixa, contexto_tenant, sem_caixa_obrigatorio, restaurant, produto, dinheiro
):
    assert caixa.post(URL, _assinar(_venda(restaurant, produto, dinheiro)), format="json").status_code == 201
    intrusa = _assinar(_venda(restaurant, produto, dinheiro, total="40.00", desconto="10.00"), Ed25519PrivateKey.generate())

    assert caixa.post(URL, intrusa, format="json").status_code == 403


def test_terminal_revogado_nao_assina(caixa, contexto_tenant, sem_caixa_obrigatorio, restaurant, produto, dinheiro):
    assert caixa.post(URL, _assinar(_venda(restaurant, produto, dinheiro)), format="json").status_code == 201
    PdvTerminal.all_objects.filter(installation_id=TERMINAL).update(is_active=False)

    corpo = _assinar(_venda(restaurant, produto, dinheiro, total="48.00"))

    assert caixa.post(URL, corpo, format="json").status_code == 409


def test_chave_nova_so_vale_na_venda_de_gerente(
    caixa, api_client, contexto_tenant, sem_caixa_obrigatorio, restaurant, produto, dinheiro
):
    # O cofre do Windows se perdeu: o PC gerou outra chave. O caixa não troca; o gerente, vendendo nele, troca.
    assert caixa.post(URL, _assinar(_venda(restaurant, produto, dinheiro)), format="json").status_code == 201
    nova = Ed25519PrivateKey.generate()
    api_client.credentials(HTTP_AUTHORIZATION=api_client._credentials["HTTP_AUTHORIZATION"], HTTP_X_TERMINAL_ID=TERMINAL)

    assert api_client.post(URL, _assinar(_venda(restaurant, produto, dinheiro), nova), format="json").status_code == 201

    registro = _eventos("pdv_terminal_key_registered").order_by("-created_at").first().metadata
    assert registro["anterior"] and registro["public_key"] != registro["anterior"]
    depois = _assinar(_venda(restaurant, produto, dinheiro, total="40.00", desconto="10.00"), nova)
    assert caixa.post(URL, depois, format="json").status_code == 201
