from decimal import Decimal

from django.db import transaction
from rest_framework import serializers

from apps.core.serializers import AUDIT_READ_ONLY_FIELDS, TenantModelSerializer
from apps.images.serializers import LogoImageMixin
from apps.orders.serializers_metafields import MetafieldsField
from apps.restaurants.emissao_da_nota import ligar_pergunta_se_emite_ao_imprimir
from apps.restaurants.linhas_da_comanda import validar_linhas_da_comanda

from apps.restaurants.models import (
    Branch,
    Command,
    CommandMovementLog,
    DeliveryZone,
    Deliveryman,
    Restaurant,
    Table,
    TableSector,
)


class RestaurantSerializer(LogoImageMixin, TenantModelSerializer):
    # CNPJ opcional (não obrigatório). Vazio vira null para não colidir no unique.
    cnpj = serializers.CharField(max_length=18, required=False, allow_null=True, allow_blank=True, default=None)
    # Senha de ações do caixa: entra em texto (write-only), sai só como booleano.
    cash_action_password = serializers.CharField(
        write_only=True,
        required=False,
        allow_blank=True,
        style={"input_type": "password"},
        help_text="Senha para autorizar ações do caixa. Enviada em texto; armazenada com hash.",
    )
    has_cash_action_password = serializers.SerializerMethodField()
    # Teto de dez minutos: acima disso a "carencia" vira cozinha parada.
    cancellation_grace_seconds = serializers.IntegerField(required=False, min_value=0, max_value=600)
    # Teto de uma hora: passou disso, o que o operador quer nao e "cancelar
    # dentro do prazo", e a autorizacao do supervisor — que existe e fica
    # auditada. Um limite de um dia seria o mesmo que desligar a regra.
    item_cancel_window_seconds = serializers.IntegerField(required=False, min_value=0, max_value=3600)
    max_commands_per_table = serializers.IntegerField(required=False, min_value=0, max_value=100)
    # Teto de R$ 100: acima disso não é margem de erro de gaveta, é falta que
    # precisa de gerente — e a aprovação gerencial continua existindo para ela.
    cash_closing_tolerance = serializers.DecimalField(
        max_digits=8, decimal_places=2, required=False, min_value=Decimal("0.00"), max_value=Decimal("100.00")
    )
    quick_scale_command_timeout_seconds = serializers.IntegerField(
        required=False, min_value=10, max_value=600
    )
    quick_scale_stability_seconds = serializers.IntegerField(
        required=False, min_value=1, max_value=30
    )
    fiscal_provider = serializers.ChoiceField(
        choices=("manual", "focus_nfe"),
        required=False,
        default="manual",
    )

    class Meta:
        model = Restaurant
        fields = "__all__"
        read_only_fields = AUDIT_READ_ONLY_FIELDS

    def validate(self, attrs):
        attrs = super().validate(attrs)
        return ligar_pergunta_se_emite_ao_imprimir(attrs, self.instance)

    def validate_linhas_da_comanda(self, value):
        return validar_linhas_da_comanda(value)

    def get_has_cash_action_password(self, obj):
        return bool(obj.cash_action_password)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        from apps.invoices.models import FiscalConfig

        config = FiscalConfig.objects.filter(restaurant=instance, is_active=True).order_by("created_at").first()
        data["fiscal_provider"] = config.provider if config else FiscalConfig.PROVIDER_MANUAL
        return data

    def validate_cnpj(self, value):
        # O campo e declarado a mao (para aceitar vazio -> null), o que descarta
        # o UniqueValidator que o DRF geraria a partir do model. Sem esta
        # checagem o unique do banco estourava como IntegrityError e o usuario
        # via "Ja existe um registro com estes dados (valor duplicado)" sem
        # saber que o culpado era o CNPJ.
        value = (value or "").strip() or None
        if value is None:
            return None
        digits = "".join(filter(str.isdigit, value))
        duplicates = Restaurant.all_objects.filter(cnpj=value)
        if self.instance is not None:
            duplicates = duplicates.exclude(pk=self.instance.pk)
        conflict = duplicates.first()
        if conflict is not None:
            where = "outro restaurante" if conflict.deleted_at is None else "um restaurante ja excluido"
            raise serializers.ValidationError(
                f"O CNPJ {value} ja esta cadastrado em {where} ({conflict.trade_name})."
            )
        if digits and len(digits) != 14:
            raise serializers.ValidationError("Informe um CNPJ com 14 digitos.")
        return value

    def _hash_cash_password(self, validated_data):
        # Só (re)define quando um valor não-vazio é enviado — senão mantém o
        # atual. O modelo centraliza a geração da hash para cobrir também
        # Django Admin, imports e scripts.
        raw = validated_data.pop("cash_action_password", None)
        if raw:
            validated_data["cash_action_password"] = raw
        return validated_data

    def _sync_fiscal_config(self, restaurant, provider=None, *, overwrite=False, sync_focus=False):
        """Garante a configuracao fiscal da filial e (so quando pedido) sincroniza.

        A tela avancada (Restaurantes > acoes > Configuracao fiscal / Focus NFe)
        e a dona dos dados fiscais; aqui so semeamos o que ainda estiver em
        branco. E a sincronizacao com a Focus deixou de disparar a cada
        salvamento do cadastro: com o CEP ainda em branco ela so produzia o
        erro "Empresa nao sincronizada: ... CEP".
        """
        from apps.invoices.focus import enqueue_focus_company_sync
        from apps.invoices.services import ensure_fiscal_config

        user = getattr(self.context.get("request"), "user", None)
        config = ensure_fiscal_config(
            restaurant,
            user=user if getattr(user, "is_authenticated", False) else None,
            provider=provider,
            overwrite=overwrite,
        )
        if config is not None and sync_focus:
            enqueue_focus_company_sync(config)
        return config

    @transaction.atomic
    def create(self, validated_data):
        """Restaurante e configuracao fiscal nascem juntos ou nao nascem.

        Sem a transacao eram duas gravacoes independentes: o restaurante era
        criado, e uma falha no `ensure_fiscal_config` (ou no signal que provisiona
        filial, papeis e menus padrao) deixava um cadastro pela metade — visivel
        na lista, sem config fiscal, e sem nada avisando. Sob concorrencia isso
        tambem era a rota que mais disputava lock, porque segurava o banco em
        varias transacoes curtas seguidas em vez de uma.
        """
        provider = validated_data.pop("fiscal_provider", "manual")
        restaurant = super().create(self._hash_cash_password(validated_data))
        self._sync_fiscal_config(restaurant, provider, overwrite=True, sync_focus=True)
        return restaurant

    def update(self, instance, validated_data):
        # `fiscal_provider` so chega quando alguem o envia explicitamente (o
        # formulario do restaurante nao o exibe mais): e o unico caso em que
        # salvar o cadastro ainda dispara uma sincronizacao com a Focus.
        provider_sent = "fiscal_provider" in validated_data
        provider = validated_data.pop("fiscal_provider", None)
        restaurant = super().update(instance, self._hash_cash_password(validated_data))
        self._sync_fiscal_config(restaurant, provider, sync_focus=provider_sent)
        return restaurant

    def validate_default_service_fee_percent(self, value):
        if value < 0:
            raise serializers.ValidationError("O percentual da taxa de serviço não pode ser negativo.")
        return value


