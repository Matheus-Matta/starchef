"""O cupom em texto vira imagem para o card de impressão do Smart TEF.

Limites da documentação: PNG ou JPEG, até 450px de largura, 2000px de altura e
56000 bytes ANTES do base64; o base64 vai sem o prefixo `data:image/...`.
Texto longo é cortado em partes (uma impressão por parte), sempre em linha
inteira. A imagem é 1 bit (preto e branco): a bobina térmica não tem cinza, e
o PNG fica pequeno — um cupom inteiro cabe em poucos KB.
"""
import base64
import io

from PIL import Image, ImageDraw, ImageFont

LARGURA = 450
ALTURA_MAXIMA = 2000
BYTES_MAXIMOS = 56000
COLUNAS = 42  # `apps/printers/services.py::LARGURA_CUPOM`
MARGEM = 6

# A primeira que existir. O contêiner do backend instala `fonts-dejavu-core`
# (Dockerfile); `consola.ttf` é a do Windows de quem desenvolve.
FONTES = ("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", "DejaVuSansMono.ttf",
          "C:/Windows/Fonts/consola.ttf")


def _fonte():
    for caminho in FONTES:
        for tamanho in range(22, 9, -1):
            try:
                fonte = ImageFont.truetype(caminho, tamanho)
            except OSError:
                break
            if fonte.getlength("M" * COLUNAS) <= LARGURA - 2 * MARGEM:
                return fonte
    # Sem fonte nenhuma instalada ainda imprime (feio, mas imprime).
    return ImageFont.load_default()


def _altura_da_linha(fonte):
    caixa = fonte.getbbox("Ág")
    return (caixa[3] - caixa[1]) + 6


def _png(linhas, fonte, altura_linha):
    imagem = Image.new("1", (LARGURA, 2 * MARGEM + altura_linha * max(len(linhas), 1)), 1)
    desenho = ImageDraw.Draw(imagem)
    for n, linha in enumerate(linhas):
        desenho.text((MARGEM, MARGEM + n * altura_linha), linha, font=fonte, fill=0)
    saida = io.BytesIO()
    imagem.save(saida, format="PNG", optimize=True)
    return saida.getvalue()


def imagens_do_texto(texto):
    """Lista de PNG em base64, na ordem: cada um é uma impressão."""
    fonte = _fonte()
    altura_linha = _altura_da_linha(fonte)
    por_parte = (ALTURA_MAXIMA - 2 * MARGEM) // altura_linha
    linhas = [linha[:COLUNAS] for linha in (texto or "").splitlines()] or [""]
    partes = []
    while linhas:
        bloco, linhas = linhas[:por_parte], linhas[por_parte:]
        dados = _png(bloco, fonte, altura_linha)
        # Defesa: 1 bit dificilmente passa de 56 KB, mas o Smart TEF recusaria
        # o card inteiro. Mais curto, e o resto volta para a fila.
        while len(dados) > BYTES_MAXIMOS and len(bloco) > 1:
            metade = len(bloco) // 2
            linhas, bloco = bloco[metade:] + linhas, bloco[:metade]
            dados = _png(bloco, fonte, altura_linha)
        partes.append(base64.b64encode(dados).decode("ascii"))
    return partes
