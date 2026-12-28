from django.urls import reverse
from rest_framework import serializers

from apps.poscontrole import formas_mapa, smarttef_formas
from apps.poscontrole.enderecos import endereco_oficial
from apps.poscontrole.models import Integracao, VendaRecebida

SEGREDOS = ("senha", "chave_da_assinatura", "smarttef_token", "smarttef_chave")


class IntegracaoSerializer(serializers.ModelSerializer):
    restaurant_name = serializers.CharField(source="restaurant.trade_name", read_only=True)
    operador_nome = serializers.SerializerMethodField()
    senha_configurada = serializers.SerializerMethodField()
    chave_configurada = serializers.SerializerMethodField()
    url_do_webhook = serializers.SerializerMethodField()
    smarttef_configurado = serializers.SerializerMethodField()
    url_do_webhook_smarttef = serializers.SerializerMethodField()

    class Meta:
        model = Integracao
        fields = [
            "id", "restaurant", "restaurant_name", "url_base", "usuario", "senha", "senha_configurada",
            "chave_da_assinatura", "chave_configurada", "ativa", "operador", "operador_nome",
            "url_do_webhook", "buscar_vendas", "vendas_buscadas_ate", "enviar_para_cozinha",
            "status_ativo", "status_inativo", "tipo_de_produto", "unidades", "formas_de_pagamento",
            "ultimo_envio_em", "ultimo_erro", "amostras_v3", "smarttef_url", "smarttef_token", "smarttef_chave",
            "smarttef_configurado", "smarttef_serial_pos", "smarttef_formas", "url_do_webhook_smarttef",
            "created_at", "updated_at",
        ]
        read_only_fields = ["vendas_buscadas_ate", "ultimo_envio_em", "ultimo_erro", "amostras_v3",
                            "created_at", "updated_at"]
        extra_kwargs = {campo: {"write_only": True, "required": False, "allow_blank": True,
                                "trim_whitespace": False} for campo in SEGREDOS}

    def to_representation(self, instance):
        dados = super().to_representation(instance)
        dados["formas_de_pagamento"] = formas_mapa.mostrar(instance.formas_de_pagamento, instance.restaurant)
        dados["smarttef_formas"] = smarttef_formas.mostrar(instance.smarttef_formas, instance.restaurant)
        return dados

    def get_operador_nome(self, obj):
        operador = obj.operador
        return (operador.get_full_name() or operador.get_username()) if operador else ""

    def get_senha_configurada(self, obj):
        return bool(obj.senha)

    def get_chave_configurada(self, obj):
        return bool(obj.chave_da_assinatura)

    def get_url_do_webhook(self, obj):
        return _absoluta(self, reverse("poscontrole-webhook", kwargs={"token": obj.token_do_webhook}))

    def get_smarttef_configurado(self, obj):
        return bool(obj.smarttef_token and obj.smarttef_chave)

    def get_url_do_webhook_smarttef(self, obj):
        return _absoluta(self, reverse("smarttef-webhook", kwargs={"segredo": obj.smarttef_segredo}))

    def _endereco(self, valor, fornecedor):
        try:
            return endereco_oficial(valor, fornecedor)
        except ValueError as falha:
            raise serializers.ValidationError(str(falha)) from falha

    def validate_url_base(self, valor):
        return self._endereco(valor, "POS Controle")

    def validate_smarttef_url(self, valor):
        return self._endereco(valor, "Smart TEF")

    def validate_unidades(self, valor):
        if not isinstance(valor, dict) or not all(isinstance(v, (str, int)) for v in valor.values()):
            raise serializers.ValidationError('Use {"UN": "1", "KG": "2"}: unidade do StarChef -> UnitTypeID.')
        return {str(k).upper(): str(v) for k, v in valor.items()}

    def validate_formas_de_pagamento(self, valor):
        if not isinstance(valor, dict):
            raise serializers.ValidationError('Use {"<PaymentTypeID>": {"forma": "<id da forma>"}}.')
        limpo = {}
        for codigo, mapa in valor.items():
            mapa = mapa if isinstance(mapa, dict) else {"forma": mapa}
            if mapa.get("cartao") not in (None, "", "credit", "debit"):
                raise serializers.ValidationError(f'"cartao" de {codigo} deve ser "credit" ou "debit".')
            limpo[str(codigo)] = {k: str(v) for k, v in mapa.items() if v not in (None, "")}
        return limpo

    def validate(self, attrs):
        restaurante = attrs.get("restaurant") or getattr(self.instance, "restaurant", None)
        formas = attrs.get("formas_de_pagamento")
        if formas and restaurante is not None:
            attrs["formas_de_pagamento"] = formas_mapa.resolver(formas, restaurante)
        if "smarttef_formas" in attrs and restaurante is not None:
            attrs["smarttef_formas"] = smarttef_formas.validar(attrs["smarttef_formas"] or {}, restaurante)
        if restaurante is not None and Integracao.all_objects.filter(
                restaurant=restaurante, deleted_at__isnull=True).exclude(pk=getattr(self.instance, "pk", None)).exists():
            raise serializers.ValidationError({"restaurant": "Este restaurante já tem uma integração POS Controle."})
        return attrs

    def _ativa_completa(self, instancia):
        faltam = [rotulo for campo, rotulo in (
            ("usuario", "usuário"), ("senha", "senha"), ("chave_da_assinatura", "chave da assinatura"),
            ("operador_id", "operador")) if not getattr(instancia, campo)]
        if instancia.ativa and faltam:
            raise serializers.ValidationError({"ativa": f"Para ativar, preencha: {', '.join(faltam)}."})

    def create(self, validated_data):
        request = self.context.get("request")
        validated_data.setdefault("operador", getattr(request, "user", None))
        self._ativa_completa(Integracao(**{k: v for k, v in validated_data.items() if k != "restaurant"}))
        return super().create(validated_data)

    def update(self, instance, validated_data):
        # Segredo em branco no PATCH é "não mexi", não "apague": o formulário
        # nunca recebe o valor de volta para reenviar.
        for campo in SEGREDOS:
            if validated_data.get(campo) == "":
                validated_data.pop(campo)
        for campo, valor in validated_data.items():
            setattr(instance, campo, valor)
        self._ativa_completa(instance)
        return super().update(instance, validated_data)


def _absoluta(serializer, caminho):
    request = serializer.context.get("request")
    return request.build_absolute_uri(caminho) if request else caminho


class VendaRecebidaSerializer(serializers.ModelSerializer):
    situacao_label = serializers.CharField(source="get_situacao_display", read_only=True)
    origem_label = serializers.CharField(source="get_origem_display", read_only=True)
    pedido_numero = serializers.IntegerField(source="pedido.sequence", read_only=True, default=None)

    class Meta:
        model = VendaRecebida
        fields = [
            "id", "restaurant", "venda_id", "situacao", "situacao_label", "erro", "origem", "origem_label",
            "tentativas", "total", "ajuste", "vendida_em", "pedido", "pedido_numero", "created_at", "updated_at",
        ]
        read_only_fields = fields
