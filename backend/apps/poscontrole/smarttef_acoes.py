"""Os botões do cadastro: configurar o webhook e testar as credenciais."""
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response

from apps.poscontrole.models import novo_token_do_webhook
from apps.poscontrole.smarttef_cliente import ClienteSmartTef, SmartTefErro


def _sem_credencial(integracao):
    if integracao.smarttef_token and integracao.smarttef_chave:
        return None
    return Response({"detail": "Preencha o token da loja e o Gateway Token do Smart TEF e salve."},
                    status=status.HTTP_400_BAD_REQUEST)


def configurar_webhook(integracao, request, *, novo_segredo=False, cliente=None):
    """`manager/store/update` com o NOSSO endereço e o Bearer que ele devolve.
    `novo_segredo`: o endereço vazou — o antigo para de valer na hora."""
    recusa = _sem_credencial(integracao)
    if recusa:
        return recusa
    if novo_segredo:
        integracao.smarttef_segredo = novo_token_do_webhook()
    url = request.build_absolute_uri(reverse("smarttef-webhook", kwargs={"segredo": integracao.smarttef_segredo}))
    try:
        (cliente or ClienteSmartTef(integracao)).configurar_webhook(url, integracao.smarttef_segredo)
    except SmartTefErro as falha:
        return Response({"detail": str(falha)}, status=status.HTTP_502_BAD_GATEWAY)
    # Só grava o segredo novo depois que o Smart TEF aceitou o endereço novo:
    # antes disso, trocar aqui derrubaria os avisos do endereço que ainda vale.
    if novo_segredo:
        integracao.save(update_fields=["smarttef_segredo", "updated_at"])
    return Response({"ok": True, "url": url})


def testar_smarttef(integracao, cliente=None):
    """Lista as cobranças das últimas 24h: prova token e chave sem cobrar nada."""
    recusa = _sem_credencial(integracao)
    if recusa:
        return recusa
    try:
        cobrancas = (cliente or ClienteSmartTef(integracao)).listar_cobrancas(timezone.localtime())
    except SmartTefErro as falha:
        return Response({"detail": str(falha)}, status=status.HTTP_502_BAD_GATEWAY)
    lista = cobrancas.get("data", cobrancas) if isinstance(cobrancas, dict) else cobrancas
    return Response({"ok": True, "cobrancas_24h": len(lista) if isinstance(lista, list) else 0})
