"""O que a validação, os prazos e a cobrança precisam do XML da NF-e.

`xml_parser.py` lê o que vai para o banco (itens, totais, fornecedor). Aqui
fica o que se lê sob demanda, do XML guardado: destinatário, ambiente,
protocolo, natureza da operação e duplicatas.
"""
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation

from django.utils import timezone

_DH_RECBTO = re.compile(r"<(?:\w+:)?dhRecbto>\s*([^<\s]+)\s*<")

COMPRA, DEVOLUCAO, TRANSFERENCIA, REMESSA, OUTRA = "purchase", "return", "transfer", "shipment", "other"
# Final do CFOP (sem o 1º dígito, que só diz se é dentro do estado).
_GRUPO_DEVOLUCAO = ("20", "21", "41")
_DEVOLUCAO = ("503", "553", "554", "556", "660", "661", "662")
_TRANSFERENCIA = ("408", "409", "552", "557")
# "9" é o grupo das remessas, menos estas, que são venda de verdade: entrega
# futura, nota que cobre cupom fiscal e serviço.
_VENDA_NO_GRUPO_9 = ("922", "929", "933")


@dataclass
class DadosFiscais:
    completo: bool = False
    chave: str = ""
    modelo: str = ""
    serie: str = ""
    numero: str = ""
    ambiente: str = ""          # "1" produção, "2" homologação
    natureza: str = ""
    finalidade: str = ""        # finNFe
    emitente: str = ""
    destinatario: str = ""
    uf_emitente: str = ""
    uf_destinatario: str = ""
    cfops: list = field(default_factory=list)
    ncms: list = field(default_factory=list)
    protocolo: str = ""
    cstat_protocolo: str = ""
    digest_protocolo: str = ""
    duplicatas: list = field(default_factory=list)

    @property
    def tipo_de_operacao(self):
        if self.finalidade == "4":
            return DEVOLUCAO
        tipos = {_tipo_do_cfop(c) for c in self.cfops if len(c) == 4}
        if not tipos:
            return OUTRA
        # Compra com bonificação na mesma nota continua sendo compra.
        return COMPRA if COMPRA in tipos else sorted(tipos)[0]


def _tipo_do_cfop(cfop):
    grupo, final = cfop[1:3], cfop[1:]
    if grupo in _GRUPO_DEVOLUCAO or final in _DEVOLUCAO:
        return DEVOLUCAO
    if grupo == "15" or final in _TRANSFERENCIA:
        return TRANSFERENCIA
    if cfop[1] == "9" and final not in _VENDA_NO_GRUPO_9:
        return REMESSA
    return COMPRA


def _limpo(tag):
    return tag.rsplit("}", 1)[-1]


def _achar(no, *caminho):
    """Desce por nome local: serve ao XML com e sem prefixo de namespace."""
    for nome in caminho:
        if no is None:
            return None
        no = next((filho for filho in no if _limpo(filho.tag) == nome), None)
    return no


def _texto(no, *caminho):
    alvo = _achar(no, *caminho)
    return (alvo.text or "").strip() if alvo is not None else ""


def ler_dados_fiscais(xml):
    """Lê o XML completo (`nfeProc`/`NFe`) ou o resumo (`resNFe`)."""
    raiz = ET.fromstring(xml)
    inf = next((no for no in raiz.iter() if _limpo(no.tag) == "infNFe"), None)
    if inf is None:
        return DadosFiscais(chave=_texto(raiz, "chNFe"), protocolo=_texto(raiz, "nProt"),
                            emitente=_texto(raiz, "CNPJ") or _texto(raiz, "CPF"))
    prot = next((no for no in raiz.iter() if _limpo(no.tag) == "infProt"), None)
    produtos = [_achar(det, "prod") for det in inf if _limpo(det.tag) == "det"]
    return DadosFiscais(
        completo=True,
        chave=(inf.get("Id") or "").removeprefix("NFe"),
        modelo=_texto(inf, "ide", "mod"),
        serie=_texto(inf, "ide", "serie"),
        numero=_texto(inf, "ide", "nNF"),
        ambiente=_texto(inf, "ide", "tpAmb"),
        natureza=_texto(inf, "ide", "natOp"),
        finalidade=_texto(inf, "ide", "finNFe"),
        emitente=_texto(inf, "emit", "CNPJ") or _texto(inf, "emit", "CPF"),
        destinatario=_texto(inf, "dest", "CNPJ") or _texto(inf, "dest", "CPF"),
        uf_emitente=_texto(inf, "emit", "enderEmit", "UF"),
        uf_destinatario=_texto(inf, "dest", "enderDest", "UF"),
        cfops=[_texto(p, "CFOP") for p in produtos],
        ncms=[_texto(p, "NCM") for p in produtos],
        protocolo=_texto(prot, "nProt"),
        cstat_protocolo=_texto(prot, "cStat"),
        digest_protocolo=_texto(prot, "digVal"),
        duplicatas=_duplicatas(_achar(inf, "cobr")),
    )


def _duplicatas(cobr):
    parcelas = []
    for no in cobr if cobr is not None else ():
        if _limpo(no.tag) != "dup":
            continue
        try:
            valor = Decimal(_texto(no, "vDup") or "0")
        except InvalidOperation:
            continue
        parcelas.append({"number": _texto(no, "nDup"), "due_date": _texto(no, "dVenc") or None,
                         "amount": str(valor)})
    return parcelas


def dados_da_nota(invoice):
    """Os dados do XML guardado; `None` se não há XML ou ele não abre."""
    xml = invoice.full_xml or invoice.summary_xml
    if not xml:
        return None
    try:
        return ler_dados_fiscais(xml)
    except ET.ParseError:
        return None


def data_de_autorizacao(invoice):
    """`(data, estimada)`: o `dhRecbto` do protocolo ou, sem ele, a emissão.

    Regex e não parser: a listagem chama isto para cada nota da página.
    """
    for xml in (invoice.full_xml, invoice.summary_xml):
        achados = _DH_RECBTO.findall(xml or "")
        if not achados:
            continue
        try:
            quando = datetime.fromisoformat(achados[-1])
        except ValueError:
            continue
        return (quando if timezone.is_aware(quando) else timezone.make_aware(quando)), False
    return invoice.issue_date, True
