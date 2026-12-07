"""O cupom vira PNG dentro dos limites do Smart TEF (450px, 2000px, 56 KB)."""
import base64
import io

from PIL import Image

from apps.poscontrole.smarttef_imagem import ALTURA_MAXIMA, BYTES_MAXIMOS, LARGURA, imagens_do_texto


def _abrir(b64):
    dados = base64.b64decode(b64)
    return dados, Image.open(io.BytesIO(dados))


def test_cupom_curto_vira_um_png_de_450px_sem_prefixo_data_uri():
    partes = imagens_do_texto("RESTAURANTE\nX-Burger      25,00\nTOTAL         25,00")
    assert len(partes) == 1 and not partes[0].startswith("data:")
    dados, imagem = _abrir(partes[0])
    assert imagem.format == "PNG" and imagem.width == LARGURA
    assert len(dados) <= BYTES_MAXIMOS


def test_cupom_longo_e_dividido_em_partes_de_no_maximo_2000px():
    """Um pedido de 300 linhas passaria de 2000px: o Smart TEF recusaria o card."""
    partes = imagens_do_texto("\n".join(f"Item {n:03d}            1 x 10,00" for n in range(300)))
    assert len(partes) > 1
    for parte in partes:
        dados, imagem = _abrir(parte)
        assert imagem.height <= ALTURA_MAXIMA and len(dados) <= BYTES_MAXIMOS
