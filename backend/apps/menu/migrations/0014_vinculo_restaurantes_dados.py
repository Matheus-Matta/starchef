"""Liga cada cadastro reutilizável aos restaurantes que já o usam.

Categoria, adicional, insumo, fornecedor e perfil fiscal eram "da conta toda"
(`restaurant = NULL`). Agora a lista `restaurants` decide quem os vê
(`core/vinculo_restaurantes.py`), e um cadastro sem vínculo some para todo
mundo que não é admin. Por isso:

- o que não tinha dono ganha o restaurante MAIS ANTIGO da conta como dono e
  vínculo;
- o que já tinha dono fica com ele;
- e os dois ganham vínculo com todo restaurante que já os usa — produto
  vendido lá, ficha técnica, estoque, nota de entrada, pedido, promoção. Sem
  isso, o X-Burger vendido no A e no B perderia a categoria no PDV do B.

Roda igual na loja e na nuvem, sem gerar evento de sincronização (o ORM
histórico não dispara signal) e sem tocar `updated_at`: os dois lados
calculam o mesmo vínculo a partir dos mesmos dados.
"""
from collections import defaultdict

from django.db import migrations

ALVOS = (
    ("menu", "ProductCategory"),
    ("menu", "ProductAddon"),
    ("menu", "Ingredient"),
    ("stock", "Supplier"),
    ("invoices", "FiscalProfile"),
)


def _campos(model):
    return {campo.name for campo in model._meta.get_fields()}


def _usos(model):
    """{id do cadastro: {restaurantes que o usam}}, por todas as FKs que apontam para ele."""
    usos = defaultdict(set)

    def juntar(linhas):
        for alvo_id, restaurante_id in linhas:
            if alvo_id and restaurante_id:
                usos[alvo_id].add(restaurante_id)

    for relacao in model._meta.related_objects:
        origem = relacao.related_model
        if origem is model:
            continue  # categoria-pai: a filha não diz onde a mãe é usada
        nome = relacao.field.name
        linhas = origem._base_manager.filter(**{f"{nome}__isnull": False})
        campos = _campos(origem)
        if "restaurant" in campos:
            juntar(linhas.values_list(nome, "restaurant"))
        if "restaurants" in campos and origem._meta.get_field("restaurants").many_to_many:
            juntar(linhas.values_list(nome, "restaurants"))
        if origem._meta.label == "menu.RecipeItem":
            juntar(linhas.values_list(nome, "recipe__product__restaurants"))
    if "products" in _campos(model):  # o adicional vale onde o produto dele vende
        juntar(model._base_manager.values_list("id", "products__restaurants"))
    return usos


def vincular(apps, schema_editor):
    Restaurant = apps.get_model("restaurants", "Restaurant")
    mais_antigo = {}
    for conta_id, restaurante_id in (
        Restaurant._base_manager.filter(deleted_at__isnull=True)
        .order_by("account_id", "created_at", "id").values_list("account_id", "id")
    ):
        mais_antigo.setdefault(conta_id, restaurante_id)

    for app_label, nome in ALVOS:
        model = apps.get_model(app_label, nome)
        ligacao = model._meta.get_field("restaurants").remote_field.through
        coluna = f"{model._meta.model_name}_id"
        usos = _usos(model)
        novos = []
        for pk, conta_id, dono in model._base_manager.values_list("id", "account_id", "restaurant_id"):
            if dono is None:
                dono = mais_antigo.get(conta_id)
                if dono is None:
                    continue  # conta sem restaurante: não há a quem ligar
                model._base_manager.filter(pk=pk).update(restaurant_id=dono)
            for restaurante_id in usos.get(pk, set()) | {dono}:
                novos.append(ligacao(**{coluna: pk, "restaurant_id": restaurante_id}))
        ligacao.objects.bulk_create(novos, batch_size=1000, ignore_conflicts=True)


class Migration(migrations.Migration):
    dependencies = [
        ("menu", "0013_vinculo_restaurantes"),
        ("stock", "0011_vinculo_restaurantes"),
        ("invoices", "0020_vinculo_restaurantes"),
        ("restaurants", "0019_cancelar_sem_senha"),
        # As tabelas que apontam para os cadastros precisam estar no estado.
        ("inbound_nfe", "0010_reativa_insumos_presos_a_nfe"),
        ("cardapio_consumo", "0001_initial"),
        ("promotions", "0001_inicial"),
        ("orders", "0017_order_fiscal_by_terminal"),
    ]

    operations = [migrations.RunPython(vincular, migrations.RunPython.noop)]
