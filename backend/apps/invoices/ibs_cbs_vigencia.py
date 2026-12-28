"""QUANDO e PARA QUEM o grupo IBS/CBS sai na nota, e sobre qual base.

O calendário padrão, conferido no comunicado conjunto RFB/CGIBS de 24/12/2026 e
na NT 2025.002 v1.62:

* até 31/12/2026: alíquotas de teste (0,9% e 0,1%);
* de 01/01 a 28/02/2027: alíquotas reais (10,4% e 0,1%), ainda SÓ destaque — o
  cliente paga o mesmo preço, e PIS/COFINS seguem iguais;
* a partir de 01/03/2027: cobrança de verdade, com o imposto "por fora".

A loja pode mudar cada ponto (`ibs_cbs_opcoes.py`); o cálculo de cada tributo
está em `ibs_cbs.py`.
"""
from datetime import date, datetime
from decimal import Decimal

from django.utils import timezone

from apps.invoices import ibs_cbs
from apps.invoices.acbrlib import ini_impostos
from apps.invoices.ibs_cbs_opcoes import SEM_GRUPO, codigo_padrao, opcoes
from apps.invoices.models import FiscalConfig
from apps.invoices.providers_erros import FiscalRejection

#: Simples e MEI. Em 2027 eles não usam o gIBSCBS: o Simples vai no gTribSN, com
#: a alíquota efetiva do DAS (NT 2026.005), e o MEI não informa nada.
CRT_SEM_GRUPO_EM_2027 = {FiscalConfig.CRT_SIMPLES, FiscalConfig.CRT_SIMPLES_EXCESSO, "4"}

ZERO = Decimal("0.00")


def dia_da_emissao(data_emissao=None):
    """O dia no horário de Brasília.

    A emissão é gravada em UTC: a venda das 21h30 de 31/12 já é 01/01 lá, e
    sairia com a alíquota do ano seguinte.
    """
    if not data_emissao:
        return timezone.localdate()
    if not isinstance(data_emissao, datetime):
        data_emissao = datetime.fromisoformat(str(data_emissao))
    return timezone.localtime(data_emissao).date() if timezone.is_aware(data_emissao) else data_emissao.date()


def _ja_cobra(regras, dia):
    """O `vProd` passa a ser o preço SEM o IBS/CBS e o cliente paga o `vNFTot`.

    O StarChef ainda não monta essa nota (docs/FISCAL_IBS_CBS.md, "Março de 2027").
    """
    return dia >= date.fromisoformat(regras["cobranca_desde"])


def leva_grupo(config, dia=None):
    """A loja manda o grupo IBS/CBS numa nota deste dia?"""
    if not getattr(config, "ibs_cbs_enabled", False):
        return False
    dia, regras = dia or dia_da_emissao(), opcoes(config)
    if dia.year >= 2027 and str(config.crt) in CRT_SEM_GRUPO_EM_2027 and not regras["enviar_no_simples"]:
        return False
    return not (_ja_cobra(regras, dia) and regras["apos_cobranca"] == SEM_GRUPO)


def exige_codigo(config):
    """Perfil sem CST é pendência? Não, se a loja tem um código padrão."""
    return leva_grupo(config) and codigo_padrao(config) is None


def gorjeta_fora_da_base(invoice, config, despesas):
    """A taxa de serviço que sai da base, quando a loja a repassa aos funcionários.

    LC 214/2025, art. 274: só até 15% do consumo. Acima disso a taxa INTEIRA
    volta para a base, e não apenas o que passou.
    """
    taxa = min(invoice.order.service_fee or ZERO, despesas)
    if opcoes(config)["taxa_servico_na_base"] or taxa > invoice.products_total * Decimal("0.15"):
        return ZERO
    return taxa


def base_de_calculo(item, valor, *, ano):
    """O valor do item sem o ICMS, o PIS e a COFINS que a nota destaca.

    LC 214/2025, art. 12, § 2º, V. Vale a partir da tabela de 2027; as notas de
    2026 seguem com a base com que foram homologadas.
    """
    if ano < 2027:
        return valor
    if ini_impostos.destaca_icms(item, simples=False):
        valor -= Decimal(item.get("icms_valor") or "0")
    for tributo in ("pis", "cofins"):
        if ini_impostos.leva_valor(item, tributo):
            valor -= Decimal(item.get(f"{tributo}_valor") or "0")
    return max(valor, ZERO)


def campos_do_item(item, documento, *, valor, config, dia, rotulo="Emissor"):
    """Os campos de IBS/CBS do item, ou nenhum. `documento` já tem os outros tributos."""
    dia = dia or dia_da_emissao()
    if not item.ibs_cbs_cst or not leva_grupo(config, dia):
        return {}
    regras = opcoes(config)
    if _ja_cobra(regras, dia):
        inicio = date.fromisoformat(regras["cobranca_desde"])
        raise FiscalRejection(
            f"{rotulo}: desde {inicio:%d/%m/%Y} o IBS e a CBS são cobrados por fora do preço, e esta "
            "versão do StarChef ainda não monta essa nota. Atualize o sistema e reenvie a nota, ou mude "
            "a opção em Configuração fiscal › Reforma tributária."
        )
    base = base_de_calculo(documento, valor, ano=dia.year) if regras["base_sem_tributos"] else valor
    return ibs_cbs.campos_do_item(item, base=base, ano=dia.year, rotulo=rotulo, tabela=regras["aliquotas"])
