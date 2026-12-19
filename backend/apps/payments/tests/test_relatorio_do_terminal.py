"""O terminal conta o que está valendo nele (POST /pdv-terminals/report/) e a tela diz se as regras estão em dia."""
import base64

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import UserProfile
from apps.core.models import AuditLog
from apps.payments.models import PdvTerminal

pytestmark = pytest.mark.django_db
URL = "/api/v1/pdv-terminals/report/"
INSTALACAO = "4f1d2c3b-aaaa-4bbb-8ccc-000000000001"
CHAVE = base64.b64encode(b"k" * 32).decode()


@pytest.fixture
def caixa(account, restaurant, branch):
    """Operador de caixa no terminal (não precisa ser gerente para se reportar)."""
    from conftest import _role_for

    user = get_user_model().objects.create_user(username="caixa-rel", password="x", email="caixa-rel@test.com")
    UserProfile.objects.create(account=account, user=user, role=_role_for(account, "cashier"), restaurant=restaurant, branch=branch)
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {RefreshToken.for_user(user).access_token}", HTTP_X_TERMINAL_ID=INSTALACAO)
    return client


def _reportar(cliente, loja, **extra):
    corpo = {"app_version": "0.1.18", "communicator_version": "1.3.3", "restaurant_rules": loja.updated_at.isoformat(),
             "emission": "terminal", "pending": 2, "lan_public_key": CHAVE, "lan_address": "192.168.0.21", "lan_port": 47815, **extra}
    return cliente.post(URL, corpo, format="json")


def test_terminal_se_reporta_e_a_tela_diz_em_dia_ate_o_cadastro_mudar(caixa, restaurant, api_client):
    r = _reportar(caixa, restaurant)
    assert r.status_code == 200, r.content
    t = PdvTerminal.all_objects.get(installation_id=INSTALACAO)
    assert t.lan_public_key == CHAVE
    assert t.report["lan"] == {"address": "192.168.0.21", "port": 47815}
    assert (t.report["pending"], t.report["emission"]) == (2, "terminal")

    linha = next(x for x in api_client.get("/api/v1/pdv-terminals/").json()["results"] if x["installation_id"] == INSTALACAO)
    assert (linha["rules_status"], linha["app_version"], linha["communicator_version"]) == ("em_dia", "0.1.18", "1.3.3")

    restaurant.trade_name = "Outro nome"
    restaurant.save()
    linha = next(x for x in api_client.get("/api/v1/pdv-terminals/").json()["results"] if x["installation_id"] == INSTALACAO)
    assert linha["rules_status"] == "desatualizado" and "cadastro do restaurante" in linha["rules_message"]


def test_campo_fora_do_formato_e_ignorado_e_ip_publico_nao_vai_para_os_colegas(caixa, restaurant):
    r = _reportar(caixa, restaurant, lan_address="8.8.8.8", pending=-1, emission="talvez", lan_public_key="curta", extra="x")
    assert r.status_code == 200
    t = PdvTerminal.all_objects.get(installation_id=INSTALACAO)
    assert "lan" not in t.report and "pending" not in t.report and "emission" not in t.report and "extra" not in t.report
    assert t.lan_public_key == ""


def test_trocar_a_chave_da_rede_so_com_gerente_e_fica_na_auditoria_e_terminal_revogado_e_recusado(caixa, restaurant, api_client):
    _reportar(caixa, restaurant)
    nova = base64.b64encode(b"n" * 32).decode()
    r = _reportar(caixa, restaurant, lan_public_key=nova)
    assert r.json()["lan_key"] == "precisa_gerente", "operador de caixa não troca a chave de um terminal"
    assert PdvTerminal.all_objects.get(installation_id=INSTALACAO).lan_public_key == CHAVE
    api_client.credentials(HTTP_AUTHORIZATION=api_client._credentials["HTTP_AUTHORIZATION"], HTTP_X_TERMINAL_ID=INSTALACAO)
    assert _reportar(api_client, restaurant, lan_public_key=nova).status_code == 200
    assert PdvTerminal.all_objects.get(installation_id=INSTALACAO).lan_public_key == nova, "gerente no caixa troca"
    assert AuditLog.all_objects.filter(metadata__event="terminal_lan_key_changed").count() == 1
    PdvTerminal.all_objects.filter(installation_id=INSTALACAO).update(is_active=False)
    assert _reportar(caixa, restaurant).status_code == 403


def test_operador_de_caixa_ve_os_terminais_da_loja_com_a_chave_da_rede(caixa, restaurant):
    """O desktop baixa esta lista para reconhecer os colegas na rede local sem internet."""
    _reportar(caixa, restaurant)
    r = caixa.get("/api/v1/pdv-terminals/?is_active=true")
    assert r.status_code == 200, r.content
    linha = next(x for x in r.json()["results"] if x["installation_id"] == INSTALACAO)
    assert linha["lan_public_key"] == CHAVE and linha["report"]["lan"]["port"] == 47815


def test_sem_identificacao_do_terminal_e_recusado(api_client):
    assert api_client.post(URL, {}, format="json").status_code == 400


def test_administrador_sem_loja_no_perfil_registra_a_loja_que_o_caixa_opera(admin_client, restaurant, account):
    from apps.accounts.models import UserProfile
    from apps.restaurants.models import Restaurant

    UserProfile.objects.filter(user__username="admin-tenant").update(restaurant=None, branch=None)
    outra = Restaurant.objects.create(account=account, trade_name="Outra loja")
    admin_client.credentials(HTTP_AUTHORIZATION=admin_client._credentials["HTTP_AUTHORIZATION"], HTTP_X_TERMINAL_ID=INSTALACAO)
    assert _reportar(admin_client, restaurant, restaurant=str(outra.pk)).status_code == 200
    assert str(PdvTerminal.all_objects.get(installation_id=INSTALACAO).restaurant_id) == str(outra.pk)


def test_operador_nao_registra_o_terminal_em_loja_que_nao_e_a_dele(caixa, restaurant, account):
    from apps.restaurants.models import Restaurant

    outra = Restaurant.objects.create(account=account, trade_name="Outra loja")
    _reportar(caixa, restaurant, restaurant=str(outra.pk))
    assert str(PdvTerminal.all_objects.get(installation_id=INSTALACAO).restaurant_id) == str(restaurant.pk)


def test_loja_que_nao_e_id_valido_nao_derruba_o_relatorio(caixa, restaurant):
    r = _reportar(caixa, restaurant, restaurant="nao-e-uuid")
    assert r.status_code == 200
    assert str(PdvTerminal.all_objects.get(installation_id=INSTALACAO).restaurant_id) == str(restaurant.pk)
