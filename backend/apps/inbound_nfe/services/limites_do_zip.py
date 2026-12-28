"""Até onde um ZIP de notas pode crescer ao abrir.

O envio já é limitado a 25 MB, mas isso é o tamanho COMPACTADO: um ZIP de
poucos KB pode abrir em gigabytes e derrubar o worker.
"""
from apps.inbound_nfe.services.validacao_do_xml import XmlRecusado

MAX_NOTAS = 500
MAX_POR_NOTA = 5 * 1024 * 1024
MAX_ABERTO = 200 * 1024 * 1024


def xmls_do_zip(pacote):
    """Os nomes dos XMLs do pacote, já conferidos os limites."""
    notas = []
    for info in pacote.infolist():
        caminho = info.filename.replace("\\", "/")
        nome = caminho.split("/")[-1]
        if nome.lower().endswith(".xml") and not nome.startswith(".") and not caminho.startswith("__MACOSX"):
            notas.append(info)
    if len(notas) > MAX_NOTAS:
        raise XmlRecusado(f"O ZIP tem {len(notas)} notas; o máximo é {MAX_NOTAS} por arquivo.")
    if any(info.file_size > MAX_POR_NOTA for info in notas) or sum(i.file_size for i in notas) > MAX_ABERTO:
        raise XmlRecusado("O ZIP tem arquivos grandes demais para serem notas fiscais.")
    return [info.filename for info in notas]


def conferir_xml(xml):
    """NF-e não usa DOCTYPE; quem usa é ataque de expansão de entidades."""
    if "<!DOCTYPE" in xml[:2000].upper():
        raise XmlRecusado("Este arquivo não é um XML de nota fiscal.")
    return xml.lstrip("\ufeff")
