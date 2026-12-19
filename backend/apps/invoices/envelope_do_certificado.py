"""O A1 e a senha cifrados só para o Comunicador Fiscal de UM caixa (`?chave=` em desktop-certificate).

O comunicador de cada instalação tem uma chave X25519 própria; o StarChef Desktop manda a pública e repassa ao
comunicador o envelope que volta. O PDV nunca vê o arquivo nem a senha abertos. Construção do HPKE em modo base
(RFC 9180) com X25519, HKDF-SHA256 e AES-256-GCM — a mesma de `app/envelope.py` do app-fiscal-acbr, que abre:
chave = HKDF(X25519(efêmera, destino), salt = efêmera || destino, info = INFO). Os metadados (CNPJ, configuração,
terminal, validade e id) vão às claras e autenticados: trocar qualquer um faz a abertura falhar.
"""
import base64
import binascii
import json
import os
import time
import uuid

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

ALGORITMO = "x25519-hkdf-sha256-aes256gcm-v1"
INFO = b"starchef-a1-envelope-v1"
#: O caixa usa na hora; o comunicador recusa envelope vencido.
VALIDADE = 600


def chave_de_destino(texto):
    """A pública do comunicador (32 bytes em base64), ou None se não for uma."""
    try:
        bruta = base64.b64decode(str(texto or ""), validate=True)
        X25519PublicKey.from_public_bytes(bruta)
    except (binascii.Error, ValueError):
        return None
    return bruta if len(bruta) == 32 else None


def fechar(destino, cnpj, config_id, terminal, pfx_base64, senha, agora=None):
    """O envelope que só o comunicador dono de `destino` abre."""
    meta = {"cnpj": cnpj, "config": str(config_id), "terminal": terminal or "",
            "expira_em": int(time.time() if agora is None else agora) + VALIDADE, "id": str(uuid.uuid4())}
    efemera = X25519PrivateKey.generate()
    efemera_crua = efemera.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    segredo = efemera.exchange(X25519PublicKey.from_public_bytes(destino))
    chave = HKDF(algorithm=hashes.SHA256(), length=32, salt=efemera_crua + destino, info=INFO).derive(segredo)
    nonce = os.urandom(12)
    aad = json.dumps(meta, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    dados = AESGCM(chave).encrypt(nonce, json.dumps({"pfx_base64": pfx_base64, "senha": senha or ""}).encode(), aad)
    b64 = lambda b: base64.b64encode(b).decode()  # noqa: E731
    return {"v": 1, "algoritmo": ALGORITMO, "meta": meta, "efemera": b64(efemera_crua), "nonce": b64(nonce),
            "dados": b64(dados)}
