"""A venda que chegou da POS Controle vira pedido pago — ou fica com o motivo.

Toda venda que chega é registrada em `VendaRecebida`, importada ou não. A que
não entra (produto sem correspondência, forma de pagamento não configurada,
preço diferente) não some: aparece na lista com o motivo e o botão
"Reprocessar", depois de corrigido o cadastro.

O pedido nasce pela venda inteira, com tudo o que uma venda do PDV tem (itens,
recebimentos, baixa de estoque, cozinha), mas sem gaveta e sem NFC-e: a
POS Controle cobrou e emitiu.

O dinheiro que entrou é o que a POS diz. Se ela cobrou diferente do que o
StarChef calcula para os mesmos itens, a diferença entra como desconto (cobrou
menos: desconto dado lá, ou preço que subiu aqui depois da venda) ou como taxa
de serviço (cobrou mais: os 10% do garçom), e fica em `VendaRecebida.ajuste`.
Antes a venda parava com erro e nenhum "Reprocessar" resolvia: o StarChef
calculava o mesmo total de novo, para sempre.
"""
from decimal import Decimal

from django.db import transaction

from apps.poscontrole.models import VendaRecebida
from apps.poscontrole.venda_formato import VendaInvalida, id_da_venda, total_pago, vendas_do_corpo
from apps.poscontrole.venda_pedido import montar


def receber_corpo(integracao, corpo, origem):
    """Cada venda do corpo, importada ou registrada com erro. Formato errado
    (nem dá para saber qual venda é) sobe como `VendaInvalida`."""
    return [importar(integracao, venda, origem) for venda in vendas_do_corpo(corpo)]


def importar(integracao, venda, origem):
    venda_id = id_da_venda(venda)
    with transaction.atomic():
        # A trava é a linha única (integração, venda): o webhook e a busca com a
        # mesma venda se enfileiram aqui, e o segundo já a encontra importada.
        registro, _ = VendaRecebida.all_objects.select_for_update().get_or_create(
            integracao=integracao, venda_id=venda_id,
            defaults={"account_id": integracao.account_id, "restaurant_id": integracao.restaurant_id,
                      "situacao": VendaRecebida.SITUACAO_ERRO, "origem": origem, "dados": venda})
        # Já importada, ou cancelada na POS: nada a fazer. A com erro tenta de
        # novo, com o que chegou agora.
        registro.tentada_agora = registro.situacao == VendaRecebida.SITUACAO_ERRO
        if not registro.tentada_agora:
            return registro
        registro.dados, registro.origem = venda, origem
        _tentar(integracao, registro)
        return registro


def reprocessar(registro):
    """O botão da lista: a mesma venda guardada, depois de corrigir o cadastro."""
    with transaction.atomic():
        registro = VendaRecebida.all_objects.select_for_update().select_related("integracao").get(pk=registro.pk)
        if registro.situacao == VendaRecebida.SITUACAO_ERRO:
            registro.origem = VendaRecebida.ORIGEM_REPROCESSO
            _tentar(registro.integracao, registro)
        return registro


def _tentar(integracao, registro):
    from django.core.exceptions import ValidationError

    from apps.orders.venda_inteira import VendaEmConflito
    from apps.payments.recebimento_por_uuid import RecebimentoEmConflito

    registro.tentativas += 1
    try:
        registro.total = total_pago(registro.dados)
        registro.vendida_em = str(registro.dados.get("DatetimeSale") or "")[:40]
        if integracao.operador_id is None:
            raise VendaInvalida("Escolha o operador da integração: é quem assina os pedidos importados.")
        with transaction.atomic():
            pedido, registro.ajuste = _gravar(integracao, registro)
    except (ValidationError, VendaEmConflito, RecebimentoEmConflito) as falha:
        registro.situacao, registro.pedido, registro.erro = VendaRecebida.SITUACAO_ERRO, None, _motivo(falha)
    else:
        registro.situacao, registro.pedido, registro.erro = VendaRecebida.SITUACAO_IMPORTADA, pedido, ""
    registro.save()


def _gravar(integracao, registro):
    """Devolve `(pedido, ajuste)`. O "total mudou" da venda inteira é desfeito
    pelo próprio `executar` (savepoint) e a venda vai de novo com o ajuste."""
    from apps.orders.conflitos import ConflitoComDestino

    dados = montar(integracao, registro.dados, registro.venda_id)
    try:
        return _executar(integracao, dados), Decimal("0.00")
    except ConflitoComDestino as falha:
        if falha.code_pdv != "total_mudou":
            raise
        ajuste = Decimal(falha.dados["expected_total"]) - Decimal(falha.dados["total"])
        # Taxa explícita nos dois casos: sem ela, o fechamento aplicaria a
        # taxa padrão do restaurante e o total voltaria a não bater.
        dados["close"] = ({"discount": str(-ajuste), "service_fee_enabled": False} if ajuste < 0
                          else {"service_fee_enabled": True, "service_fee": str(ajuste)})
        return _executar(integracao, dados), ajuste


def _executar(integracao, dados):
    from apps.orders.models import Order
    from apps.orders.venda_inteira import executar

    return executar(
        restaurant=integracao.restaurant, user=integracao.operador, dados=dados,
        responder=lambda pedido, _recebimentos, _nova: pedido, sem_gaveta=True,
        # O desconto foi dado (e liberado) na POS: aqui ele só é registrado,
        # em nome do operador que assina os pedidos da integração.
        autorizar_desconto=lambda: (True, integracao.operador, Order.AUTHORIZATION_OWN))


def _motivo(falha):
    mensagens = getattr(falha, "messages", None) or [str(falha)]
    return " ".join(str(m) for m in mensagens)[:2000]
