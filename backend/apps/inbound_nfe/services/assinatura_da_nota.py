"""Confere a assinatura digital (XMLDSig) de uma NF-e recebida.

Prova que o conteúdo não mudou desde que o emitente assinou. NÃO prova que o
certificado é da ICP-Brasil: autorização de uso é o protocolo e a consulta de
situação na SEFAZ que confirmam.
"""
import base64
import hashlib
import re
import xml.etree.ElementTree as ET

from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding

from apps.inbound_nfe.services.signer import XMLDSIG_NS

_DS = f"{{{XMLDSIG_NS}}}"
_ALGORITMOS = {"rsa-sha1": hashes.SHA1, "rsa-sha256": hashes.SHA256}
_XMLNS = re.compile(r"""\sxmlns(?::([\w.-]+))?\s*=\s*["']([^"']*)["']""")


class AssinaturaInvalida(ValueError):
    """O XML foi alterado depois de assinado, ou a assinatura não abre."""


def _trecho(xml, nome):
    achado = re.search(rf"<((?:[\w.-]+:)?{nome})(?=[\s>])[^>]*>", xml)
    fim = xml.find(f"</{achado.group(1)}>", achado.end()) if achado else -1
    if fim < 0:
        raise AssinaturaInvalida(f"O XML não tem o elemento {nome} completo.")
    return achado.start(), xml[achado.start(): fim + len(achado.group(1)) + 3]


def _namespaces_herdados(xml, inicio):
    """Os `xmlns` das tags ainda abertas antes de `inicio`.

    Acima do `<NFe>` só vale o padrão (sem prefixo): o envelope `nfeProc` foi
    posto depois de assinar, e o que ele declara a mais não foi assinado.
    """
    pilha = []
    antes = re.sub(r"<!--.*?-->|<\?.*?\?>", "", xml[:inicio], flags=re.S)
    for tag in re.finditer(r"<(/?)([^\s>/]+)([^>]*?)(/?)>", antes):
        if tag.group(1):
            pilha.pop()
        elif not tag.group(4):
            nome = tag.group(2).split(":")[-1]
            if nome == "NFe":
                pilha = [{p: uri for p, uri in nivel.items() if not p} for nivel in pilha]
            pilha.append(dict(_XMLNS.findall(tag.group(3))))
    herdados = {}
    for nivel in pilha:
        herdados.update(nivel)
    return herdados


def _canonico(xml, nome):
    """C14N 1.0 (inclusiva) do elemento, como a NF-e assina.

    `ET.canonicalize` é a 2.0, que descarta prefixo declarado e não usado. A
    1.0 os mantém no elemento assinado: `<NFe xmlns:xsi=...>` é comum, e sem
    repor o `xmlns:xsi` uma nota legítima pareceria adulterada.
    """
    inicio, trecho = _trecho(xml, nome)
    abertura = trecho[: trecho.index(">") + 1]
    proprios = dict(_XMLNS.findall(abertura))
    escopo = {**_namespaces_herdados(xml, inicio), **proprios}
    faltam = "".join(f' xmlns{":" + p if p else ""}="{uri}"' for p, uri in escopo.items() if p not in proprios)
    corte = re.match(r"<[^\s>]+", trecho).end()
    canonico = ET.canonicalize(trecho[:corte] + faltam + trecho[corte:])

    fim = canonico.index(">")
    cabeca, nome_da_tag = canonico[:fim], re.match(r"<[^\s>]+", canonico).group()
    atributos = _XMLNS.sub("", cabeca[len(nome_da_tag):])
    declarados = "".join(f' xmlns{":" + p if p else ""}="{escopo[p]}"' for p in sorted(escopo))
    return (nome_da_tag + declarados + atributos + canonico[fim:]).encode("utf-8")


def _campo(raiz, nome):
    no = raiz.find(f".//{_DS}{nome}")
    if no is None or not (no.text or "").strip():
        raise AssinaturaInvalida(f"A assinatura da nota está sem {nome}.")
    return "".join(no.text.split())


def conferir_assinatura(xml):
    """`True` válida, `False` sem assinatura; levanta `AssinaturaInvalida`."""
    raiz = ET.fromstring(xml)
    if raiz.find(f".//{_DS}Signature") is None:
        return False
    metodo = raiz.find(f".//{_DS}SignatureMethod")
    algoritmo = _ALGORITMOS.get((metodo.get("Algorithm") if metodo is not None else "").rsplit("#", 1)[-1])
    if algoritmo is None:
        raise AssinaturaInvalida("A nota usa um algoritmo de assinatura desconhecido.")
    digest = _campo(raiz, "DigestValue")
    resumo = hashlib.sha256 if algoritmo is hashes.SHA256 else hashlib.sha1
    if base64.b64encode(resumo(_canonico(xml, "infNFe")).digest()).decode() != digest:
        raise AssinaturaInvalida(
            "O conteúdo deste XML foi alterado depois da assinatura. Peça o arquivo original ao fornecedor.")
    try:
        certificado = x509.load_der_x509_certificate(base64.b64decode(_campo(raiz, "X509Certificate")))
        certificado.public_key().verify(
            base64.b64decode(_campo(raiz, "SignatureValue")), _canonico(xml, "SignedInfo"),
            padding.PKCS1v15(), algoritmo())
    except InvalidSignature:
        raise AssinaturaInvalida("A assinatura digital da nota não confere.") from None
    except (ValueError, TypeError, AttributeError) as exc:
        raise AssinaturaInvalida(f"Não foi possível conferir a assinatura da nota: {exc}") from exc
    return True


def digest_da_nota(xml):
    no = ET.fromstring(xml).find(f".//{_DS}DigestValue")
    return "".join((no.text or "").split()) if no is not None else ""
