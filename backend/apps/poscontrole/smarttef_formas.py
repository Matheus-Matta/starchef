"""Qual forma do StarChef recebe cada `payment_type` do Smart TEF.

O mapa (`Integracao.smarttef_formas`) é opcional: sem ele, vale a ÚNICA forma
ativa do tipo certo no restaurante (crédito e débito -> a forma "cartão"). Com
duas formas do mesmo tipo não há como adivinhar, e o card fica com o motivo.

    {"CREDIT": "Cartao de credito", "DEBIT": "Cartao de debito", "PIX": "PIX"}
"""
from rest_framework import serializers

from apps.payments.models import PaymentMethod
from apps.poscontrole import formas_mapa

FORMAS = ("CREDIT", "DEBIT", "PIX", "VOUCHER", "OTHERS")
TIPO = {"CREDIT": PaymentMethod.TYPE_CARD, "DEBIT": PaymentMethod.TYPE_CARD, "PIX": PaymentMethod.TYPE_PIX,
        "VOUCHER": PaymentMethod.TYPE_VOUCHER, "OTHERS": PaymentMethod.TYPE_OTHER}
SUBTIPO = {"CREDIT": "credit", "DEBIT": "debit"}


class SemForma(Exception):
    """Não há forma do StarChef para lançar o que a maquininha cobrou."""


def validar(mapa, restaurante):
    """Do formulário (por nome) para o gravado (por id)."""
    if not isinstance(mapa, dict):
        raise serializers.ValidationError({"smarttef_formas": 'Use {"CREDIT": "Cartao de credito"}.'})
    invalidas = [chave for chave in mapa if chave not in FORMAS]
    if invalidas:
        raise serializers.ValidationError({"smarttef_formas": (
            f"Tipo desconhecido: {', '.join(invalidas)}. Use {', '.join(FORMAS)}.")})
    limpo = {k: {"forma": v.get("forma") if isinstance(v, dict) else v} for k, v in mapa.items() if v}
    try:
        resolvido = formas_mapa.resolver(limpo, restaurante)
    except serializers.ValidationError as erro:
        raise serializers.ValidationError({"smarttef_formas": erro.detail["formas_de_pagamento"]}) from erro
    return {k: v["forma"] for k, v in resolvido.items()}


def mostrar(mapa, restaurante):
    return {k: (v if isinstance(v, str) else v.get("forma"))
            for k, v in formas_mapa.mostrar(mapa, restaurante).items()}


def forma_do_starchef(integracao, payment_type):
    """(forma, card_subtype) para o que a maquininha cobrou."""
    payment_type = str(payment_type or "OTHERS").upper()
    ativas = PaymentMethod.all_objects.filter(
        restaurant_id=integracao.restaurant_id, is_active=True, deleted_at__isnull=True)
    escolhida = (integracao.smarttef_formas or {}).get(payment_type)
    if escolhida:
        forma = ativas.filter(pk=escolhida).first()
        if forma is None:
            raise SemForma(f"A forma ligada a {payment_type} foi apagada ou desativada.")
    else:
        candidatas = list(ativas.filter(method_type=TIPO.get(payment_type, PaymentMethod.TYPE_OTHER))[:2])
        if len(candidatas) != 1:
            raise SemForma(
                f"Nenhuma forma do tipo de {payment_type} neste restaurante." if not candidatas else
                f"Há mais de uma forma do tipo de {payment_type}: ligue uma em Formas do Smart TEF.")
        forma = candidatas[0]
    subtipo = SUBTIPO.get(payment_type, "")
    if forma.method_type == PaymentMethod.TYPE_CARD and not subtipo:
        raise SemForma(f"{payment_type} caiu numa forma de cartão, que precisa ser crédito ou débito.")
    return forma, subtipo
