# O fixture `ambiente` vem importado do teste do provedor; o pytest o injeta
# pelo nome do parâmetro, e o ruff lê isso como redefinição.
# ruff: noqa: F811
"""A virada de 2027 do IBS/CBS: alíquota, regime, base e o início da cobrança.

Tudo é conferido no INI da nota emitida, em datas de verdade: foi no caminho
inteiro (e não na conta) que apareceu a virada do ano três horas adiantada.
"""
import datetime
from decimal import Decimal

import pytest

from apps.invoices import ibs_cbs, ibs_cbs_vigencia
from apps.invoices.models import FiscalProfile, Invoice
from apps.invoices.tests.test_acbrlib_provider import Comunicador, ambiente  # noqa: F401
from apps.invoices.tests.test_acbrlib_rejeicoes_comuns import _emitir_com, _pagar
from apps.invoices.tests.test_ibs_cbs import _ler

pytestmark = pytest.mark.django_db

#: O prato preparado na casa: LC 214/2025, art. 275 (redução de 40%).
PRATO = {"ibs_cbs_cst": "200", "ibs_cbs_cclass_trib": "200047", "ibs_cbs_reducao": 40}
INTEGRAL = {"ibs_cbs_cst": "000", "ibs_cbs_cclass_trib": "000001"}


@pytest.fixture
def emitir(ambiente, monkeypatch):
    """Emite a venda de R$ 25,00 no instante dado (UTC, como o servidor grava)."""
    def _emitir(quando, *, crt="3", opcoes=None, pago="25.00", **perfil):
        agora = datetime.datetime.fromisoformat(quando).replace(tzinfo=datetime.timezone.utc)
        monkeypatch.setattr("django.utils.timezone.now", lambda: agora)
        config = ambiente.config
        config.crt, config.ibs_cbs_enabled, config.ibs_cbs_opcoes = crt, True, opcoes or {}
        config.default_profile = FiscalProfile.objects.create(
            account=config.account, name="Prato", ncm="21069090", csosn="102", cst_icms="40", **perfil)
        config.save()
        _pagar(ambiente, "pix", pago)
        sefaz = Comunicador("online")
        nota = _emitir_com(ambiente, monkeypatch, sefaz)
        return nota, _ler(sefaz.chamadas[0][1]["ini"]) if sefaz.chamadas else None
    return _emitir


def test_em_janeiro_a_nota_destaca_as_aliquotas_reais_e_o_cliente_paga_o_mesmo(emitir):
    """Comunicado RFB/CGIBS de 24/12/2026: CBS 10,4% e IBS 0,1%, só destaque."""
    nota, ini = emitir("2027-01-04T15:00:00", **INTEGRAL)

    assert nota.status == Invoice.STATUS_ISSUED
    assert dict(ini["gCBS001"]) == {"pCBS": "10.4000", "vCBS": "2.60"}
    assert (ini["gIBSUF001"]["pIBSUF"], ini["gIBSMun001"]["pIBSMun"]) == ("0.0500", "0.0500")
    assert (ini["Total"]["vNF"], ini["pag001"]["vPag"]) == ("25.00", "25.00")


def test_prato_da_casa_paga_60_por_cento_da_aliquota(emitir):
    _, ini = emitir("2027-01-04T15:00:00", **PRATO)

    assert ini["gCBS001"]["pAliqEfet"] == "6.2400"
    assert ini["gCBS001"]["vCBS"] == "1.56"


def test_reveillon_as_21h30_ainda_e_2026(emitir):
    """21h30 de 31/12 em Brasília já é 1º/01 em UTC, que é como a nota é gravada."""
    _, ini = emitir("2027-01-01T00:30:00", **INTEGRAL)

    assert ini["gCBS001"]["pCBS"] == "0.9000"


@pytest.mark.parametrize("quando, cobra", [("2027-03-01T02:30:00", False), ("2027-03-01T12:00:00", True)])
def test_a_cobranca_comeca_em_marco_no_horario_de_brasilia(emitir, quando, cobra):
    """Sem o preço "por fora", a nota de março declararia imposto a mais.

    A venda não se perde: a nota fica em erro, dizendo o que falta.
    """
    nota, _ = emitir(quando, **INTEGRAL)

    assert (nota.status != Invoice.STATUS_ISSUED) is cobra
    assert ("01/03/2027" in nota.error_message) is cobra


@pytest.mark.parametrize("crt", ["1", "2", "4"])
def test_simples_sai_sem_o_grupo_em_2027_mesmo_ligado(emitir, crt):
    """O Simples usa outro grupo (gTribSN) em 2027; 10,4% na nota dele é errado."""
    nota, ini = emitir("2027-01-04T15:00:00", crt=crt, **INTEGRAL)

    assert nota.status == Invoice.STATUS_ISSUED
    assert not [secao for secao in ini.sections() if "CBS" in secao]


def test_simples_sem_cst_nao_vira_pendencia_em_2027(emitir):
    nota, _ = emitir("2027-01-04T15:00:00", crt="1")

    assert not nota.fiscal_payload.get("fiscal_profile_issues")


def test_icms_pis_e_cofins_saem_da_base_a_partir_de_2027():
    """LC 214/2025, art. 12, § 2º, V. Só o que a nota de fato destaca."""
    item = {"icms_situacao_tributaria": "00", "icms_aliquota": "12", "icms_valor": "12.00",
            "pis_situacao_tributaria": "01", "pis_valor": "0.65",
            "cofins_situacao_tributaria": "06", "cofins_valor": "3.00"}
    base = ibs_cbs_vigencia.base_de_calculo

    assert base(item, Decimal("100.00"), ano=2027) == Decimal("87.35")
    assert base(item, Decimal("100.00"), ano=2026) == Decimal("100.00")


def test_2028_espera_a_resolucao_do_senado():
    """O IBS de 2028 já está na lei; a CBS não. Sem ela, recusa."""
    assert 2027 in ibs_cbs.ALIQUOTAS and 2028 not in ibs_cbs.ALIQUOTAS
