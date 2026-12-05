from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import models

from apps.core.models import TenantModel
from apps.core.vinculo_restaurantes import restaurantes_vinculados
from apps.invoices.models_ibs_cbs import IbsCbsCampos
from apps.invoices.serie_do_terminal import SerieDoTerminal  # noqa: F401 — a série de cada StarChef Desktop


class FiscalProfile(TenantModel, IbsCbsCampos):
    """Grupo tributario reutilizavel por produtos (CFOP/CSOSN/NCM + aliquotas).

    Um registro por conta, visivel so nos restaurantes de `restaurants`
    (ver `core/vinculo_restaurantes.py`): o mesmo "Bebida" vale para todas as
    unidades vinculadas a ele. Quem escolhe o perfil e o PRODUTO (``menu.Product.fiscal_profile``),
    numa relacao 1:N — um perfil serve N produtos.

    Os valores default sao "em branco"/zero de proposito: cada conta configura
    conforme seu enquadramento. Simples Nacional costuma usar CSOSN (ex.: 102) e
    aliquotas zeradas no cupom.
    """

    # O FK e so o dono (opcional); quem decide onde vale e `restaurants`.
    # Sobrescreve o FK obrigatorio do TenantModel — mesmo padrao de
    # `menu.ProductCategory` / `menu.ProductAddon`.
    restaurant = models.ForeignKey(
        "restaurants.Restaurant",
        null=True,
        blank=True,
        related_name="%(class)s_set",
        on_delete=models.PROTECT,
    )
    restaurants = restaurantes_vinculados("perfis_fiscais_vinculados")
    name = models.CharField(max_length=120)
    ncm = models.CharField(max_length=8, blank=True, help_text="Codigo NCM do produto.")
    cest = models.CharField(max_length=7, blank=True)
    cfop = models.CharField(max_length=4, default="5102", help_text="CFOP de venda (ex.: 5102).")
    origem = models.CharField(max_length=1, default="0", help_text="Origem da mercadoria (0=nacional).")
    csosn = models.CharField(max_length=3, blank=True, help_text="CSOSN (Simples Nacional, ex.: 102).")
    cst_icms = models.CharField(max_length=2, blank=True, help_text="CST ICMS (regime normal).")
    icms_rate = models.DecimalField(max_digits=6, decimal_places=2, default=0)
    pis_cst = models.CharField(max_length=2, default="49")
    pis_rate = models.DecimalField(max_digits=6, decimal_places=2, default=0)
    cofins_cst = models.CharField(max_length=2, default="49")
    cofins_rate = models.DecimalField(max_digits=6, decimal_places=2, default=0)
    approx_tax_rate = models.DecimalField(
        max_digits=6, decimal_places=2, default=0, help_text="Tributos aprox. (Lei 12.741) em %."
    )
    is_default = models.BooleanField(default=False, help_text="Marca o perfil sugerido no cadastro de produtos.")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            # Nome unico por CONTA (e nao mais por filial): o perfil e um
            # cadastro reutilizavel, entao "Bebida" e um so em toda a conta.
            #
            # So entre os NAO apagados. Apagar e so marcar `deleted_at`: com a
            # regra contando os apagados, um perfil removido continuava dono do
            # nome, e recria-lo (ou importa-lo de um CSV) dava "valor
            # duplicado" sem nada na tela com aquele nome.
            models.UniqueConstraint(
                fields=["account", "name"],
                condition=models.Q(deleted_at__isnull=True),
                name="unique_fiscal_profile_by_account",
            ),
        ]

    def __str__(self):
        return self.name

    def clean(self):
        """A mesma regra do serializer (`ibs_cbs.erros_do_perfil`), para o Admin."""
        super().clean()
        from apps.invoices.ibs_cbs import erros_do_perfil

        erros = erros_do_perfil(cst=self.ibs_cbs_cst, cclass_trib=self.ibs_cbs_cclass_trib,
                                reducao=self.ibs_cbs_reducao, diferimento=self.ibs_cbs_diferimento)
        if erros:
            raise DjangoValidationError(erros)


