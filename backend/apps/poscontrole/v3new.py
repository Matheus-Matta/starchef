"""A V3New da POS Controle: pedidos, cardápio e controle de impressão.

Ela NÃO tem produtos nem vendas (esses ficam na V2New). E a documentação
pública dela não serve para escrever o envio: todo endpoint de `pedidos/*` e
`poscardapio/*` traz a descrição e o exemplo de "Combos"/produto, copiados, e
nenhum traz o corpo da requisição — `pedidos/newPrint` inclusive. Montar esse
corpo por palpite seria falhar calado em produção.

Por isso aqui só se LÊ: o botão "Testar V3New" entra com as mesmas credenciais
e guarda, por endpoint, o que a loja real respondeu (`Integracao.amostras_v3`).
Com o formato à vista, o envio (`/pedidos/newItem`, `/pedidos/newPrint`,
`/poscardapio/updPedidos`) se escreve sobre o que existe, não sobre o exemplo.
Ver `docs/INTEGRACAO_POSCONTROLE.md` §4.
"""
from django.utils import timezone

from apps.poscontrole.cliente import Cliente, PosControleErro
from apps.poscontrole.models import Integracao

#: Os GET da V3New que dizem o formato dos pedidos sem mexer em nada na loja.
LEITURAS = ("/poscardapio/lstPedidos", "/prtcontrol/listPedidos")
#: Registros guardados por endpoint: o bastante para ver o formato.
AMOSTRA = 5


def ler_amostras(integracao, *, cliente=None):
    """Devolve `{endpoint: resumo}` e grava a resposta de cada um."""
    cliente = cliente or Cliente(integracao, versao="v3New")
    amostras, resumo = {}, {}
    for caminho in LEITURAS:
        quando = timezone.now().isoformat()
        try:
            resposta = cliente.listar(caminho)
        except PosControleErro as falha:
            amostras[caminho] = {"lida_em": quando, "erro": str(falha)[:1000]}
            resumo[caminho] = str(falha)[:300]
            continue
        registros = resposta if isinstance(resposta, list) else [resposta]
        amostras[caminho] = {"lida_em": quando, "total": len(registros), "resposta": registros[:AMOSTRA]}
        resumo[caminho] = f"{len(registros)} registro(s)"
    Integracao.all_objects.filter(pk=integracao.pk).update(amostras_v3=amostras)
    return resumo
