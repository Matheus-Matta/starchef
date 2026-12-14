"""QUANDO a NFC-e da venda é emitida: a escolha do restaurante.

Três modos (`Restaurant.nfce_emission_mode`):

* ``always`` — SEMPRE: o pagamento emite a nota sozinho. Era o único jeito, e
  continua sendo o padrão para nenhuma loja mudar de comportamento no deploy.
* ``on_print`` — AO CONFIRMAR A IMPRESSÃO: o pagamento NÃO emite. O PDV
  pergunta "Imprimir a NFC-e?" e só o "sim" emite e imprime; o "não" deixa a
  venda sem nota. Por isso este modo liga `ask_print_danfe`: sem a pergunta
  não haveria momento nenhum para emitir.
* ``never`` — NUNCA automático: nem o pagamento nem o PDV emitem sozinhos. O
  botão "Emitir NFC-e" do pedido continua funcionando — ali é o operador
  pedindo, numa venda específica.

Só o caminho AUTOMÁTICO lê isto (`issue_invoice_for_paid_order` e a varredura
de pagos sem nota da loja). A emissão pedida por alguém (`/invoices/emit/`)
vale em qualquer modo: é exatamente ela que o PDV chama depois do "sim".
"""

SEMPRE = "always"
AO_IMPRIMIR = "on_print"
NUNCA = "never"

MODOS = [
    (SEMPRE, "Sempre emitir"),
    (AO_IMPRIMIR, "Emitir ao confirmar a impressão"),
    (NUNCA, "Nunca emitir"),
]


def emite_no_pagamento(restaurant):
    """O pagamento deste restaurante emite a nota sozinho?"""
    return (getattr(restaurant, "nfce_emission_mode", SEMPRE) or SEMPRE) == SEMPRE


def motivo_para_nao_emitir_no_pagamento(order):
    """Por que o pagamento deste pedido não emite a nota; vazio = emite."""
    modo = getattr(order.restaurant, "nfce_emission_mode", SEMPRE) or SEMPRE
    if modo == AO_IMPRIMIR:
        return "O restaurante emite a NFC-e só quando o PDV confirma a impressão."
    if modo == NUNCA:
        return "O restaurante não emite a NFC-e automaticamente."
    return ""


def ligar_pergunta_se_emite_ao_imprimir(attrs, instance):
    """No modo "ao confirmar a impressão" a pergunta do DANFE fica ligada.

    É a pergunta que dispara a emissão: desligada, ninguém nunca confirmaria
    e a loja ficaria sem nota sem saber por quê. O painel já trava a chave,
    mas a API é quem garante — outro cliente pode mandar os dois campos.
    """
    modo = attrs.get("nfce_emission_mode", getattr(instance, "nfce_emission_mode", SEMPRE))
    if modo == AO_IMPRIMIR:
        attrs["ask_print_danfe"] = True
    return attrs