class BranchSerializer(TenantModelSerializer):
    restaurant_name = serializers.CharField(source="restaurant.trade_name", read_only=True)

    class Meta:
        model = Branch
        fields = "__all__"
        read_only_fields = AUDIT_READ_ONLY_FIELDS


class TableSectorSerializer(TenantModelSerializer):
    class Meta:
        model = TableSector
        fields = "__all__"
        read_only_fields = AUDIT_READ_ONLY_FIELDS


class CommandSerializer(TenantModelSerializer):
    # O código de quem ABRIU o cartão. O pedido que nascer dele herda estes
    # campos: o cartão é aberto no salão e o pedido só nasce no caixa, horas
    # depois, e sem herdar o rastro do atendimento sumiria no registro que fica.
    metafields = MetafieldsField()
    # Numero e opcional na escrita: quando omitido, o model atribui o proximo
    # sequencial do restaurante. `code` idem (derivado do numero).
    number = serializers.IntegerField(required=False, min_value=1)
    code = serializers.CharField(required=False, allow_blank=True, max_length=40)
    current_table_number = serializers.CharField(source="current_table.number", read_only=True, default=None)

    # QUANTAS anotações pendentes e quanto somam, na listagem: sem isto a tela
    # abriria cada cartão para saber se está em uso ("em uso" = ter pendente).
    pending_items = serializers.SerializerMethodField()
    pending_total = serializers.SerializerMethodField()
    # O que o cartão tem, de passagem — só com `?preview=1` (command_preview.py).
    pending_preview = serializers.SerializerMethodField()

    # `status` virou cálculo (`Command.status`); sai igual, PDV e app o leem.
    status = serializers.CharField(read_only=True)

    def get_pending_items(self, obj):
        # A anotação do queryset vem primeiro: sem ela, desenhar uma grade de
        # duzentos cartões custaria duzentas consultas.
        anotado = getattr(obj, "pendentes", None)
        if anotado is not None:
            return anotado
        return (
            obj.command_items.filter(command_status="pending")
            .exclude(status__in=["cancelled", "comped"])
            .count()
        )

    def get_pending_preview(self, obj):
        return self.context.get("resumo_dos_itens", {}).get(str(obj.pk))

    def get_pending_total(self, obj):
        anotado = getattr(obj, "pendente_total", None)
        if anotado is not None:
            # Duas casas, como o caminho lento: o SQLite devolve o zero do
            # Coalesce como "0".
            return str(Decimal(anotado).quantize(Decimal("0.01")))
        from apps.orders.command_billing import total_pendente

        return str(total_pendente(obj.pk))

    class Meta:
        model = Command
        fields = "__all__"
        # status, current_order_id e current_table sao geridos pelo ciclo de vida
        # (pedido/pagamento e endpoints de mesa), nunca definidos direto pelo CRUD cliente.
        read_only_fields = [*AUDIT_READ_ONLY_FIELDS, "status", "current_order_id", "current_table"]
        # O UniqueConstraint(restaurant, number) faria o DRF gerar um
        # UniqueTogetherValidator, que exige `number` presente — e anulava o
        # `required=False` acima: a API nunca conseguia deixar o model numerar.
        # A unicidade e conferida em `validate` so quando o numero foi informado.
        validators = []

    def validate(self, attrs):
        number = attrs.get("number")
        restaurant = attrs.get("restaurant") or getattr(self.instance, "restaurant", None)
        if number and restaurant is not None:
            duplicates = Command.objects.filter(restaurant=restaurant, number=number)
            if self.instance is not None:
                duplicates = duplicates.exclude(pk=self.instance.pk)
            if duplicates.exists():
                raise serializers.ValidationError({"number": "Já existe uma comanda com este número neste restaurante."})
        if (
            attrs.get("is_active") is False
            and self.instance is not None
            and (self.instance.current_order_id or self.instance.current_table_id)
        ):
            raise serializers.ValidationError({"is_active": "Desvincule e encerre a comanda antes de desativá-la."})
        return attrs