def validar_emissao_local(*, local_fiscal_enabled, local_fiscal_contingency,
                          provider, conta_autoriza):
    """As recusas da emissao fiscal local. Devolve `{campo: mensagem}`.

    Fonte unica: o `clean()` do model (Admin) e o `validate()` do serializer
    (API) chamam esta mesma funcao. Duas copias da regra viram duas regras.

    Tres estados sao recusados, e cada um por um motivo concreto:

    - **contingencia sem emissao local**: um flag que nao liga nada, mas passa
      a impressao de que a loja esta coberta para uma queda de rede — quando a
      venda continua indo para o backend;
    - **emissao local sem a conta autorizar**: a trava de cima existe
      justamente para nao depender de ninguem lembrar de conferir a de baixo;
    - **emissao local com provedor manual**: o terminal se anunciaria como
      autoridade fiscal e nao emitiria nada, porque o unico motor local fala
      com o Comunicador.
    """
    erros = {}
    if local_fiscal_contingency and not local_fiscal_enabled:
        erros["local_fiscal_contingency"] = (
            "Contingencia exige a emissao local ligada. Sozinha ela nao liga "
            "nada e passa a impressao de que a loja esta coberta."
        )
    if local_fiscal_enabled and not conta_autoriza:
        erros["local_fiscal_enabled"] = (
            "A conta ainda nao esta autorizada a emitir no terminal. Ligue "
            "`local_fiscal_allowed` na conta antes."
        )
    if local_fiscal_enabled and provider == FiscalConfig.PROVIDER_MANUAL:
        erros["local_fiscal_enabled"] = (
            "O provedor Manual nao transmite nada. O terminal se anunciaria "
            "como autoridade fiscal sem emitir documento nenhum."
        )
    return erros


