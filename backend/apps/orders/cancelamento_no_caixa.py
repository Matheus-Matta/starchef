"""O CAIXA tira o item sem a senha: a mesma regra da comanda e do pedido.

Cobrando com o cliente na frente, o operador cancela o item que o cliente
desistiu. O prazo do restaurante é para o salão não sumir com prato feito, não
para travar a conferência da conta. O sinal (`checkout`) sozinho não vale —
qualquer cliente o manda; quem libera é o caixa ABERTO de quem pede. Ver
`restaurants.views.CommandViewSet.void_item`, que faz o mesmo na comanda.

O StarChef Desktop cancela pela fila (a operação não espera a rede): sem isto,
o cancelamento do item da mesa passado o prazo era recusado aqui depois de o
item já ter saído da conta e da cozinha no terminal.
"""


def liberado_no_caixa(request, restaurant):
    from apps.payments.services import get_open_cash_register

    return bool(request.data.get("checkout")) and (
        get_open_cash_register(restaurant, user=request.user) is not None
    )