class TableSerializer(TenantModelSerializer):
    sector_name = serializers.CharField(source="sector.name", read_only=True)
    code = serializers.CharField(required=False, allow_blank=True, max_length=40, default="")
    active_commands = CommandSerializer(many=True, read_only=True)
    status = serializers.SerializerMethodField()
    current_order = serializers.SerializerMethodField()

    class Meta:
        model = Table
        fields = "__all__"
        # Estado e vinculo com pedido pertencem ao fluxo transacional, nao ao CRUD.
        read_only_fields = [*AUDIT_READ_ONLY_FIELDS, "status", "current_order_id"]

    def get_status(self, obj):
        commands = getattr(obj, "_prefetched_objects_cache", {}).get("active_commands")
        occupied = bool(commands) if commands is not None else obj.active_commands.exists()
        # Ocupada por comanda OU por pedido de mesa (a conta da mesa, sem comanda).
        if occupied or (obj.status == Table.STATUS_OCCUPIED and obj.current_order_id):
            return Table.STATUS_OCCUPIED
        return Table.STATUS_FREE if obj.status == Table.STATUS_OCCUPIED else obj.status

    def get_current_order(self, obj):
        """O pedido de mesa aberto (sem comanda), resumido: pessoas sentadas e quanto já consumiram."""
        from apps.orders.models import Order

        if not obj.current_order_id or obj.status != Table.STATUS_OCCUPIED:
            return None
        o = Order.all_objects.filter(pk=obj.current_order_id, account_id=obj.account_id).values("id", "guests", "total", "sequence").first()
        return o and {**o, "id": str(o["id"]), "total": str(o["total"])}


class CommandMovementLogSerializer(TenantModelSerializer):
    class Meta:
        model = CommandMovementLog
        fields = "__all__"
        read_only_fields = AUDIT_READ_ONLY_FIELDS


class DeliveryZoneSerializer(TenantModelSerializer):
    class Meta:
        model = DeliveryZone
        fields = "__all__"
        read_only_fields = AUDIT_READ_ONLY_FIELDS


class DeliverymanSerializer(TenantModelSerializer):
    class Meta:
        model = Deliveryman
        fields = "__all__"
        read_only_fields = AUDIT_READ_ONLY_FIELDS
