"""A nota de entrada acha o certificado onde a emissão acha.

Defeito que estes testes impedem: a tela "Notas Fiscais de Entrada" dizia
"Certificado A1 Não Configurado" numa loja que emitia NFC-e normalmente. A
emissão procura a configuração ativa e não apagada da filial do restaurante;
a nota de entrada pegava a PRIMEIRA linha com aquele `restaurant_id`, apagada
ou não, sem ordem — e às vezes era a velha, sem certificado.
"""
import uuid

import pytest
from django.utils import timezone

from apps.inbound_nfe.services.config_fiscal import config_fiscal_da_unidade
from apps.invoices.models import FiscalConfig
from apps.restaurants.models import Branch, Restaurant


def _config(account, restaurant, branch, **campos):
    return FiscalConfig.objects.create(account=account, restaurant=restaurant, branch=branch, **campos)


def _errada(account, restaurant, branch, **campos):
    """A config que a busca antiga pegava: criada por ÚLTIMO e com o menor id,
    para ser a "primeira" tanto por data quanto por chave — sem depender de sorte."""
    return _config(account, restaurant, branch, id=uuid.UUID(int=1), **campos)


@pytest.mark.django_db
def test_config_apagada_sem_certificado_nao_esconde_a_que_tem(account, restaurant, branch):
    certa = _config(account, restaurant, branch, certificate_ref="/certs/loja.pfx")
    _errada(account, restaurant, branch, deleted_at=timezone.now())

    assert config_fiscal_da_unidade(account, restaurant.id) == certa


@pytest.mark.django_db
def test_config_ligada_so_pela_filial_e_encontrada(account, restaurant, branch):
    """A emissão resolve por `branch__restaurant`; a entrada só por `restaurant`,
    que fica desatualizado quando a filial muda de restaurante."""
    antigo = Restaurant.objects.create(account=account, legal_name="Antigo LTDA", trade_name="Antigo")
    certa = _config(account, antigo, branch, certificate_ref="/certs/loja.pfx")

    assert config_fiscal_da_unidade(account, restaurant.id) == certa


@pytest.mark.django_db
def test_prefere_a_config_com_certificado_entre_as_filiais(account, restaurant, branch):
    outra_filial = Branch.objects.create(account=account, restaurant=restaurant, name="Delivery")
    certa = _config(account, restaurant, outra_filial, certificate_ref="/certs/loja.pfx")
    _errada(account, restaurant, branch)

    assert config_fiscal_da_unidade(account, restaurant.id) == certa


@pytest.mark.django_db
def test_tela_de_entrada_ve_o_certificado(admin_client, account, restaurant, branch):
    _config(account, restaurant, branch, certificate_ref="/certs/loja.pfx")
    _errada(account, restaurant, branch, deleted_at=timezone.now())

    resposta = admin_client.get("/api/v1/inbound-nfe/sync/", {"restaurant": str(restaurant.id)})

    assert resposta.status_code == 200
    assert resposta.json()["has_certificate"] is True


@pytest.mark.django_db
def test_loja_sincronizada_nao_pede_certificado(settings, admin_client, account, restaurant, branch):
    """Na loja o A1 é emprestado da nuvem para emitir e não fica gravado aqui;
    quem consulta a SEFAZ é a nuvem. Pedir certificado na loja é aviso falso."""
    settings.SYNC_ENABLED = True
    settings.SYNC_NODE_TYPE = "local"
    _config(account, restaurant, branch)

    resposta = admin_client.get("/api/v1/inbound-nfe/sync/", {"restaurant": str(restaurant.id)})

    assert resposta.status_code == 200
    assert resposta.json()["status"] == "sefaz_na_nuvem"
    assert resposta.json()["has_certificate"] is None
