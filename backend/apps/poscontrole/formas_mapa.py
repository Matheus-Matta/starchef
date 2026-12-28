"""O mapa "código da forma na POS -> forma do StarChef", escrito por gente.

Guardado com o id da forma (o nome pode mudar e duas lojas podem ter "Cartão"),
mas preenchido e mostrado pelo NOME: ninguém sabe o UUID de uma forma de
pagamento, e o campo era impossível de preencher à mão. O id continua aceito.

    {"1": "Dinheiro", "3": {"forma": "Cartão", "cartao": "credit"}}
"""
import uuid

from rest_framework import serializers

from apps.payments.models import PaymentMethod


def _formas(restaurante):
    return list(PaymentMethod.all_objects.filter(restaurant=restaurante, deleted_at__isnull=True))


def _id(texto):
    try:
        return str(uuid.UUID(str(texto)))
    except ValueError:
        return None


def resolver(mapa, restaurante):
    """Troca o nome (ou o id) de cada forma pelo id. Recusa o que não achar."""
    formas = _formas(restaurante)
    por_id = {str(f.pk): f for f in formas}
    por_nome = {}
    for forma in formas:
        por_nome.setdefault(forma.name.strip().casefold(), []).append(forma)
    resolvido, faltam = {}, []
    for codigo, linha in mapa.items():
        valor = str(linha.get("forma") or "").strip()
        achadas = [por_id[_id(valor)]] if _id(valor) in por_id else por_nome.get(valor.casefold(), [])
        if len(achadas) != 1:
            faltam.append(f'"{valor}" (código {codigo})' + (" aparece mais de uma vez" if achadas else ""))
            continue
        resolvido[codigo] = {**linha, "forma": str(achadas[0].pk)}
    if faltam:
        existentes = ", ".join(sorted(f.name for f in formas)) or "nenhuma cadastrada"
        raise serializers.ValidationError({"formas_de_pagamento": (
            f"Forma não encontrada neste restaurante: {'; '.join(faltam)}. Formas existentes: {existentes}.")})
    return resolvido


def mostrar(mapa, restaurante):
    """O inverso: o id gravado volta como o nome atual da forma."""
    nomes = {str(f.pk): f.name for f in _formas(restaurante)} if mapa else {}
    mostrado = {}
    for codigo, linha in (mapa or {}).items():
        linha = linha if isinstance(linha, dict) else {"forma": linha}
        nome = nomes.get(str(linha.get("forma")), linha.get("forma"))
        extras = {k: v for k, v in linha.items() if k != "forma"}
        mostrado[codigo] = {"forma": nome, **extras} if extras else nome
    return mostrado
