# Os fixtures vêm importados; o ruff lê o parâmetro como redefinição.
# ruff: noqa: F811
"""As opções de IBS/CBS da loja: prontas no padrão, e cada mudança chega à nota."""
import json
from decimal import Decimal
from types import SimpleNamespace

import pytest

from apps.invoices import ibs_cbs, ibs_cbs_vigencia
from apps.invoices.ibs_cbs_opcoes import opcoes, padrao
from apps.invoices.models import FiscalConfig, Invoice
from apps.invoices.tests.test_acbrlib_provider import ambiente  # noqa: F401
from apps.invoices.tests.test_ibs_cbs_2027 import INTEGRAL, emitir  # noqa: F401

pytestmark = pytest.mark.django_db

JANEIRO, MARCO = "2027-01-04T15:00:00", "2027-03-05T15:00:00"


@pytest.fixture
def gravar(api_client, ambiente, account):
    account.enabled_modules = ["financeiro"]
    account.save(update_fields=["enabled_modules"])

    def _gravar(valor, **kwargs):
        return api_client.patch(f"/api/v1/fiscal/config/{ambiente.config.pk}/", {"ibs_cbs_opcoes": valor},
                                **{"format": "json", **kwargs})
    return _gravar


def test_loja_que_nunca_mexeu_ja_recebe_tudo_preenchido(gravar, ambiente):
    lido = gravar({}).json()["ibs_cbs_opcoes"]

    assert lido["aliquotas"]["2027"] == {"ibs_uf": "0.05", "ibs_mun": "0.05", "cbs": "10.40"}
    assert (lido["cobranca_desde"], lido["codigo_padrao"]) == ("2027-03-01", "integral")


def test_salvar_a_tela_sem_mudar_nada_nao_congela_o_padrao(gravar, ambiente, monkeypatch):
    """A tela devolve o conjunto inteiro; a alíquota nova do sistema ainda precisa chegar."""
    lido = gravar({}).json()["ibs_cbs_opcoes"]
    lido["aliquotas"]["2027"]["cbs"] = "10,4"  # como o usuário digita
    assert gravar(lido).status_code == 200
    ambiente.config.refresh_from_db()
    assert ambiente.config.ibs_cbs_opcoes == {}

    monkeypatch.setitem(ibs_cbs.ALIQUOTAS, 2028, ibs_cbs.ALIQUOTAS[2027])
    assert "2028" in opcoes(ambiente.config)["aliquotas"]


def test_grava_so_a_diferenca_inclusive_junto_do_certificado(gravar, ambiente):
    resp = gravar(json.dumps({**padrao(), "cobranca_desde": "2027-06-01"}), format="multipart")

    assert resp.status_code == 200, resp.content
    ambiente.config.refresh_from_db()
    assert ambiente.config.ibs_cbs_opcoes == {"cobranca_desde": "2027-06-01"}


@pytest.mark.parametrize("errado", [
    {"aliquotas": {"2027": {"cbs": "abc", "ibs_uf": "0", "ibs_mun": "0"}}},
    {"aliquotas": {"2027": {"cbs": "101", "ibs_uf": "0", "ibs_mun": "0"}}},
    {"aliquotas": {"2027": {"cbs": "NaN", "ibs_uf": "0", "ibs_mun": "0"}}},
    {"aliquotas": {"2027": {"cbs": "10.4"}}},
    {"aliquotas": {"1999": {"cbs": "1", "ibs_uf": "0", "ibs_mun": "0"}}},
    {"cobranca_desde": "31/02/2027"}, {"apos_cobranca": "tanto faz"}, {"base_sem_tributos": "sim"}, {"xpto": 1},
])
def test_valor_impossivel_e_recusado(gravar, ambiente, errado):
    assert gravar(errado).status_code == 400
    ambiente.config.refresh_from_db()
    assert ambiente.config.ibs_cbs_opcoes == {}


def test_a_aliquota_da_loja_vale_na_nota(emitir):
    minha = {"aliquotas": {"2027": {"cbs": "9.0", "ibs_uf": "0.05", "ibs_mun": "0.05"}}}
    _, ini = emitir(JANEIRO, opcoes=minha, **INTEGRAL)

    assert ini["gCBS001"]["pCBS"] == "9.0000"


def test_novo_adiamento_se_resolve_mudando_a_data(emitir):
    nota, ini = emitir(MARCO, opcoes={"cobranca_desde": "2027-06-01"}, **INTEGRAL)

    assert nota.status == Invoice.STATUS_ISSUED and ini["gCBS001"]["pCBS"] == "10.4000"


def test_depois_da_cobranca_a_loja_pode_emitir_sem_o_grupo(emitir):
    nota, ini = emitir(MARCO, opcoes={"apos_cobranca": "sem_grupo"}, **INTEGRAL)

    assert nota.status == Invoice.STATUS_ISSUED and not ini.has_section("IBSCBS001")


def test_simples_pode_ligar_o_envio(emitir):
    _, ini = emitir(JANEIRO, crt="1", opcoes={"enviar_no_simples": True}, **INTEGRAL)

    assert ini.has_section("gCBS001")


@pytest.mark.parametrize("escolha, classe", [(None, "000001"), ("restaurante", "200047")])
def test_perfil_em_branco_leva_o_codigo_padrao(emitir, escolha, classe):
    nota, ini = emitir(JANEIRO, opcoes={"codigo_padrao": escolha} if escolha else {})

    assert ini["IBSCBS001"]["cClassTrib"] == classe
    assert not nota.fiscal_payload.get("fiscal_profile_issues")


@pytest.mark.parametrize("na_base, taxa, sai", [(True, "10.00", "0"), (False, "10.00", "10.00"), (False, "15.01", "0")])
def test_taxa_de_servico_sai_da_base_so_ate_15_por_cento(na_base, taxa, sai):
    """LC 214/2025, art. 274: consumo de R$ 100, taxa de R$ 15,01 volta inteira."""
    nota = SimpleNamespace(order=SimpleNamespace(service_fee=Decimal(taxa)), products_total=Decimal("100.00"))
    loja = FiscalConfig(ibs_cbs_opcoes={"taxa_servico_na_base": na_base})

    assert ibs_cbs_vigencia.gorjeta_fora_da_base(nota, loja, Decimal(taxa)) == Decimal(sai)


def test_taxa_de_servico_fora_da_base_chega_ao_ini(emitir, ambiente):
    ambiente.pedido.service_fee = Decimal("2.50")
    ambiente.pedido.total = Decimal("27.50")
    ambiente.pedido.save(update_fields=["service_fee", "total"])

    _, ini = emitir(JANEIRO, pago="27.50", opcoes={"taxa_servico_na_base": False}, **INTEGRAL)

    assert (ini["Total"]["vNF"], ini["gIBSCBS001"]["vBC"]) == ("27.50", "25.00")