class FiscalConfig(TenantModel):
    """Configuracao fiscal da filial (emitente + parametros de emissao).

    Campos SECRETOS/EXTERNOS ficam em branco ate a configuracao real:
    `csc_token` (CSC da NFC-e), `certificate_ref` (certificado A1) e as URLs.
    """

    PROVIDER_MANUAL = "manual"  # sem transmissao SEFAZ (scaffold/contingencia)
    PROVIDER_FOCUS_NFE = "focus_nfe"
    # O backend transmite pela ACBrLib do comunicador da propria instalacao
    # (`ACBRLIB_URL`) — ver docs/FISCAL_ACBRLIB.md.
    PROVIDER_ACBRLIB = "acbrlib"
    PROVIDER_CHOICES = [
        (PROVIDER_MANUAL, "Manual (sem transmissao)"),
        (PROVIDER_FOCUS_NFE, "Focus NFe"),
        (PROVIDER_ACBRLIB, "ACBrLib (comunicador proprio)"),
    ]

    FOCUS_SYNC_NOT_CONFIGURED = "not_configured"
    FOCUS_SYNC_PENDING = "pending"
    FOCUS_SYNC_SYNCED = "synced"
    FOCUS_SYNC_ERROR = "error"
    FOCUS_SYNC_CHOICES = [
        (FOCUS_SYNC_NOT_CONFIGURED, "Nao configurado"),
        (FOCUS_SYNC_PENDING, "Aguardando sincronizacao"),
        (FOCUS_SYNC_SYNCED, "Sincronizado"),
        (FOCUS_SYNC_ERROR, "Erro de sincronizacao"),
    ]

    MODEL_NFCE = "65"
    MODEL_NFE = "55"
    MODEL_SAT = "59"
    MODEL_CHOICES = [
        (MODEL_NFCE, "NFC-e (modelo 65)"),
        (MODEL_NFE, "NF-e (modelo 55)"),
        (MODEL_SAT, "SAT/CF-e (modelo 59)"),
    ]

    ENV_PRODUCTION = "1"
    ENV_HOMOLOGATION = "2"
    ENV_CHOICES = [(ENV_PRODUCTION, "Producao"), (ENV_HOMOLOGATION, "Homologacao")]

    CRT_SIMPLES = "1"
    CRT_SIMPLES_EXCESSO = "2"
    CRT_NORMAL = "3"
    CRT_CHOICES = [
        (CRT_SIMPLES, "Simples Nacional"),
        (CRT_SIMPLES_EXCESSO, "Simples Nacional - excesso de sublimite"),
        (CRT_NORMAL, "Regime Normal"),
    ]

    provider = models.CharField(
        max_length=40,
        choices=PROVIDER_CHOICES,
        default=PROVIDER_MANUAL,
        help_text="Provedor de emissao.",
    )
    document_model = models.CharField(max_length=2, choices=MODEL_CHOICES, default=MODEL_NFCE)
    environment = models.CharField(max_length=1, choices=ENV_CHOICES, default=ENV_HOMOLOGATION)
    crt = models.CharField(max_length=1, choices=CRT_CHOICES, default=CRT_SIMPLES)
    series = models.PositiveIntegerField(default=1)
    next_number = models.PositiveIntegerField(default=1, help_text="Proximo numero sequencial (nNF).")
    # ACBrLib com loja: a nuvem tambem emite a venda feita nela, numa serie so
    # dela. Contador compartilhado nao serve: offline os dois repetiriam numero.
    cloud_emission = models.BooleanField(default=False, help_text="A nuvem tambem emite as vendas feitas nela.")
    cloud_series = models.PositiveIntegerField(null=True, blank=True, help_text="Serie da nuvem (diferente da loja).")
    cloud_next_number = models.PositiveIntegerField(default=1, help_text="Proximo numero da serie da nuvem.")
    # Desligada por padrao: emitir em contingencia e decisao da empresa, e um
    # documento emitido nao se apaga. So vale para NFC-e (modelo 65).
    offline_contingency = models.BooleanField(
        default=False,
        help_text=(
            "ACBrLib: sem resposta da SEFAZ, emite a NFC-e em contingencia offline "
            "(tpEmis=9) e transmite depois."
        ),
    )

    # Emitente
    cnpj = models.CharField(max_length=18, blank=True)
    ie = models.CharField(max_length=20, blank=True, help_text="Inscricao Estadual.")
    corporate_name = models.CharField(max_length=180, blank=True, help_text="Razao social.")
    trade_name = models.CharField(max_length=180, blank=True, help_text="Nome fantasia.")
    address_line = models.CharField(max_length=255, blank=True)
    address_number = models.CharField(max_length=20, blank=True, help_text="Numero do endereco do emitente.")
    district = models.CharField(max_length=120, blank=True, help_text="Bairro do endereco do emitente.")
    city = models.CharField(max_length=120, blank=True)
    city_ibge = models.CharField(max_length=7, blank=True, help_text="Codigo IBGE do municipio.")
    uf = models.CharField(max_length=2, blank=True)
    zip_code = models.CharField(max_length=9, blank=True)

    # Emissao fiscal LOCAL (no terminal). Tudo desligado por padrao, e o
    # padrao nao e cautela decorativa: um terminal que liga sozinho comeca a
    # alocar numeracao propria e a assinar NFC-e REAIS com o certificado da
    # empresa. Documento fiscal emitido nao se apaga — so se cancela, um a um,
    # dentro do prazo.
    #
    # Sao dois niveis: `accounts.Account.local_fiscal_allowed` autoriza a conta
    # e estes campos ligam a loja. A loja so liga se a conta estiver ligada.
    local_fiscal_enabled = models.BooleanField(
        default=False,
        help_text="O terminal emite a NFC-e localmente, sem passar pelo backend.",
    )
    local_fiscal_contingency = models.BooleanField(
        default=False,
        help_text=(
            "O terminal pode emitir em contingencia (tpEmis=9) quando nao "
            "alcancar o autorizador. Exige a emissao local ligada."
        ),
    )
    local_fiscal_url = models.CharField(
        max_length=255,
        blank=True,
        help_text="Onde o Comunicador escuta no terminal (padrao 127.0.0.1:8090).",
    )

    # Integracao NFC-e / certificado — EM BRANCO ate configurar.
    csc_id = models.CharField(max_length=6, blank=True, help_text="ID do CSC (idToken).")
    csc_token = models.CharField(max_length=64, blank=True, help_text="CSC (segredo) da NFC-e.")
    qr_base_url = models.URLField(blank=True, help_text="URL de consulta da NFC-e da UF.")
    portal_url = models.URLField(blank=True, help_text="URL do portal para consulta por chave.")
    certificate_ref = models.CharField(max_length=255, blank=True, help_text="Referencia ao certificado A1.")
    certificate_file = models.FileField(
        upload_to="certificates/",
        blank=True,
        null=True,
        help_text="Arquivo .pfx ou .p12 do certificado A1."
    )
    certificate_password = models.CharField(
        max_length=255,
        blank=True,
        help_text="Senha do certificado A1."
    )
    certificate_valid_until = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Validade do certificado A1."
    )
    certificate_cnpj = models.CharField(
        max_length=18,
        blank=True,
        help_text="CNPJ extraído do certificado A1."
    )
    certificate_name = models.CharField(
        max_length=255,
        blank=True,
        help_text="Titular extraído do certificado A1."
    )
    provider_token = models.CharField(
        max_length=255, blank=True, help_text="Credencial/token do integrador fiscal (ex.: Focus NFe)."
    )
    focus_company_id = models.CharField(max_length=80, blank=True, db_index=True)
    focus_token_production = models.CharField(max_length=255, blank=True)
    focus_token_homologation = models.CharField(max_length=255, blank=True)
    focus_sync_status = models.CharField(
        max_length=24,
        choices=FOCUS_SYNC_CHOICES,
        default=FOCUS_SYNC_NOT_CONFIGURED,
    )
    focus_sync_error = models.TextField(blank=True)
    focus_synced_at = models.DateTimeField(null=True, blank=True)
    focus_remote_data = models.JSONField(default=dict, blank=True)

    default_profile = models.ForeignKey(
        FiscalProfile, null=True, blank=True, related_name="+", on_delete=models.SET_NULL
    )
    strict_fiscal_profile = models.BooleanField(
        default=False,
        help_text=(
            "Recusar a emissao quando o perfil fiscal de algum item estiver incompleto, "
            "em vez de completar com valores padrao."
        ),
    )
    # Desligado ate a loja homologar: o grupo IBS/CBS muda o XML de toda nota.
    ibs_cbs_enabled = models.BooleanField(
        default=False, help_text="Envia o grupo IBS/CBS (reforma tributaria) em cada item da nota."
    )
    is_active = models.BooleanField(default=True)

    def clean(self):
        """Recusa combinacoes que parecem cobertura e nao cobrem nada."""
        super().clean()
        erros = validar_emissao_local(
            local_fiscal_enabled=self.local_fiscal_enabled,
            local_fiscal_contingency=self.local_fiscal_contingency,
            provider=self.provider,
            conta_autoriza=bool(getattr(self.account, "local_fiscal_allowed", False))
            if self.account_id
            else False,
        )
        if erros:
            raise DjangoValidationError(erros)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["branch"], condition=models.Q(deleted_at__isnull=True), name="unique_fiscal_config_by_branch"),
            # A mesma serie nos dois pontos e numero repetido na SEFAZ. A trava
            # e do banco: o admin e o shell nao passam pelo serializer.
            models.CheckConstraint(
                condition=models.Q(cloud_emission=False)
                | (models.Q(cloud_series__isnull=False) & ~models.Q(cloud_series=models.F("series"))),
                name="fiscal_config_serie_da_nuvem_distinta",
            ),
        ]

    def __str__(self):
        return f"FiscalConfig {self.trade_name or self.branch_id}"

    @property
    def is_ready(self):
        """True quando o minimo para emissao real esta preenchido (senao, scaffold)."""
        if self.provider == self.PROVIDER_FOCUS_NFE:
            token = (
                self.focus_token_production
                if self.environment == self.ENV_PRODUCTION
                else self.focus_token_homologation
            )
            return bool(self.cnpj and self.uf and token)
        return bool(self.cnpj and self.uf and self.csc_token and (self.certificate_file or self.certificate_ref))


