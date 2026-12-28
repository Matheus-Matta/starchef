"""O que um XML enviado à mão precisa provar antes de entrar no sistema.

O que vem da SEFAZ já chega provado. O arquivo do fornecedor, não: pode ser de
outra loja, de homologação, um cupom (modelo 65) ou ter sido editado.
Erro recusa o arquivo; aviso fica gravado na nota e aparece na conferência.
"""
import re
from decimal import Decimal

from apps.inbound_nfe.services import dados_do_xml as xml_da_nota
from apps.inbound_nfe.services.assinatura_da_nota import conferir_assinatura, digest_da_nota

AUTORIZADA = ("100", "150")

_AVISO_DO_TIPO = {
    xml_da_nota.DEVOLUCAO: "Esta nota é de DEVOLUÇÃO, não de compra.",
    xml_da_nota.TRANSFERENCIA: "Esta nota é de TRANSFERÊNCIA entre estabelecimentos.",
    xml_da_nota.REMESSA: "Esta nota é de REMESSA (bonificação, comodato, conserto...), não de compra.",
}


class XmlRecusado(ValueError):
    """O arquivo não pode ser importado nesta loja."""


def so_digitos(valor):
    return re.sub(r"\D", "", valor or "")


def chave_valida(chave):
    """44 dígitos com o verificador (módulo 11, pesos 2 a 9) certo."""
    if len(chave or "") != 44 or not chave.isdigit():
        return False
    soma = sum(int(d) * (2 + i % 8) for i, d in enumerate(reversed(chave[:43])))
    resto = soma % 11
    return int(chave[43]) == (0 if resto < 2 else 11 - resto)


def cnpjs_da_loja(restaurant):
    from apps.inbound_nfe.services.config_fiscal import config_fiscal_da_unidade

    config = config_fiscal_da_unidade(restaurant.account, restaurant.pk)
    return {c for c in (so_digitos(restaurant.cnpj), so_digitos(getattr(config, "cnpj", ""))) if c}


def loja_do_destinatario(account, cnpj):
    """A unidade da conta com o CNPJ do destinatário, ou `None`."""
    from apps.restaurants.models import Restaurant

    if not cnpj:
        return None
    lojas = Restaurant.all_objects.filter(account=account, deleted_at__isnull=True)
    return next((loja for loja in lojas if cnpj in cnpjs_da_loja(loja)), None)


def validar_xml_importado(xml, parsed, restaurant):
    """Devolve `(provado, avisos)`; levanta `XmlRecusado` com o motivo.

    `provado` é ter assinatura E protocolo de autorização. Sem isso a nota
    entra, mas a entrada no estoque espera a consulta de situação na SEFAZ.
    """
    dados = xml_da_nota.ler_dados_fiscais(xml)
    if not chave_valida(dados.chave):
        raise XmlRecusado("A chave de acesso deste XML é inválida.")
    _conferir_chave(dados)
    if not dados.completo:
        return False, []
    if (dados.modelo or dados.chave[20:22]) != "55":
        raise XmlRecusado("Só NF-e modelo 55 dá entrada de mercadoria. Este arquivo é de outro modelo.")
    _conferir_destinatario(dados, restaurant)
    _conferir_ambiente(dados, restaurant)
    assinado = conferir_assinatura(xml)
    if dados.cstat_protocolo and dados.cstat_protocolo not in AUTORIZADA:
        raise XmlRecusado(f"A SEFAZ não autorizou esta nota (cStat {dados.cstat_protocolo}).")
    if assinado and dados.digest_protocolo and dados.digest_protocolo != digest_da_nota(xml):
        raise XmlRecusado("O protocolo de autorização deste arquivo é de outra nota.")
    provado = assinado and bool(dados.protocolo) and dados.cstat_protocolo in AUTORIZADA
    return provado, _avisos(dados, parsed, provado)


def _conferir_chave(dados):
    chave = dados.chave
    esperado = {
        "modelo": (dados.modelo, chave[20:22]),
        "série": (dados.serie, chave[22:25]),
        "número": (dados.numero, chave[25:34]),
    }
    if len(dados.emitente) == 14:
        esperado["CNPJ do emitente"] = (dados.emitente, chave[6:20])
    for nome, (no_xml, na_chave) in esperado.items():
        if no_xml and (not no_xml.isdigit() or int(no_xml) != int(na_chave)):
            # Nota avulsa (séries 890 a 909): a chave leva o CNPJ do Fisco.
            if nome == "CNPJ do emitente" and 890 <= int(chave[22:25]) <= 909:
                continue
            raise XmlRecusado(f"A chave de acesso não corresponde à nota: {nome} diferente.")


def _conferir_destinatario(dados, restaurant):
    aceitos = cnpjs_da_loja(restaurant) if restaurant else set()
    if not dados.destinatario or not aceitos or dados.destinatario in aceitos:
        return
    outra = loja_do_destinatario(restaurant.account, dados.destinatario)
    dica = f" Ela é da unidade {outra.trade_name}: selecione-a para importar." if outra else ""
    raise XmlRecusado(f"Esta nota foi emitida para o CNPJ {dados.destinatario}, que não é o desta loja.{dica}")


def _conferir_ambiente(dados, restaurant):
    from apps.inbound_nfe.services.config_fiscal import config_fiscal_da_unidade
    from apps.invoices.models import FiscalConfig

    if dados.ambiente != "2":
        return
    config = config_fiscal_da_unidade(restaurant.account, restaurant.pk) if restaurant else None
    if config is None or config.environment != FiscalConfig.ENV_HOMOLOGATION:
        raise XmlRecusado("Esta nota é de HOMOLOGAÇÃO (teste) e não vale como compra.")


def _avisos(dados, parsed, provado):
    avisos = []
    if not provado:
        avisos.append("O arquivo não traz assinatura e protocolo de autorização. "
                      "Use 'Verificar Situação SEFAZ' antes de dar entrada.")
    if not dados.destinatario:
        avisos.append("O XML não informa o destinatário; confira se a nota é desta loja.")
    if dados.tipo_de_operacao in _AVISO_DO_TIPO:
        avisos.append(_AVISO_DO_TIPO[dados.tipo_de_operacao])
    if any(item.commercial_quantity <= 0 or not item.commercial_unit for item in parsed.items):
        avisos.append("Há item sem quantidade ou unidade comercial.")
    soma = sum((item.product_total for item in parsed.items), Decimal("0"))
    if parsed.items and abs(soma - parsed.total_products) > Decimal("0.05"):
        avisos.append(f"A soma dos itens (R$ {soma}) não bate com o total de produtos (R$ {parsed.total_products}).")
    return avisos
