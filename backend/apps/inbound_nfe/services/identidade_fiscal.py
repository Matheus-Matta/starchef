"""Com que CNPJ e em que ambiente a loja fala com a SEFAZ sobre uma nota."""
import re

from apps.inbound_nfe.services.config_fiscal import config_da_nota


def identidade_da_nota(invoice):
    """`(cnpj só dígitos, "production" | "homologation")`."""
    from apps.invoices.models import FiscalConfig

    config = config_da_nota(invoice)
    cnpj = (
        (config.cnpj if config else "")
        or (config.certificate_cnpj if config else "")
        or getattr(invoice.account, "cnpj", "")
    )
    homologacao = bool(config and config.environment == FiscalConfig.ENV_HOMOLOGATION)
    return re.sub(r"\D", "", cnpj or ""), "homologation" if homologacao else "production"
