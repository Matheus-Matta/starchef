"""O que está valendo em cada terminal do StarChef Desktop: `POST /pdv-terminals/report/` (doc 10 do desktop, seção 9).

O caixa conta, ao entrar, ao sincronizar e a cada 15 minutos: as versões (app e Comunicador Fiscal), a revisão das
regras da loja que aplicou (o `updated_at` do restaurante e da configuração fiscal que baixou), quem emite a nota
ali, a validade do A1, o que falta enviar e o motivo de algum bloqueio. A tela de terminais compara com o cadastro de
agora e diz se as regras estão em dia. Vai junto a chave pública da rede local (Ed25519): é por ela que os caixas
da loja se reconhecem na LAN sem internet (o desktop baixa a lista de terminais ativos com as chaves).

Nada aqui recusa a operação do caixa: é informação. Campo fora do formato é ignorado.
"""
import base64
import binascii
import ipaddress

from django.utils import timezone
from django.utils.dateparse import parse_datetime

TEXTOS = {"app_version": 40, "communicator_version": 40, "restaurant_rules": 40, "fiscal_rules": 40,
          "certificate_until": 40, "blocked_reason": 300}
EMISSOES = {"terminal", "cloud", "none"}


def chave_da_rede(texto):
    """Ed25519 crua (32 bytes) em base64; senão None."""
    try:
        bruta = base64.b64decode(str(texto or ""), validate=True)
    except (binascii.Error, ValueError):
        return None
    return base64.b64encode(bruta).decode() if len(bruta) == 32 else None


def endereco_da_rede(endereco, porta):
    """IP privado da loja e porta TCP; outra coisa (IP público, loopback, nome) não vai à lista dos colegas."""
    try:
        ip = ipaddress.ip_address(str(endereco or ""))
    except ValueError:
        return None
    if not ip.is_private or ip.is_loopback or ip.is_link_local or type(porta) is not int or not 1024 <= porta <= 65535:
        return None
    return {"address": str(ip), "port": porta}


def limpar(dados):
    """Só os campos conhecidos, cada um no seu formato."""
    dados = dados if isinstance(dados, dict) else {}
    relatorio = {k: str(dados[k])[:n] for k, n in TEXTOS.items() if isinstance(dados.get(k), str) and dados[k]}
    if dados.get("emission") in EMISSOES:
        relatorio["emission"] = dados["emission"]
    if type(dados.get("pending")) is int and 0 <= dados["pending"] <= 1_000_000:
        relatorio["pending"] = dados["pending"]
    lan = endereco_da_rede(dados.get("lan_address"), dados.get("lan_port"))
    if lan:
        relatorio["lan"] = lan
    return relatorio


def _mesmo_instante(texto, valor):
    instante = parse_datetime(texto) if isinstance(texto, str) else None
    return instante is not None and valor is not None and instante == valor


def _fiscal_da_loja(terminal, lidas):
    """O `updated_at` da configuração da NFC-e. `lidas` evita uma consulta por terminal na lista."""
    chave = (terminal.account_id, terminal.restaurant_id)
    if chave not in lidas:
        from apps.invoices.models import FiscalConfig

        lidas[chave] = (FiscalConfig.objects.filter(
            account_id=terminal.account_id, restaurant_id=terminal.restaurant_id, is_active=True, document_model="65")
            .order_by("-updated_at").values_list("updated_at", flat=True).first())
    return lidas[chave]


def situacao_das_regras(terminal, lidas=None):
    """`em_dia`, `desatualizado` ou `sem_relatorio`, com o que falta (para a tela de terminais)."""
    relatorio = terminal.report or {}
    if not terminal.reported_at or not relatorio:
        return "sem_relatorio", ""
    restaurante = terminal.restaurant
    if restaurante is None:
        return "sem_relatorio", "Terminal ainda sem restaurante."
    if not _mesmo_instante(relatorio.get("restaurant_rules"), restaurante.updated_at):
        return "desatualizado", "O caixa ainda não aplicou a última mudança do cadastro do restaurante."
    fiscal = _fiscal_da_loja(terminal, {} if lidas is None else lidas)
    if fiscal is not None and relatorio.get("fiscal_rules") and not _mesmo_instante(relatorio["fiscal_rules"], fiscal):
        return "desatualizado", "O caixa ainda não aplicou a última mudança da configuração fiscal."
    return "em_dia", ""


def registrar(terminal, dados, pode_trocar_chave=False):
    """Grava o relatório. A chave da rede: a primeira vem de quem estiver no caixa; TROCAR (PDV reinstalado) só com
    gerente ou administrador logado nele — senão qualquer login da conta se passaria pelo terminal na rede da loja.
    Devolve (chave anterior trocada, chave recusada)."""
    campos = ["report", "reported_at"]
    terminal.report = limpar(dados)
    terminal.reported_at = timezone.now()
    chave = chave_da_rede((dados or {}).get("lan_public_key")) if isinstance(dados, dict) else None
    anterior, recusada = terminal.lan_public_key, None
    if chave and chave != anterior:
        if not anterior or pode_trocar_chave:
            terminal.lan_public_key = chave
            campos.append("lan_public_key")
        else:
            recusada = chave
    terminal.save(update_fields=[*campos, "updated_at"])
    return (anterior if chave and anterior and chave != anterior and not recusada else None), recusada
