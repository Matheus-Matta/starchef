"""As opções de IBS/CBS da loja: o que ela pode mudar e o padrão de cada uma.

O banco guarda só o que a loja MUDOU (`FiscalConfig.ibs_cbs_opcoes`). Gravar o
conjunto inteiro congelaria o padrão do dia em que alguém clicou em Salvar: a
alíquota de 2028 publicada numa versão nova nunca chegaria àquela loja.
"""
import json
from datetime import date
from decimal import Decimal, InvalidOperation

from rest_framework import serializers

from apps.invoices import ibs_cbs

RECUSAR, SEM_GRUPO = "recusar", "sem_grupo"
#: O código de quem não preencheu o perfil fiscal: (CST, cClassTrib, redução).
CODIGOS = {
    "integral": ("000", "000001", Decimal("0")),
    "restaurante": ("200", "200047", Decimal("40")),  # LC 214/2025, art. 275
    "exigir": None,
}
ESCOLHAS = {"apos_cobranca": (RECUSAR, SEM_GRUPO), "codigo_padrao": tuple(CODIGOS)}
SIM_OU_NAO = ("enviar_no_simples", "base_sem_tributos", "taxa_servico_na_base")
ANOS = range(2026, 2034)


def padrao():
    return {
        "aliquotas": {str(ano): {nome: str(valor) for nome, valor in linha._asdict().items()}
                      for ano, linha in ibs_cbs.ALIQUOTAS.items()},
        # Comunicado conjunto RFB/CGIBS de 24/12/2026.
        "cobranca_desde": "2027-03-01",
        "apos_cobranca": RECUSAR,
        "enviar_no_simples": False,
        "base_sem_tributos": True,
        "taxa_servico_na_base": True,
        # Integral é o que nunca declara imposto a menos.
        "codigo_padrao": "integral",
    }


def opcoes(config):
    """O padrão com o que a loja mudou por cima."""
    mudou = getattr(config, "ibs_cbs_opcoes", None) or {}
    base = padrao()
    return {**base, **mudou, "aliquotas": {**base["aliquotas"], **mudou.get("aliquotas", {})}}


def codigo_padrao(config):
    """O trio do perfil em branco, ou `None` se a loja exige o preenchimento."""
    return CODIGOS[opcoes(config)["codigo_padrao"]] if getattr(config, "ibs_cbs_enabled", False) else None


def _aliquotas(valor):
    if not isinstance(valor, dict):
        raise serializers.ValidationError({"aliquotas": "Informe as alíquotas por ano."})
    limpas = {}
    for ano, linha in valor.items():
        if not str(ano).isdigit() or int(ano) not in ANOS:
            raise serializers.ValidationError({"aliquotas": f"Ano inválido: {ano}."})
        try:
            numeros = {nome: Decimal(str(linha[nome]).replace(",", ".")) for nome in ibs_cbs.TRIBUTOS}
            validas = all(0 <= n <= 100 and n == n.quantize(ibs_cbs.QUATRO_CASAS) for n in numeros.values())
        except (InvalidOperation, KeyError, TypeError):
            validas = False
        if not validas:
            raise serializers.ValidationError({
                "aliquotas": f"{ano}: preencha CBS, IBS estadual e IBS municipal entre 0 e 100, com até 4 casas."})
        limpas[str(ano)] = {nome: str(n) for nome, n in numeros.items()}
    return limpas


def _so_o_que_mudou(valor):
    base = padrao()
    limpo = {}
    for nome, dado in valor.items():
        if nome == "aliquotas":
            dado = {ano: linha for ano, linha in _aliquotas(dado).items()
                    if {k: Decimal(v) for k, v in linha.items()}
                    != {k: Decimal(v) for k, v in base["aliquotas"].get(ano, {}).items()}}
            if dado:
                limpo[nome] = dado
            continue
        if nome == "cobranca_desde":
            try:
                dado = date.fromisoformat(str(dado)).isoformat()
            except ValueError:
                raise serializers.ValidationError({nome: "Informe uma data válida."}) from None
        elif nome in SIM_OU_NAO and not isinstance(dado, bool):
            raise serializers.ValidationError({nome: "Informe sim ou não."})
        elif nome in ESCOLHAS and dado not in ESCOLHAS[nome]:
            raise serializers.ValidationError({nome: "Use uma destas: " + ", ".join(ESCOLHAS[nome]) + "."})
        elif nome not in base:
            raise serializers.ValidationError({nome: "Opção desconhecida."})
        if dado != base[nome]:
            limpo[nome] = dado
    return limpo


class IbsCbsOpcoesField(serializers.Field):
    """Na API: lê o conjunto pronto (com o `padrao` ao lado) e grava a diferença."""

    def get_attribute(self, instance):
        return instance

    def to_representation(self, instance):
        return {**opcoes(instance), "padrao": padrao()}

    def to_internal_value(self, data):
        if isinstance(data, str):  # multipart: vem junto do arquivo do certificado
            try:
                data = json.loads(data)
            except ValueError:
                raise serializers.ValidationError("Formato inválido.") from None
        if not isinstance(data, dict):
            raise serializers.ValidationError("Formato inválido.")
        return _so_o_que_mudou({nome: dado for nome, dado in data.items() if nome != "padrao"})
