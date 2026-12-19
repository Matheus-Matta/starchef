"""Lançamento repassado por outro caixa da loja (fechamento sem internet do StarChef Desktop, Entrega 7)."""
import base64
import json
import uuid

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from django.contrib.auth import get_user_model

from apps.accounts.models import UserProfile
from apps.core.models import AuditLog
from apps.orders.models_command_item import CommandItem
from apps.payments.models import PdvTerminal
from apps.restaurants.models import Command

pytestmark = pytest.mark.django_db
ORIGEM = "8b0c5a3e-0f5d-4d8e-9a51-6f0e2b7c1d01"


@pytest.fixture
def comanda(account, restaurant, branch):
    return Command.objects.create(account=account, restaurant=restaurant, branch=branch, number=150)


@pytest.fixture
def pdv01(account, restaurant, branch):
    """O caixa de origem (desligado agora) e o operador que lançou nele."""
    from conftest import _role_for

    chave = Ed25519PrivateKey.generate()
    publica = base64.b64encode(chave.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode()
    PdvTerminal.all_objects.create(account=account, restaurant=restaurant, installation_id=ORIGEM, name="PDV 01", lan_public_key=publica)
    garcom = get_user_model().objects.create_user(username="garcom-01", password="x", email="g01@test.com")
    UserProfile.objects.create(account=account, user=garcom, role=_role_for(account, "cashier"), restaurant=restaurant, branch=branch)
    return chave, garcom


def evento(chave, comanda, produto, item_id, operador, qty=1000, **muda):
    """O evento da rede da loja como o desktop assina (`signObject`: "starchef-lan-v1\\n" + JSON canônico)."""
    e = {"origin": ORIGEM, "seq": 7, "rev": 7, "type": "items", "command": str(comanda.pk), "item": item_id,
         "payload": {"id": item_id, "productId": str(produto.pk), "description": "Prato", "unit": "UN", "qtyMilli": qty, "unitCents": 800,
                     "note": "", "options": None, "operator": str(operador.pk)}, "state": "local", "at": "2026-12-19T12:00:00.000Z"}
    texto = b"starchef-lan-v1\n" + json.dumps(e, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    return {**e, **muda, "sig": base64.b64encode(chave.sign(texto)).decode()}


def _repassar(api_client, comanda, produto, item_id, ev, qty="1.000"):
    return api_client.post(f"/api/v1/commands/{comanda.pk}/items/",
                           {"product": str(produto.pk), "quantity": qty, "id": item_id, "origem": {"terminal": ORIGEM, "evento": ev}}, format="json")


def test_repasse_assinado_grava_com_o_autor_original_e_a_origem_depois_nao_duplica(api_client, contexto_tenant, comanda, produto, pdv01):
    chave, garcom = pdv01
    item_id = str(uuid.uuid4())
    r = _repassar(api_client, comanda, produto, item_id, evento(chave, comanda, produto, item_id, garcom))
    assert r.status_code == 201, r.content
    item = CommandItem.all_objects.get(pk=item_id)
    assert item.launched_by_id == garcom.pk, "o autor é quem lançou no PDV 01, não quem repassou"
    log = AuditLog.all_objects.get(metadata__event="command_item_relayed")
    assert log.metadata["origem"] == ORIGEM

    # o PDV 01 volta e manda o dele: o mesmo item, sem duplicar
    volta = api_client.post(f"/api/v1/commands/{comanda.pk}/items/", {"product": str(produto.pk), "quantity": "1.000", "id": item_id}, format="json")
    assert volta.status_code in (200, 201) and volta.json()["id"] == item_id
    assert CommandItem.all_objects.filter(command=comanda).count() == 1


@pytest.mark.parametrize("muda, motivo", [
    ({"payload": {"qtyMilli": 5000}}, "assinatura"),
    ({}, "não é deste lançamento"),
])
def test_repasse_mexido_ou_de_outro_lancamento_e_recusado(api_client, contexto_tenant, comanda, produto, pdv01, muda, motivo):
    chave, garcom = pdv01
    item_id = str(uuid.uuid4())
    ev = evento(chave, comanda, produto, item_id, garcom)
    if muda:
        ev = {**ev, "payload": {**ev["payload"], **muda["payload"]}}  # mexido depois de assinado
        r = _repassar(api_client, comanda, produto, item_id, ev)
    else:
        r = _repassar(api_client, comanda, produto, item_id, ev, qty="3.000")  # quantidade diferente da assinada
    assert r.status_code == 400 and motivo in str(r.json()), r.content
    assert not CommandItem.all_objects.filter(pk=item_id).exists()


def test_origem_revogada_ou_sem_chave_da_rede_e_recusada(api_client, contexto_tenant, comanda, produto, pdv01):
    chave, garcom = pdv01
    PdvTerminal.all_objects.filter(installation_id=ORIGEM).update(is_active=False)
    item_id = str(uuid.uuid4())
    r = _repassar(api_client, comanda, produto, item_id, evento(chave, comanda, produto, item_id, garcom))
    assert r.status_code == 400 and "não está ativo" in str(r.json()), r.json()


def test_origem_excluida_e_recusada(api_client, contexto_tenant, comanda, produto, pdv01):
    from django.utils import timezone

    chave, garcom = pdv01
    PdvTerminal.all_objects.filter(installation_id=ORIGEM).update(deleted_at=timezone.now())
    item_id = str(uuid.uuid4())
    r = _repassar(api_client, comanda, produto, item_id, evento(chave, comanda, produto, item_id, garcom))
    assert r.status_code == 400 and "não está ativo" in str(r.json())


def test_operador_em_formato_estranho_nao_derruba_o_repasse(api_client, contexto_tenant, comanda, produto, pdv01):
    chave, garcom = pdv01
    item_id = str(uuid.uuid4())
    ev = evento(chave, comanda, produto, item_id, garcom)
    e = {k: v for k, v in ev.items() if k != "sig"}
    e["payload"] = {**e["payload"], "operator": "nao-e-id"}
    texto = b"starchef-lan-v1\n" + json.dumps(e, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    r = _repassar(api_client, comanda, produto, item_id, {**e, "sig": base64.b64encode(chave.sign(texto)).decode()})
    assert r.status_code == 201, r.content