class Invoice(TenantModel):
    PHASE_RECEIPT = "receipt"
    PHASE_FISCAL = "fiscal"

    STATUS_DRAFT = "draft"
    STATUS_PENDING = "pending"  # documento montado, aguardando autorizacao (parte em branco)
    STATUS_ISSUED = "issued"  # autorizado pela SEFAZ
    STATUS_CANCELLED = "cancelled"
    STATUS_ERROR = "error"

    EMISSION_NORMAL = "1"
    EMISSION_CONTINGENCY = "9"  # contingencia offline (tpEmis): provider real falhou/indisponivel
    EMISSION_TYPE_CHOICES = [
        (EMISSION_NORMAL, "Normal"),
        (EMISSION_CONTINGENCY, "Contingencia offline"),
    ]

    order = models.OneToOneField("orders.Order", related_name="invoice", on_delete=models.PROTECT)
    phase = models.CharField(max_length=20, default=PHASE_RECEIPT)
    status = models.CharField(max_length=20, default=STATUS_DRAFT, db_index=True)
    provider = models.CharField(max_length=80, blank=True)
    provider_reference = models.CharField(max_length=120, blank=True, db_index=True)

    # Identificacao do documento
    document_model = models.CharField(max_length=2, blank=True)
    series = models.PositiveIntegerField(null=True, blank=True)
    number = models.CharField(max_length=60, blank=True)  # nNF
    environment = models.CharField(max_length=1, blank=True)
    crt = models.CharField(max_length=1, blank=True)
    emission_type = models.CharField(
        max_length=1, choices=EMISSION_TYPE_CHOICES, default=EMISSION_NORMAL, help_text="tpEmis da chave de acesso."
    )
    access_key = models.CharField(max_length=44, blank=True, db_index=True)

    # Emitente (snapshot no momento da emissao)
    emitter_cnpj = models.CharField(max_length=18, blank=True)
    emitter_name = models.CharField(max_length=180, blank=True)

    # Destinatario / consumidor (NFC-e permite "nao identificado")
    recipient_cpf = models.CharField(max_length=14, blank=True)
    recipient_cnpj = models.CharField(max_length=18, blank=True)
    recipient_name = models.CharField(max_length=180, blank=True)

    # Totais
    products_total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    discount_total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    tax_approx_total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    # QR Code / consulta
    qr_code_data = models.TextField(blank=True)
    consult_url = models.URLField(blank=True)

    # ── Preenchido pela SEFAZ/provedor (EM BRANCO no scaffold) ──────────────
    authorization_protocol = models.CharField(max_length=60, blank=True)
    authorized_at = models.DateTimeField(null=True, blank=True)
    digest_value = models.CharField(max_length=64, blank=True)  # assinatura/digest

    fiscal_payload = models.JSONField(default=dict, blank=True)
    xml_content = models.TextField(blank=True)
    danfe_url = models.URLField(blank=True)
    error_message = models.TextField(blank=True)
    issued_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["branch", "status", "created_at"]),
            models.Index(fields=["access_key"]),
        ]

    def __str__(self):
        return f"Invoice {self.number or self.id}"


