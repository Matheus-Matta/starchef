"""Antes do "Sincronizar produtos": liga ao StarChef o que já existe na POS.

O envio decide entre criar e atualizar pelo id da POS guardado no `Vinculo`.
O produto cadastrado direto na POS (ou enviado antes de o vínculo existir) não
tem esse id aqui, e sem casar a POS ganharia um segundo Refrigerante. O produto
casa pelo código interno e, se não achar, pelo código de barras; o grupo, pelo
nome.

Um id já guardado nunca é trocado nem apagado: se a listagem da POS vier
incompleta, apagar ids faria a sincronização duplicar o catálogo inteiro.
"""
from apps.poscontrole.models import Vinculo


def _normal(texto):
    return str(texto or "").strip().casefold()


def _indice(resposta, chave, campo_id, campos):
    """`{(campo, valor normalizado): id da POS}`; o primeiro de cada valor vale."""
    indice = {}
    for registro in resposta if isinstance(resposta, list) else []:
        dados = registro.get(chave) if isinstance(registro, dict) else None
        externo = str((dados or {}).get(campo_id) or "").strip() if isinstance(dados, dict) else ""
        if not externo:
            continue
        for campo in campos:
            valor = _normal(dados.get(campo))
            if valor:
                indice.setdefault((campo, valor), externo)
    return indice


def _casar(integracao, vinculos, tipo, registros, indice, chaves_locais):
    usados = {v.externo_id for (t, _), v in vinculos.items() if t == tipo and v.externo_id}
    casados = 0
    for registro in registros:
        vinculo = vinculos.get((tipo, registro.pk))
        if vinculo is not None and vinculo.externo_id:
            continue
        achado = next((indice[c] for c in chaves_locais(registro)
                       if c in indice and indice[c] not in usados), "")
        if not achado:
            continue
        vinculo = vinculo or Vinculo(integracao=integracao, tipo=tipo, local_id=registro.pk)
        vinculo.externo_id, vinculo.assinatura = achado, ""
        vinculo.save()
        vinculos[(tipo, registro.pk)] = vinculo
        usados.add(achado)
        casados += 1
    return casados


def casar_com_a_pos(cliente, integracao, vinculos, produtos, categorias):
    """Preenche `vinculos` com os ids que a POS já tem. Devolve quantos casou."""
    grupos = _indice(cliente.listar("/productgroups"), "ProductGroup", "ProductGroupID", ("Name",))
    itens = _indice(cliente.listar("/products"), "Product", "ProductID", ("InternalCode", "BarCode"))
    casados = _casar(integracao, vinculos, Vinculo.TIPO_GRUPO, categorias, grupos,
                     lambda cat: [("Name", _normal(cat.name[:60]))])
    return casados + _casar(
        integracao, vinculos, Vinculo.TIPO_PRODUTO, produtos, itens,
        lambda p: [("InternalCode", _normal(p.internal_code)),
                   ("BarCode", _normal(p.ean)), ("BarCode", _normal(p.gtin))])
