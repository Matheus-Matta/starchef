"""Lê a venda no formato da POS Controle (`GET /sales`, e o webhook).

O exemplo da documentação traz `SaleItems` e `SalePaymentType` como UM objeto;
uma venda de dois itens não cabe nisso, então os dois são aceitos como objeto
ou como lista. Números chegam como texto ("12.54"), às vezes com vírgula.
"""
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError


class VendaInvalida(ValidationError):
    """A venda não pode virar pedido como chegou: fica registrada com o motivo."""


def vendas_do_corpo(corpo):
    """A lista de vendas de um corpo: `[{"Sale": {...}}]`, `{"Sale": {...}}`,
    `{"data": [...]}` ou a venda solta."""
    if isinstance(corpo, dict) and isinstance(corpo.get("data"), (list, dict)):
        corpo = corpo["data"]
    registros = corpo if isinstance(corpo, list) else [corpo]
    vendas = []
    for registro in registros:
        if not isinstance(registro, dict):
            raise VendaInvalida("Cada venda precisa ser um objeto JSON.")
        venda = registro.get("Sale", registro)
        if not isinstance(venda, dict):
            raise VendaInvalida("`Sale` precisa ser um objeto JSON.")
        vendas.append(venda)
    return vendas


def id_da_venda(venda):
    valor = str(venda.get("SaleID") or venda.get("SalePosCodeID") or "").strip()
    if not valor:
        raise VendaInvalida("A venda chegou sem SaleID.")
    if len(valor) > 80:
        raise VendaInvalida("SaleID com mais de 80 caracteres.")
    return valor


def lista(venda, campo):
    valor = venda.get(campo)
    if valor in (None, "", {}):
        return []
    if isinstance(valor, dict):
        return [valor]
    if isinstance(valor, list) and all(isinstance(linha, dict) for linha in valor):
        return valor
    raise VendaInvalida(f"`{campo}` precisa ser um objeto ou uma lista de objetos.")


def numero(valor, campo):
    texto = str(valor if valor is not None else "").strip().replace(",", ".")
    try:
        resultado = Decimal(texto)
    except InvalidOperation as falha:
        raise VendaInvalida(f"`{campo}` não é um número: {valor!r}.") from falha
    if not resultado.is_finite():
        raise VendaInvalida(f"`{campo}` não é um número: {valor!r}.")
    return resultado


def total_pago(venda):
    return sum((numero(p.get("PaidAmount"), "PaidAmount") for p in lista(venda, "SalePaymentType")),
               Decimal("0.00"))
