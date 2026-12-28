"""Fábrica de NF-e assinada de verdade para os testes de importação."""
import base64
import datetime
import hashlib
import xml.etree.ElementTree as ET
from functools import lru_cache

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.x509.oid import NameOID

NS = "http://www.portalfiscal.inf.br/nfe"
DS = "http://www.w3.org/2000/09/xmldsig#"
EMITENTE, LOJA = "08969770000159", "12345678000190"


def chave(numero=137015, modelo="55", emitente=EMITENTE):
    corpo = f"332612{emitente}{modelo}001{numero:09d}112345678"
    resto = sum(int(d) * (2 + i % 8) for i, d in enumerate(reversed(corpo))) % 11
    return corpo + str(0 if resto < 2 else 11 - resto)


@lru_cache
def _certificado():
    par = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    nome = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "EMITENTE")])
    agora = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(nome).issuer_name(nome).public_key(par.public_key())
            .serial_number(1).not_valid_before(agora).not_valid_after(agora + datetime.timedelta(days=9))
            .sign(par, hashes.SHA256()))
    return par, base64.b64encode(cert.public_bytes(serialization.Encoding.DER)).decode()


def nota(*, numero=137015, destinatario=LOJA, autorizada=None, modelo="55", ambiente="1", cfop="5102",
         assinada=True, protocolo=True, unidade="CX", quantidade="2", xsi=False, cobranca=""):
    """O `nfeProc`. `xsi=True` declara no `<NFe>` um prefixo que ninguém usa."""
    ch = chave(numero, modelo)
    autorizada = (autorizada or datetime.datetime.now(datetime.timezone.utc)).isoformat(timespec="seconds")
    miolo = (
        f'<ide><natOp>VENDA</natOp><mod>{modelo}</mod><serie>1</serie><nNF>{numero}</nNF>'
        f'<dhEmi>{autorizada}</dhEmi><tpAmb>{ambiente}</tpAmb><finNFe>1</finNFe></ide>'
        f'<emit><CNPJ>{EMITENTE}</CNPJ><xNome>FRIGORIFICO &amp; CIA</xNome><enderEmit><UF>RJ</UF></enderEmit></emit>'
        f'<dest><CNPJ>{destinatario}</CNPJ><enderDest><UF>RJ</UF></enderDest></dest>'
        f'<det nItem="1"><prod><cProd>BACON</cProd><cEAN>SEM GTIN</cEAN><xProd>BACON DEFUMADO</xProd>'
        f'<NCM>02101200</NCM><CFOP>{cfop}</CFOP><uCom>{unidade}</uCom><qCom>{quantidade}</qCom>'
        f'<vUnCom>300</vUnCom><vProd>600.00</vProd></prod></det>'
        f'<total><ICMSTot><vProd>600.00</vProd><vNF>600.00</vNF></ICMSTot></total>{cobranca}</infNFe>'
    )
    herdado = ' xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"' if xsi else ""
    atributos = f'Id="NFe{ch}" versao="4.00"'
    assinado = f'<infNFe xmlns="{NS}"{herdado} {atributos}>{miolo}'
    digest = base64.b64encode(hashlib.sha1(assinado.encode()).digest()).decode()
    return (
        f'<nfeProc xmlns="{NS}" versao="4.00"><NFe xmlns="{NS}"{herdado}><infNFe {atributos}>{miolo}'
        f'{_assinatura(ch, digest, herdado) if assinada else ""}</NFe>'
        + (f'<protNFe versao="4.00"><infProt><chNFe>{ch}</chNFe><dhRecbto>{autorizada}</dhRecbto>'
           f'<nProt>333260000000001</nProt><digVal>{digest}</digVal><cStat>100</cStat></infProt></protNFe>'
           if protocolo else "")
        + "</nfeProc>"
    )


def _assinatura(ch, digest, herdado):
    par, cert = _certificado()
    c14n = "http://www.w3.org/TR/2001/REC-xml-c14n-20010315"
    info = (f'<SignedInfo xmlns="{DS}"><CanonicalizationMethod Algorithm="{c14n}"/>'
            f'<SignatureMethod Algorithm="{DS}rsa-sha1"/><Reference URI="#NFe{ch}"><Transforms>'
            f'<Transform Algorithm="{DS}enveloped-signature"/><Transform Algorithm="{c14n}"/></Transforms>'
            f'<DigestMethod Algorithm="{DS}sha1"/><DigestValue>{digest}</DigestValue></Reference></SignedInfo>')
    # A C14N inclusiva leva para o SignedInfo o prefixo declarado no <NFe>.
    canonico = ET.canonicalize(info).replace(f'"{DS}"', f'"{DS}"{herdado}', 1)
    valor = par.sign(canonico.encode(), padding.PKCS1v15(), hashes.SHA1())
    # Como o emissor grava: o xmlns fica só no <Signature>, não no <SignedInfo>.
    return (f'<Signature xmlns="{DS}">{info.replace(f" xmlns={chr(34)}{DS}{chr(34)}", "", 1)}'
            f'<SignatureValue>{base64.b64encode(valor).decode()}</SignatureValue>'
            f'<KeyInfo><X509Data><X509Certificate>{cert}</X509Certificate></X509Data></KeyInfo></Signature>')
