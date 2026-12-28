"""O lançamento de comanda REPASSADO por outro caixa da loja (StarChef Desktop, doc 10, seção 8; Entrega 7).

Sem internet, os PDVs da loja combinam quem cobra cada comanda; quem cobra pode ter itens lançados em outro caixa que
desligou antes de mandá-los à nuvem. Ele repassa o lançamento com `origem`: a instalação de quem lançou e o evento
assinado pela chave da REDE daquela instalação (a que o terminal reporta em /pdv-terminals/report/). Conferida a
assinatura, o item é gravado com o autor original (o operador do caixa de origem) e o repasse fica na auditoria.
Quando o caixa de origem voltar e mandar o dele, é o mesmo id: o StarChef devolve a mesma anotação (sem duplicar).

A assinatura é Ed25519 sobre "starchef-lan-v1\\n" + JSON canônico (chaves em ordem, sem espaços) dos campos do evento:
o mesmo que o desktop monta (`src/main/lan/channel.ts`, `signObject`).
"""
import base64
import binascii
import json
from decimal import Decimal, InvalidOperation

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError

CAMPOS = ("origin", "seq", "rev", "type", "command", "item", "payload", "state", "at")


def _canonico(dados):
    return json.dumps(dados, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def _milesimos(quantidade):
    try:
        return int((Decimal(str(quantidade)) * 1000).to_integral_value())
    except (InvalidOperation, OverflowError, TypeError, ValueError):
        return None


def conferir(command, origem, *, item_id, product_id, quantity):
    """Devolve (autor, terminal de origem) ou recusa. `origem`: {"terminal", "evento"} vindo do caixa que repassa."""
    from apps.payments.models import PdvTerminal

    if not isinstance(origem, dict) or not isinstance(origem.get("evento"), dict):
        raise ValidationError("Repasse sem o evento do caixa de origem.")
    instalacao = str(origem.get("terminal") or "")
    terminal = PdvTerminal.all_objects.filter(account=command.account, installation_id=instalacao, is_active=True,
                                              revoked_at__isnull=True, deleted_at__isnull=True).first()
    if terminal is None or not terminal.lan_public_key:
        raise ValidationError("O caixa de origem do repasse não está ativo nesta conta (ou ainda não mandou a chave da rede).")
    evento = origem["evento"]
    try:
        assinatura = base64.b64decode(str(evento.get("sig") or ""), validate=True)
        chave = Ed25519PublicKey.from_public_bytes(base64.b64decode(terminal.lan_public_key, validate=True))
        chave.verify(assinatura, b"starchef-lan-v1\n" + _canonico({k: evento.get(k) for k in CAMPOS}))
    except (binascii.Error, ValueError, InvalidSignature):
        raise ValidationError("A assinatura do repasse não confere com a chave do caixa de origem.") from None
    payload = evento.get("payload") if isinstance(evento.get("payload"), dict) else {}
    if (evento.get("origin") != instalacao or evento.get("type") != "items" or str(evento.get("command")) != str(command.pk)
            or str(evento.get("item")) != str(item_id) or str(payload.get("productId")) != str(product_id)
            or payload.get("qtyMilli") != _milesimos(quantity)):
        raise ValidationError("O repasse não é deste lançamento (comanda, item, produto ou quantidade diferentes).")
    autor = None
    if payload.get("operator"):
        try:
            autor = get_user_model().objects.filter(pk=payload["operator"], profile__account=command.account).first()
        except (ValueError, ValidationError):
            autor = None  # operador num formato que não é deste StarChef: grava como quem repassou
    return autor, terminal