class InvoiceItem(TenantModel, IbsCbsCampos):
    """Item fiscal do documento, com o detalhamento tributario por linha."""

    invoice = models.ForeignKey(Invoice, related_name="items", on_delete=models.CASCADE)
    product = models.ForeignKey("menu.Product", null=True, blank=True, related_name="invoice_items", on_delete=models.SET_NULL)
    line_number = models.PositiveIntegerField(default=1)
    code = models.CharField(max_length=60, blank=True)
    description = models.CharField(max_length=180)
    ncm = models.CharField(max_length=8, blank=True)
    cest = models.CharField(max_length=7, blank=True)
    cfop = models.CharField(max_length=4, blank=True)
    csosn = models.CharField(max_length=3, blank=True)
    cst_icms = models.CharField(max_length=2, blank=True)
    origem = models.CharField(max_length=1, default="0")
    unit = models.CharField(max_length=6, default="UN")
    quantity = models.DecimalField(max_digits=12, decimal_places=3, default=1)
    unit_price = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    discount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total_price = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    icms_base = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    icms_rate = models.DecimalField(max_digits=6, decimal_places=2, default=0)
    icms_value = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    pis_cst = models.CharField(max_length=2, default="49")
    pis_rate = models.DecimalField(max_digits=6, decimal_places=2, default=0)
    pis_value = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    cofins_cst = models.CharField(max_length=2, default="49")
    cofins_rate = models.DecimalField(max_digits=6, decimal_places=2, default=0)
    cofins_value = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    approx_tax_value = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    class Meta:
        ordering = ["line_number"]

    def __str__(self):
        return f"{self.description} ({self.invoice_id})"
