"""A configuração fiscal (e o certificado A1) de uma unidade, para a SEFAZ.

A nota de entrada procurava "a primeira `FiscalConfig` com este
`restaurant_id`": apagada ou não, ativa ou não, sem ordem. Numa loja com uma
configuração antiga apagada (ou de outra filial) sem certificado, a tela dizia
"Certificado A1 Não Configurado" enquanto a NFC-e saía normalmente — porque a
emissão (`invoices.services._resolve_fiscal_config`) procura do jeito certo:
pela filial do restaurante, só entre as ativas e não apagadas.

Aqui é a MESMA regra, com uma preferência a mais: entre as configurações da
unidade, a que tem certificado vem primeiro, porque é para isso que a nota de
entrada a quer.
"""
from django.db.models import Case, IntegerField, Q, Value, When


def _tem_certificado():
    com_arquivo = Q(certificate_file__isnull=False) & ~Q(certificate_file="")
    return Case(
        When(com_arquivo | ~Q(certificate_ref=""), then=Value(1)),
        default=Value(0),
        output_field=IntegerField(),
    )


def config_fiscal_da_unidade(account, restaurant_id=None):
    """A configuração viva da unidade; sem `restaurant_id`, a melhor da conta.

    Com `restaurant_id` e nada encontrado, devolve `None` — nunca o certificado
    de OUTRA empresa da conta, que tem outro CNPJ e a SEFAZ recusaria.
    """
    from apps.invoices.models import FiscalConfig

    qs = FiscalConfig.all_objects.filter(account=account, deleted_at__isnull=True)
    if restaurant_id:
        qs = qs.filter(Q(restaurant_id=restaurant_id) | Q(branch__restaurant_id=restaurant_id))
    return (
        qs.annotate(_com_certificado=_tem_certificado())
        .order_by("-is_active", "-_com_certificado", "created_at")
        .first()
    )


def config_da_nota(invoice):
    """A configuração do restaurante destinatário da nota."""
    return config_fiscal_da_unidade(invoice.account, invoice.restaurant_id)
