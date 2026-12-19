"""O A1 entregue ao StarChef Desktop: só a gerente (ou acima) da loja, com auditoria e sem cópia repetida."""
import base64
import hashlib

import pytest
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import UserProfile
from apps.core.models import AuditLog
from apps.invoices.models import FiscalConfig
from apps.payments.terminals import resolve_terminal
from apps.restaurants.models import Branch, Restaurant

pytestmark = pytest.mark.django_db
PFX = b"\x30\x82\x01\x02conteudo-do-a1-de-teste"
TERMINAL = "8b0c5a3e-0f5d-4d8e-9a51-6f0e2b7c1d11"


@pytest.fixture
def config(account, restaurant, branch):
    account.enabled_modules = ["financeiro"]
    account.save(update_fields=["enabled_modules"])
    c = FiscalConfig.objects.create(
        account=account, restaurant=restaurant, branch=branch, provider="acbrlib", environment="2",
        cnpj="11.222.333/0001-81", corporate_name="Loja", series=1, crt="3", csc_id="000001", csc_token="CSC",
        certificate_password="senha-do-a1",
    )
    c.certificate_file.save("a1.pfx", ContentFile(PFX), save=True)
    return c


def url(config, tenho=None):
    return f"/api/v1/fiscal/config/{config.pk}/desktop-certificate/" + (f"?tenho={tenho}" if tenho else "")


def _entregas():
    return AuditLog.all_objects.filter(metadata__event="desktop_certificate_delivered")


def _cliente(account, restaurant, branch, papel, nome):
    from conftest import _role_for

    user = get_user_model().objects.create_user(username=nome, password="x", email=f"{nome}@test.com")
    UserProfile.objects.create(account=account, user=user, role=_role_for(account, papel), restaurant=restaurant, branch=branch)
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {RefreshToken.for_user(user).access_token}", HTTP_X_TERMINAL_ID=TERMINAL)
    return client


def test_gerente_da_loja_recebe_o_a1_e_a_senha_e_fica_na_auditoria(api_client, config):
    r = api_client.get(url(config), HTTP_X_TERMINAL_ID=TERMINAL)

    assert r.status_code == 200, r.content
    corpo = r.json()
    assert base64.b64decode(corpo["pfx_base64"]) == PFX
    assert (corpo["senha"], corpo["mudou"], corpo["sha256"]) == ("senha-do-a1", True, hashlib.sha256(PFX).hexdigest())
    assert r["Cache-Control"] == "no-store", "o A1 e a senha não ficam em cache"
    entrega = _entregas().get()
    assert entrega.metadata["terminal"] == TERMINAL
    # A API comum continua sem devolver a senha nem o arquivo.
    comum = api_client.get(f"/api/v1/fiscal/config/{config.pk}/").json()
    assert "certificate_password" not in comum and "pfx_base64" not in comum


def test_o_caixa_que_ja_tem_o_mesmo_a1_nao_recebe_outra_copia(api_client, config):
    r = api_client.get(url(config, tenho=hashlib.sha256(PFX).hexdigest()))

    assert r.status_code == 200
    assert r.json()["mudou"] is False
    assert "pfx_base64" not in r.json() and "senha" not in r.json()
    assert not _entregas().exists()


def test_a1_trocado_no_cadastro_chega_ao_caixa_que_tinha_o_antigo(api_client, config):
    antigo = hashlib.sha256(PFX).hexdigest()
    config.certificate_file.save("novo.pfx", ContentFile(PFX + b"-renovado"), save=True)

    corpo = api_client.get(url(config, tenho=antigo)).json()

    assert corpo["mudou"] is True and base64.b64decode(corpo["pfx_base64"]) == PFX + b"-renovado"


def test_operador_de_caixa_da_loja_nao_exporta_o_a1(account, restaurant, branch, config):
    r = _cliente(account, restaurant, branch, "cashier", "caixa").get(url(config))

    assert r.status_code == 403
    assert not _entregas().exists()


def test_gerente_de_outra_loja_da_conta_nao_ve_a_configuracao(account, config):
    outra = Restaurant.objects.create(account=account, legal_name="Outra LTDA", trade_name="Outra", cnpj="11222333000262")
    filial = Branch.all_objects.filter(restaurant=outra).first() or Branch.objects.create(account=account, restaurant=outra, name="Filial 2")

    assert _cliente(account, outra, filial, "manager", "gerente-outra").get(url(config)).status_code == 404


