"""Vínculos de restaurante que se mantêm sozinhos (ver `core/vinculo_restaurantes.py`).

1. Cadastro reutilizável que nasce com dono nasce vinculado a ele — o mesmo
   que `signals.ensure_primary_restaurant_is_available` faz para o produto.
   Cobre seed, serviço e o viewset de uma vez só.
2. Estoque de um insumo mexeu num armazém do restaurante X: o insumo passa a
   ser do X também. Sem isso, a nota de entrada do B que caiu (pelo vínculo do
   fornecedor ou pelo EAN) num insumo só do A punha saldo no B que o gerente do
   B não enxergava nem na lista de insumos nem na posição de estoque.
3. Produto que vende no restaurante X leva junto a categoria e o perfil fiscal
   dele: o admin em "Todos" cadastrava o X-Burger do B na categoria que só o A
   tinha, e o PDV do B mostrava o produto sem categoria.
"""
from django.apps import apps
from django.db.models.signals import m2m_changed, post_save
from django.dispatch import receiver

from apps.core.vinculo_restaurantes import MODELS_COM_VINCULO, vincular_se_faltar


@receiver(post_save)
def vincular_ao_dono(sender, instance, created, raw=False, **kwargs):
    if created and not raw and sender._meta.label in MODELS_COM_VINCULO and instance.restaurant_id:
        vincular_se_faltar(sender, instance.pk, instance.restaurant_id)


@receiver(post_save, sender="stock.StockMovement")
def vincular_insumo_pelo_estoque(sender, instance, created, raw=False, **kwargs):
    if not created or raw or not instance.ingredient_id:
        return
    restaurant_id = apps.get_model("stock", "StockLocation")._base_manager.filter(
        pk=instance.location_id
    ).values_list("restaurant_id", flat=True).first()
    if restaurant_id:
        vincular_se_faltar(apps.get_model("menu", "Ingredient"), instance.ingredient_id, restaurant_id)


def _levar_cadastros_do_produto(produto_id):
    Product = apps.get_model("menu", "Product")
    produto = Product._base_manager.filter(pk=produto_id).values("category_id", "fiscal_profile_id").first()
    if not produto:
        return
    onde = Product.restaurants.through.objects.filter(product_id=produto_id).values_list("restaurant_id", flat=True)
    alvos = (
        (apps.get_model("menu", "ProductCategory"), produto["category_id"]),
        (apps.get_model("invoices", "FiscalProfile"), produto["fiscal_profile_id"]),
    )
    for restaurant_id in onde:
        for model, pk in alvos:
            if pk:
                vincular_se_faltar(model, pk, restaurant_id)


@receiver(post_save, sender="menu.Product")
def produto_salvo(sender, instance, raw=False, **kwargs):
    if not raw:
        _levar_cadastros_do_produto(instance.pk)


@receiver(m2m_changed, sender="menu.Product_restaurants")
def produto_ganhou_restaurante(sender, instance, action, reverse, pk_set, **kwargs):
    if action != "post_add":
        return
    for produto_id in (pk_set or []) if reverse else [instance.pk]:
        _levar_cadastros_do_produto(produto_id)
