"""Envia à POS Controle os produtos do restaurante, e os grupos deles.

O grupo vai antes porque o produto aponta para o id que a POS deu ao grupo.
Cada registro guarda o hash do que foi enviado (`Vinculo.assinatura`): a rodada
periódica manda só o que mudou, e a POS não recebe o catálogo inteiro a cada
15 minutos.

A rodada inteira roda com a integração travada: a do botão "Enviar agora" e a
do agendamento, juntas, mandariam o mesmo produto novo duas vezes, e a POS
criaria dois (o produto novo ainda não tem o id dela para ser atualizado).
"""
from celery.exceptions import SoftTimeLimitExceeded
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.menu.models import Product
from apps.poscontrole import catalogo_corpo as corpo
from apps.poscontrole.catalogo_casar import casar_com_a_pos
from apps.poscontrole.cliente import PRODUTOS_POR_ENVIO, Cliente, PosControleErro
from apps.poscontrole.models import Integracao, Vinculo


def enviar_catalogo(integracao, *, cliente=None, forcar=False, sincronizar=False):
    """Devolve `{"grupos": n, "produtos": n, "sem_mudanca": n, "ja_existiam": n}`.

    `sincronizar` é o botão "Sincronizar produtos": casa antes com o que já
    existe na POS (`catalogo_casar`) e manda tudo, mudado ou não.
    """
    with transaction.atomic():
        # `no_key`: a trava comum também segura quem grava uma linha LIGADA à integração, e a
        # venda do webhook e a cobrança na maquininha esperavam o catálogo inteiro terminar.
        travada = Integracao.all_objects.select_for_update(no_key=True).get(pk=integracao.pk)
        interrompida = None
        try:
            resumo = _enviar(travada, cliente or Cliente(travada), forcar or sincronizar, sincronizar)
        except (PosControleErro, SoftTimeLimitExceeded) as falha:
            # Sobe só DEPOIS de gravar: desfazer aqui apagaria os ids dos lotes que a POS já
            # aceitou, e a próxima rodada criaria esses produtos de novo lá.
            interrompida = falha
            travada.ultimo_erro = (str(falha) or "O envio passou do tempo; a próxima rodada continua.")[:2000]
        else:
            travada.ultimo_envio_em, travada.ultimo_erro = timezone.now(), ""
        travada.save(update_fields=["ultimo_envio_em", "ultimo_erro", "updated_at"])
    if interrompida is not None:
        raise interrompida
    return resumo


def _produtos(integracao):
    vinculados = Vinculo.objects.filter(integracao=integracao, tipo=Vinculo.TIPO_PRODUTO).values("local_id")
    # O apagado com vínculo vai uma última vez, inativo: senão segue à venda na POS.
    return list(
        Product.all_objects.filter(account_id=integracao.account_id, restaurants=integracao.restaurant_id)
        .filter(Q(deleted_at__isnull=True) | Q(pk__in=vinculados))
        .exclude(item_type__in=corpo.NAO_VENDAVEIS)
        .select_related("category", "fiscal_profile").distinct().order_by("name")
    )


def _enviar(integracao, cliente, forcar, sincronizar=False):
    from apps.core.tenant import tenant_context
    from apps.promotions.pricing import primar

    with tenant_context(integracao.account):
        produtos = _produtos(integracao)
        # A disputa de promoções numa consulta só, e para ESTE restaurante.
        primar(produtos, restaurant_id=integracao.restaurant_id)
        vinculos = {(v.tipo, v.local_id): v for v in Vinculo.objects.filter(integracao=integracao)}
        categorias = {p.category_id: p.category for p in produtos if p.category_id}
        ja_existiam = (casar_com_a_pos(cliente, integracao, vinculos, produtos, categorias.values())
                       if sincronizar else 0)
        grupos = _rodada(
            cliente, integracao, vinculos, Vinculo.TIPO_GRUPO, categorias.values(),
            lambda cat, ext: corpo.corpo_do_grupo(integracao, cat, ext),
            "/productgroups", ("ProductGroup", "Name", "ProductGroupID"), lambda cat: cat.name[:60], forcar)

        def do_produto(produto, ext):
            grupo = vinculos.get((Vinculo.TIPO_GRUPO, produto.category_id))
            return corpo.corpo_do_produto(
                integracao, produto, externo_id=ext, grupo_externo=getattr(grupo, "externo_id", ""))

        enviados = _rodada(
            cliente, integracao, vinculos, Vinculo.TIPO_PRODUTO, produtos, do_produto,
            "/products", ("Product", "InternalCode", "ProductID"), lambda p: p.internal_code, forcar)
    return {"grupos": grupos, "produtos": enviados, "ja_existiam": ja_existiam,
            "sem_mudanca": len(produtos) + len(categorias) - grupos - enviados}


def _rodada(cliente, integracao, vinculos, tipo, registros, montar, caminho, chaves, chave_local, forcar):
    """Monta, filtra o que mudou e envia de 20 em 20. Devolve quantos foram."""
    pendentes = []
    for registro in registros:
        vinculo = vinculos.get((tipo, registro.pk))
        dados = montar(registro, getattr(vinculo, "externo_id", ""))
        hash_ = corpo.assinatura(dados)
        if forcar or vinculo is None or vinculo.assinatura != hash_:
            pendentes.append((registro, dados, hash_))
    for inicio in range(0, len(pendentes), PRODUTOS_POR_ENVIO):
        lote = pendentes[inicio:inicio + PRODUTOS_POR_ENVIO]
        devolvidos = corpo.ids_devolvidos(cliente.enviar(caminho, [d for _, d, _ in lote]), *chaves)
        for registro, _, _ in lote:
            vinculo = vinculos.get((tipo, registro.pk)) or Vinculo(
                integracao=integracao, tipo=tipo, local_id=registro.pk)
            vinculo.externo_id = devolvidos.get(str(chave_local(registro))) or vinculo.externo_id
            # O hash do corpo JÁ com o id que a POS deu: é o que a próxima
            # rodada vai montar. Com o hash do envio (id vazio), todo produto
            # novo parecia mudado e ia de novo a cada rodada.
            vinculo.assinatura = corpo.assinatura(montar(registro, vinculo.externo_id))
            vinculo.save()
            vinculos[(tipo, registro.pk)] = vinculo
    return len(pendentes)
