"""Cancelar daqui a NFC-e que o StarChef Desktop emitiu.

Antes só o terminal que emitiu cancelava (`recusar_se_do_desktop`): com ele
desligado, ou da web, não havia como. O cancelamento é um evento que precisa só
da chave, do protocolo e do certificado da loja — o emissor da nuvem (ACBrLib,
com o A1 do cadastro fiscal) faz igual ao terminal. O desktop fica sabendo na
sincronização (situação das notas dele).

Outro provedor (Focus) não conhece a nota que não emitiu: aí continua no
terminal que a emitiu.
"""
from django.core.exceptions import ValidationError

from apps.invoices.nota_do_desktop import do_desktop


def provedor_do_cancelamento(invoice, config):
    from apps.invoices.providers import get_provider

    if not do_desktop(invoice):
        return get_provider(invoice.provider or config.provider)
    nuvem = get_provider(config.provider)
    if config.provider == "acbrlib" and nuvem.transmits:
        return nuvem
    raise ValidationError(
        "Esta nota foi emitida no StarChef Desktop e o emissor da nuvem desta loja não é o ACBr: "
        "o cancelamento é feito no terminal que a emitiu."
    )