def test_terminal_revogado_nao_recebe(api_client, account, restaurant, config):
    from django.utils import timezone

    terminal = resolve_terminal(account=account, installation_id=TERMINAL, restaurant=restaurant)
    terminal.revoked_at = timezone.now()
    terminal.save(update_fields=["revoked_at"])

    assert api_client.get(url(config), HTTP_X_TERMINAL_ID=TERMINAL).status_code == 403
    assert not _entregas().exists()


def test_sem_a1_cadastrado_diz_que_nao_ha(api_client, config):
    FiscalConfig.all_objects.filter(pk=config.pk).update(certificate_file="", certificate_ref="")

    assert api_client.get(url(config)).json() == {"configurado": False}


def test_sem_login_nao_recebe(config):
    assert APIClient().get(url(config)).status_code == 401


def _abrir(privada, envelope):
    """O que o comunicador do caixa faz (app/envelope.py do app-fiscal-acbr)."""
    import json

    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PublicKey
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF

    efemera, nossa = base64.b64decode(envelope["efemera"]), privada.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    chave = HKDF(algorithm=hashes.SHA256(), length=32, salt=efemera + nossa, info=b"starchef-a1-envelope-v1").derive(
        privada.exchange(X25519PublicKey.from_public_bytes(efemera)))
    aad = json.dumps(envelope["meta"], sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    return json.loads(AESGCM(chave).decrypt(base64.b64decode(envelope["nonce"]), base64.b64decode(envelope["dados"]), aad))


def test_com_a_chave_do_comunicador_o_a1_volta_cifrado_so_para_ele_e_assinado(api_client, config, settings):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
    from urllib.parse import quote

    from apps.invoices.envelope_do_certificado import canonico

    starchef = Ed25519PrivateKey.generate()
    settings.STARCHEF_A1_ENVELOPE_KEY = starchef.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                                serialization.NoEncryption()).decode()
    privada = X25519PrivateKey.generate()
    publica = base64.b64encode(privada.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode()
    r = api_client.get(url(config) + f"?chave={quote(publica)}", HTTP_X_TERMINAL_ID=TERMINAL)

    assert r.status_code == 200, r.content
    corpo = r.json()
    assert "pfx_base64" not in corpo and "senha" not in corpo, "aberto, nada do A1 passa pelo PDV"
    envelope = corpo["envelope"]
    assert envelope["meta"]["cnpj"] == "11222333000181" and envelope["meta"]["terminal"] == TERMINAL
    assert envelope["meta"]["config"] == str(config.pk)
    # o comunicador confere a assinatura do StarChef sobre o envelope inteiro
    assinado = {k: v for k, v in envelope.items() if k != "assinatura"}
    starchef.public_key().verify(base64.b64decode(envelope["assinatura"]), b"starchef-a1-envelope-assinatura-v1\n" + canonico(assinado))
    claro = _abrir(privada, envelope)
    assert base64.b64decode(claro["pfx_base64"]) == PFX and claro["senha"] == "senha-do-a1"
    assert _entregas().get().metadata["cifrado"] is True
    assert r["Cache-Control"] == "no-store"

    # outra chave não abre; chave que não é X25519 é recusada
    from cryptography.exceptions import InvalidTag

    with pytest.raises(InvalidTag):
        _abrir(X25519PrivateKey.generate(), envelope)
    assert api_client.get(url(config) + "?chave=nao-e-chave", HTTP_X_TERMINAL_ID=TERMINAL).status_code == 400


def test_sem_a_chave_do_starchef_no_servidor_o_a1_vai_como_antes(api_client, config, settings):
    """Envelope só sai assinado: o comunicador nunca recebe um sem assinatura."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
    from urllib.parse import quote

    settings.STARCHEF_A1_ENVELOPE_KEY = ""
    publica = base64.b64encode(X25519PrivateKey.generate().public_key().public_bytes(serialization.Encoding.Raw,
                                                                                     serialization.PublicFormat.Raw)).decode()
    corpo = api_client.get(url(config) + f"?chave={quote(publica)}", HTTP_X_TERMINAL_ID=TERMINAL).json()
    assert "envelope" not in corpo and base64.b64decode(corpo["pfx_base64"]) == PFX
