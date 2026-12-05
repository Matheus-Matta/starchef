"""Cadastro reutilizável vinculado a UM OU MAIS restaurantes.

Categoria, adicional, insumo, fornecedor e perfil fiscal eram "da conta toda"
(`restaurant = NULL`), e o gerente do Restaurante A via os cadastros do B.
Agora cada um carrega a lista `restaurants`, o mesmo desenho do produto, e
quem não é admin enxerga só o que está vinculado ao restaurante dele.
"Farinha" continua um registro só: vinculada ao A e ao B, aparece para os dois
— e o nome segue único na conta, sem a mesma farinha duplicada por unidade.

`restaurant` (o FK) vira o DONO: o primeiro restaurante a que o cadastro foi
ligado. Quem decide a visibilidade é a lista.
"""
from django.db import models
from django.db.models import Q

from apps.core.access import is_tenant_admin

CAMPO = "restaurants"
# Recorte de quem não é admin e não tem restaurante no perfil: não vê nada.
SEM_RESTAURANTE = "sem-restaurante"

# Explícito de propósito: `menu.Product` também tem `restaurants`, mas monta o
# próprio queryset, e outros models podem ganhar uma lista com outro sentido.
MODELS_COM_VINCULO = frozenset({
    "menu.ProductCategory",
    "menu.ProductAddon",
    "menu.Ingredient",
    "stock.Supplier",
    "invoices.FiscalProfile",
})


def restaurantes_vinculados(related_name):
    return models.ManyToManyField(
        "restaurants.Restaurant",
        blank=True,
        related_name=related_name,
        help_text="Restaurantes que usam este cadastro. Quem não é admin só vê os do próprio restaurante.",
    )


def tem_vinculo(model):
    return model._meta.label in MODELS_COM_VINCULO


def q_do_vinculo(restaurant_id):
    return Q(**{f"{CAMPO}__id": restaurant_id})


def restaurante_do_recorte(request):
    """De qual restaurante é o recorte desta leitura, ou None (= conta toda).

    Quem não é admin fica SEMPRE no restaurante do perfil, mesmo pedindo
    outro. O admin segue a barra lateral (`?restaurant=`, que o frontend manda
    em toda leitura); em "Todos os Restaurantes" não manda nada e vê o total.
    """
    if request is None:
        return None
    perfil = getattr(request.user, "profile", None)
    if not is_tenant_admin(request.user):
        return getattr(perfil, "restaurant_id", None) or SEM_RESTAURANTE
    return request.query_params.get("restaurant") or None


def restaurante_de_quem_cria(request, account_id):
    """Onde o cadastro novo nasce quando ninguém escolheu a lista.

    Ordem: o da barra lateral (só admin troca de unidade), o do perfil e, por
    fim, o mais antigo da conta — o admin em "Todos" não deixa o cadastro
    órfão (órfão ninguém fora do admin enxergaria).
    """
    from apps.restaurants.models import Restaurant

    da_conta = Restaurant.all_objects.filter(account_id=account_id, deleted_at__isnull=True)
    if is_tenant_admin(request.user):
        escolhido = request.headers.get("X-Restaurant-ID") or request.query_params.get("restaurant")
        if escolhido and da_conta.filter(pk=escolhido).exists():
            return da_conta.get(pk=escolhido)
    perfil = getattr(request.user, "profile", None)
    if getattr(perfil, "restaurant_id", None):
        return perfil.restaurant
    return da_conta.order_by("created_at", "id").first()


def vincular_se_faltar(model, pk, restaurant_id):
    """`add()` dispara `m2m_changed` mesmo sem nada novo, e cada disparo vira
    evento de sincronização: conferir antes evita um evento por movimento."""
    ligacao = getattr(model, CAMPO).through
    origem = f"{model._meta.model_name}_id"
    if not ligacao.objects.filter(**{origem: pk, "restaurant_id": restaurant_id}).exists():
        getattr(model._base_manager.get(pk=pk), CAMPO).add(restaurant_id)


def vincular(instancia, restaurante):
    """Liga o cadastro a mais um restaurante (para os serviços, fora da API).

    Sem dono ainda, este vira o dono — gravado com `save()` e `updated_at`
    novo, para a sincronização levar a mudança (um `update()` não geraria
    evento, e a versão igual seria descartada como eco).
    """
    if restaurante is None:
        return
    vincular_se_faltar(type(instancia), instancia.pk, getattr(restaurante, "pk", restaurante))
    if not instancia.restaurant_id:
        instancia.restaurant = restaurante
        instancia.save(update_fields=["restaurant", "updated_at"])


class VinculoDeRestaurantesMixin:
    """Viewset de cadastro reutilizável: nasce vinculado e o gerente não desvincula.

    Só o admin escolhe a lista. O gerente cria para o próprio restaurante e,
    ao editar a "Farinha" que o vizinho também usa, não consegue tirá-la do
    vizinho mandando uma lista só com o dele.
    """

    # Filial prenderia o cadastro a um pedaço do restaurante: a posição de
    # estoque do gerente filtra por filial e esconderia o insumo da outra.
    herda_filial = False

    def perform_create(self, serializer):
        dados = serializer.validated_data
        if not is_tenant_admin(self.request.user):
            dados.pop(CAMPO, None)
        escolhidos = dados.get(CAMPO)
        if not dados.get("restaurant"):
            conta = getattr(self.request, "account", None)
            dados["restaurant"] = escolhidos[0] if escolhidos else restaurante_de_quem_cria(
                self.request, getattr(conta, "id", None)
            )
        # O vínculo ao dono sai do signal (`menu/vinculo_automatico.py`).
        super().perform_create(serializer)

    def perform_update(self, serializer):
        if not is_tenant_admin(self.request.user):
            serializer.validated_data.pop(CAMPO, None)
        super().perform_update(serializer)
