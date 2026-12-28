/**
 * Schema declarativo de todos os recursos CRUD do sistema.
 *
 * Cada entrada descreve uma "model" da API e dirige, sem codigo por tela:
 *  - a listagem       (`columns`)
 *  - o formulario      (`formFields`, opcional -> recurso somente-leitura sem ele)
 *  - as rotas          (geradas em router/index.js a partir de `name`)
 *  - o detalhe (view)  (colunas + config visual em config/detailMeta.js)
 *
 * Campos de coluna:  { key, label, type?, map?, align?, value? }
 *   type: "status" | "money" | "date" | "boolean" | (texto por padrao)
 * Campos de formulario: { name, label, type, required?, options?, endpoint?, full?, default? }
 *   type: text | number | decimal | textarea | password | boolean | dropdown | remote-dropdown
 */
import {
  CHANNEL_OPTIONS,
  COMMAND_STATUS_LABELS,
  FISCAL_CSOSN_OPTIONS,
  FISCAL_CST_ICMS_OPTIONS,
  FISCAL_CST_PIS_COFINS_OPTIONS,
  FISCAL_CST_IBS_CBS_OPTIONS,
  FISCAL_ORIGEM_OPTIONS,
  MENU_CHANNEL_LABELS,
  MENU_ITEM_TYPE_LABELS,
  MENU_ITEM_TYPE_OPTIONS,
  MENU_SOURCE_LABELS,
  MENU_SOURCE_OPTIONS,
  MENU_TYPE_LABELS,
  MENU_TYPE_OPTIONS,
  LABEL_CODE_TYPE_LABELS,
  LABEL_CODE_TYPE_OPTIONS,
  MOVEMENT_TYPE_LABELS,
  STOCK_DOC_STATUS_LABELS,
  STOCK_EXIT_TYPE_LABELS,
  STOCK_LOT_STATUS_LABELS,
  DELIVERY_STATUS_LABELS,
  ORDER_TYPE_LABELS,
  PAYMENT_STATUS_LABELS,
  PRODUCTION_STATUS_LABELS,
  TERMINAL_ROLE_LABELS,
  TERMINAL_ROLE_OPTIONS,
  TERMINAL_TYPE_LABELS,
  TERMINAL_RULES_LABELS,
  TERMINAL_TYPE_OPTIONS,
  PAYMENT_METHOD_TYPE_LABELS,
  PAYMENT_TYPE_OPTIONS,
  PRICING_OPTIONS,
  PRINTER_DRIVER_LABELS,
  PRINTER_CONNECTION_LABELS,
  PRINTER_DRIVER_OPTIONS,
  PRINTER_CONNECTION_OPTIONS,
  PRINTER_DRAWER_PIN_OPTIONS,
  PRODUCT_TYPE_OPTIONS,
  SLA_PRIORITY_LABELS,
  SLA_PRIORITY_OPTIONS,
  SLA_TYPE_LABELS,
  SLA_TYPE_OPTIONS,
  SCALE_PROTOCOL_LABELS,
  SCALE_PROTOCOL_OPTIONS,
  SECTOR_OPTIONS,
  TABLE_STATUS_LABELS,
  UNIT_OPTIONS,
  VEHICLE_OPTIONS,
  VEHICLE_TYPE_LABELS,
  INBOUND_NFE_STATUS_LABELS,
  ASSET_STATUS_LABELS,
  ASSET_STATUS_OPTIONS,
  INVENTORY_LOT_STATUS_LABELS,
  GOODS_RECEIPT_STATUS_LABELS,
} from "./enums";
import { invoiceColumns, invoiceProConfig } from "./invoiceResource";
import { posControleIntegracao, posControleVendas, smartTefCards } from "./posControleResource";
import { consumptionMenuResource } from "./consumptionMenuResource";
import { promotionResources } from "./promotionResources";
import { formatMoney } from "../utils/format";

const optionsFromLabels = (labels) => Object.entries(labels).map(([value, label]) => ({ value, label }));

// Cadastro reutilizável (categoria, adicional, insumo, fornecedor, perfil fiscal):
// o gerente só vê o que está vinculado ao restaurante dele. Vazio ao criar, nasce
// no restaurante da barra lateral; só o admin muda a lista (o backend ignora o resto).
const RESTAURANTES_VINCULADOS = { name: "restaurants", label: "Restaurantes vinculados", type: "remote-multiselect", endpoint: "/restaurants/", optionLabel: "trade_name", optionValue: "id", globalScope: true, full: true, section: "Abrangência", hint: "Quem não é admin só enxerga este cadastro nos restaurantes marcados aqui." };

/**
 * O aviso que aparece abaixo dos campos de preço do produto.
 *
 * Responde a pergunta que o cadastro sozinho não responde: "quanto o caixa vai
 * cobrar por isto AGORA?". O número vem do servidor (`current_price`), que é a
 * mesma fonte que o PDV usa — recalcular aqui abriria a porta para a tela dizer
 * um valor e a venda cobrar outro.
 *
 * Quando a promoção vem de tabela, o aviso NOMEIA a tabela. É a diferença entre
 * "o sistema está cobrando menos" e "a tabela Happy Hour está cobrando menos":
 * a segunda frase diz onde ir para mudar.
 */
function avisoDePreco(registro) {
  const cobrado = Number(registro.current_price ?? 0);
  const cheio = Number(registro.sale_price ?? 0);
  if (!cobrado || cobrado >= cheio) return "";
  const riscado = registro.compare_at_price ? formatMoney(registro.compare_at_price) : formatMoney(cheio);
  const promocao = registro.promotion;
  if (promocao) {
    return `Cobrando ${formatMoney(cobrado)} (de ${riscado}) pela tabela "${promocao.table_name}", regra "${promocao.name}". Esta promocao tem prioridade sobre o promocional do cadastro.`;
  }
  return `Cobrando ${formatMoney(cobrado)} em vez de ${riscado}, pelo promocional deste cadastro.`;
}

export const resources = [
  // ── Operacional ────────────────────────────────────────────────────
  {
    name: "pedidos",
    title: "Pedidos",
    endpoint: "/orders/",
    // Configuração "pro" desta tela: ação primária, filtro de período e filtros rápidos.
    pro: {
      pageSize: 12,
      // Cancela os selecionados (e as notas deles) com a regra do cancelamento
      // de um: motivo obrigatório e senha de operação. "Selecionar todos os N"
      // da barra pega o filtro inteiro, não só a página.
      bulkActions: [
        { key: "cancel", label: "Cancelar pedidos", icon: "pi pi-times-circle", type: "order-bulk-cancel", idField: "id" },
        // Só sai o que não tem nota nem pagamento; o resto é venda e se cancela.
        { key: "delete", label: "Excluir pedidos", icon: "pi pi-trash", type: "order-bulk-delete" },
        // A NFC-e das vendas que ficaram sem nota, emitida no worker
        // (`backend/apps/invoices/emissao_em_lote.py`). Pedido com nota é pulado.
        {
          key: "emit-invoices", label: "Emitir NFC-e", icon: "pi pi-file-check", type: "invoice-bulk-emit",
          endpoint: "/orders/bulk-emit-invoice/", confirmHeader: "Emitir NFC-e em lote",
          confirmMessage: "Emitir a NFC-e dos pedidos selecionados? Pedidos que já têm nota são ignorados, e o DANFE não sai sozinho na impressora.",
          acceptLabel: "Emitir", errorSummary: "Não foi possível emitir as notas",
        },
      ],
      // Ação primária do cabeçalho — Pedidos são criados no PDV.
      primaryAction: { label: "Novo pedido", icon: "pi pi-plus", route: "pdv" },
      // Filtro de intervalo de datas → envia `opened_after` / `opened_before`.
      dateField: { param: "opened", label: "Período" },
      // Filtros rápidos por status — reservados para os "filtros avançados" (a implementar).
      quickFilters: [
        { key: "pending", label: "Aguardando pagamento", filter: { payment_status: "pending" } },
        { key: "partial", label: "Pagamento parcial", filter: { payment_status: "partial" } },
        { key: "paid", label: "Pagos", filter: { payment_status: "paid" } },
        { key: "refunded", label: "Estornados", filter: { payment_status: "refunded" } },
        // Pago sem NFC-e válida: o alvo do "Emitir NFC-e" em lote.
        { key: "sem-nfce", label: "Pagos sem NFC-e", fieldLabel: "NFC-e", filter: { sem_nfce: true } },
      ],
    },
    columns: [
      { key: "sequence", label: "Pedido" },
      { key: "order_type", label: "Tipo", map: ORDER_TYPE_LABELS },
      { key: "command_label", label: "Comanda" },
      { key: "table_number", label: "Mesa" },
      { key: "customer_name", label: "Cliente" },
      { key: "total", label: "Total", type: "money", align: "right" },
      // Status separados: preparação, pagamento e entrega (esta só com o módulo).
      { key: "production_status", label: "KDS", type: "kds", map: PRODUCTION_STATUS_LABELS },
      { key: "payment_status", label: "Pagamento", type: "status", map: PAYMENT_STATUS_LABELS },
      { key: "delivery_status", label: "Entrega", type: "status", map: DELIVERY_STATUS_LABELS, module: "entrega" },
      { key: "opened_at", label: "Aberto", type: "date" },
    ],
  },
  {
    name: "sla",
    title: "SLAs",
    endpoint: "/sla/",
    globalScope: true,
    columns: [
      { key: "name", label: "Nome" },
      { key: "sla_type", label: "Tipo", type: "status", map: SLA_TYPE_LABELS },
      { key: "target_minutes", label: "Tempo-alvo (min)", align: "right" },
      { key: "alert_minutes", label: "Alerta (min)", align: "right" },
      { key: "priority", label: "Prioridade", map: SLA_PRIORITY_LABELS },
      { key: "is_active", label: "Ativo", type: "boolean" },
    ],
    formFields: [
      { name: "name", label: "Nome do SLA", type: "text", maxlength: 120, required: true, full: true, section: "SLA" },
      { name: "sla_type", label: "Tipo", type: "dropdown", options: SLA_TYPE_OPTIONS, default: "prep", section: "SLA" },
      { name: "priority", label: "Prioridade", type: "dropdown", options: SLA_PRIORITY_OPTIONS, default: "normal", section: "SLA" },
      { name: "target_minutes", label: "Tempo-alvo (min)", type: "number", default: 15, section: "Tempos" },
      { name: "alert_minutes", label: "Limite de alerta (min)", type: "number", default: 10, section: "Tempos", notGreaterThan: { field: "target_minutes", message: "O limite de alerta deve ser menor ou igual ao tempo-alvo." } },
      // Vincula o SLA a vários restaurantes via MultiSelect do PrimeVue (STC-066).
      { name: "restaurants", label: "Restaurantes vinculados", type: "remote-multiselect", endpoint: "/restaurants/", optionLabel: "trade_name", optionValue: "id", full: true, section: "Abrangência" },
      // Um SLA é reutilizável: pode ser aplicado a vários quadros (estações) e/ou colunas.
      { name: "stations", label: "Quadros (estações KDS)", type: "remote-multiselect", endpoint: "/kitchen/stations/", optionLabel: "name", optionValue: "id", globalScope: true, full: true, section: "Aplicar no KDS", hint: "O SLA vale para todas as colunas destes quadros." },
      { name: "columns", label: "Colunas específicas", type: "remote-multiselect", endpoint: "/kitchen/columns/", optionLabel: "label", optionValue: "id", globalScope: true, full: true, section: "Aplicar no KDS", hint: "Cards parados nestas colunas alertam após o tempo-alvo. A coluna tem prioridade sobre o quadro." },
      { name: "is_active", label: "Ativo", type: "boolean", default: true, section: "SLA" },
    ],
  },
  {
    name: "kds-estacoes",
    title: "Estações KDS",
    endpoint: "/kitchen/stations/",
    columns: [
      { key: "name", label: "Estacao" },
      { key: "restaurant_name", label: "Restaurante" },
      { key: "sla_minutes", label: "SLA (min)", align: "right" },
      { key: "is_active", label: "Ativa", type: "boolean" },
    ],
    formFields: [
      { name: "name", label: "Nome da estacao", type: "text", maxlength: 100, required: true },
      { name: "restaurant", label: "Restaurante", type: "remote-dropdown", endpoint: "/restaurants/", optionLabel: "trade_name", optionValue: "id", required: true, globalScope: true },
      { name: "sla_minutes", label: "SLA em minutos", type: "number", default: 15 },
      { name: "is_active", label: "Ativa", type: "boolean", default: true },
    ],
  },
  {
    name: "mesas",
    title: "Mesas",
    endpoint: "/tables/",
    // Ações: ver códigos por linha; imprimir etiquetas em lote (seleção).
    pro: {
      headerActions: [{ key: "bulk", label: "Criar em lote", icon: "pi pi-clone", type: "bulk-create", bulkType: "tables" }],
      bulkActions: [{ key: "print-codes", label: "Imprimir etiquetas", icon: "pi pi-print", type: "print-codes" }],
      rowActions: [{ key: "codes", label: "Ver códigos", icon: "pi pi-qrcode", type: "codes" }],
    },
    columns: [
      { key: "number", label: "Mesa" },
      { key: "code", label: "Código" },
      { key: "sector_name", label: "Setor" },
      { key: "capacity", label: "Lugares" },
      { key: "status", label: "Status", type: "status", map: TABLE_STATUS_LABELS },
      { key: "is_active", label: "Ativa", type: "boolean" },
    ],
    formFields: [
      { name: "number", label: "Numero da mesa", type: "text", maxlength: 20, required: true },
      { name: "code", label: "Código de barras/QR (opcional)", type: "text", maxlength: 40, placeholder: "Auto = número da mesa" },
      { name: "sector", label: "Setor", type: "remote-dropdown", endpoint: "/tables/sectors/", optionLabel: "name", optionValue: "id", required: true },
      { name: "capacity", label: "Capacidade (lugares)", type: "number", default: 4 },
      { name: "is_active", label: "Ativa", type: "boolean", default: true },
    ],
  },
  {
    name: "comandas",
    title: "Comandas",
    endpoint: "/commands/",
    // Comanda reutilizável (padrão self-service): número por restaurante + código
    // de barras/QR. Ação de cabeçalho cria muitas de uma vez; ação por linha
    // exibe/imprime os códigos do cartão.
    pro: {
      bulkDeleteEndpoint: "/commands/bulk-delete/",
      bulkUpdateEndpoint: "/commands/bulk-update/",
      // `param` manda o filtro como a API da comanda o conhece (`?status=`,
      // `?number_min=`). `status` é calculado: o `filter__status` genérico
      // seria ignorado e a lista viria inteira.
      filterFields: [
        { name: "status", param: "status", label: "Status", compact: true, options: optionsFromLabels(COMMAND_STATUS_LABELS) },
        { name: "is_active", param: "is_active", label: "Situação", compact: true, options: [{ value: "true", label: "Ativas" }, { value: "false", label: "Inativas" }] },
      ],
      // Sem esta lista o "Mais filtros" copiava o formulário de cadastro
      // ("Número da comanda (opcional)").
      advancedFilters: [
        { name: "number_min", param: "number_min", label: "Comanda de", type: "number" },
        { name: "number_max", param: "number_max", label: "Comanda até", type: "number" },
        { name: "customer_name", label: "Cliente", type: "text" },
        { name: "code", label: "Código", type: "text" },
      ],
      headerActions: [
        { key: "bulk", label: "Criar em lote", icon: "pi pi-clone", type: "bulk-create", bulkType: "commands" },
        // O que a comanda da Balança Rápida imprime abaixo do peso (CommandLinesDialog).
        { key: "lines", label: "Linhas da comanda", icon: "pi pi-list", type: "command-lines" },
      ],
      bulkActions: [
        { key: "print-codes", label: "Imprimir etiquetas", icon: "pi pi-print", type: "print-codes" },
        // Zerar ≠ Excluir: retira o que está aberto e libera o cartão, mas a
        // comanda e o histórico dela continuam (ver backend/apps/restaurants/command_reset.py).
        { key: "reset", label: "Zerar comandas", icon: "pi pi-eraser", type: "command-bulk-reset" },
      ],
      rowActions: [
        { key: "codes", label: "Ver códigos", icon: "pi pi-qrcode", type: "codes" },
        { key: "history", label: "Histórico", icon: "pi pi-history", type: "route", routeName: "comanda-historico" },
      ],
    },
    columns: [
      { key: "number", label: "Comanda" },
      { key: "code", label: "Código" },
      { key: "customer_name", label: "Cliente" },
      { key: "status", label: "Status", type: "status", map: COMMAND_STATUS_LABELS },
      { key: "is_active", label: "Ativa", type: "boolean" },
    ],
    formFields: [
      { name: "number", label: "Número da comanda (opcional)", type: "number", min: 1, placeholder: "Auto = próximo número do restaurante" },
      { name: "code", label: "Código de barras/QR (opcional)", type: "text", maxlength: 40, placeholder: "Auto a partir do número" },
      { name: "customer_name", label: "Cliente (opcional)", type: "text", maxlength: 120 },
      { name: "is_active", label: "Ativa", type: "boolean", default: true },
    ],
  },
  {
    name: "clientes",
    title: "Clientes",
    endpoint: "/customers/",
    columns: [
      { key: "name", label: "Nome" },
      { key: "phone", label: "Telefone" },
      { key: "email", label: "Email" },
      { key: "group_names", label: "Grupos", type: "badges", sortable: false },
      { key: "is_active", label: "Ativo", type: "boolean" },
    ],
    formFields: [
      { name: "name", label: "Nome completo", type: "text", maxlength: 180, required: true, full: true, section: "Dados pessoais" },
      { name: "document", label: "CPF", type: "text", maxlength: 20, document: "cpf", placeholder: "000.000.000-00", section: "Dados pessoais" },
      { name: "birth_date", label: "Data de nascimento", type: "text", inputType: "date", section: "Dados pessoais" },
      { name: "phone", label: "Telefone", type: "text", required: true, maxlength: 32, placeholder: "(11) 90000-0000", section: "Contato" },
      { name: "email", label: "Email", type: "text", maxlength: 254, inputType: "email", section: "Contato" },
      { name: "groups", label: "Grupos", type: "remote-multiselect", endpoint: "/customers/groups/", optionLabel: "name", optionValue: "id", globalScope: true, full: true, section: "Dados pessoais", hint: "Um cliente pode participar de varios grupos. Cadastre-os em Clientes > Grupos." },
      { name: "internal_notes", label: "Observacoes", type: "textarea", full: true, section: "Contato" },
      { name: "is_active", label: "Ativo", type: "boolean", default: true, section: "Contato" },
      { name: "address.label", label: "Identificacao", type: "text", default: "Principal", placeholder: "Casa, trabalho...", section: "Endereco principal" },
      { name: "address.zip_code", label: "CEP", type: "text", placeholder: "00000-000", section: "Endereco principal" },
      { name: "address.street", label: "Rua / Avenida", type: "text", full: true, section: "Endereco principal" },
      { name: "address.number", label: "Numero", type: "text", section: "Endereco principal" },
      { name: "address.complement", label: "Complemento", type: "text", section: "Endereco principal" },
      { name: "address.district", label: "Bairro", type: "text", section: "Endereco principal" },
      { name: "address.city", label: "Cidade", type: "text", section: "Endereco principal" },
      { name: "address.state", label: "UF", type: "text", placeholder: "SP", maxlength: 2, section: "Endereco principal" },
      { name: "address.reference", label: "Ponto de referencia", type: "textarea", full: true, rows: 2, section: "Endereco principal" },
    ],
  },
  {
    name: "grupos-de-clientes",
    title: "Grupos de clientes",
    endpoint: "/customers/groups/",
    columns: [
      { key: "name", label: "Nome" },
      { key: "description", label: "Descricao" },
      { key: "customer_count", label: "Clientes" },
      { key: "is_active", label: "Ativo", type: "boolean" },
    ],
    formFields: [
      { name: "name", label: "Nome do grupo", type: "text", maxlength: 120, required: true, hint: "Como o grupo aparece no cadastro do cliente. Unico por conta." },
      { name: "description", label: "Descricao", type: "text", maxlength: 255, full: true, hint: "Opcional. Para quem for usar o grupo depois lembrar o criterio." },
      { name: "color", label: "Cor do selo", type: "text", inputType: "color", default: "#64748b", hint: "Grupo se le de relance na grade de clientes." },
      { name: "is_active", label: "Ativo", type: "boolean", default: true },
    ],
  },
  ...promotionResources,
  {
    name: "caixa",
    title: "Caixa",
    endpoint: "/cash-register/",
    columns: [
      { key: "status", label: "Status", type: "status", map: { open: "Aberto", closed: "Fechado" } },
      { key: "opening_amount", label: "Abertura", type: "money", align: "right" },
      { key: "expected_amount", label: "Esperado", type: "money", align: "right" },
      { key: "opened_at", label: "Aberto em", type: "date" },
      { key: "closed_at", label: "Fechado em", type: "date" },
    ],
  },

  // ── Cardapio ───────────────────────────────────────────────────────
  {
    name: "cardapio",
    title: "Produtos",
    endpoint: "/menu/products/",
    defaultParams: {
      exclude_item_types: "EQUIPMENT,FIXED_ASSET,REUSABLE_MATERIAL,CONSUMABLE,PACKAGING,INGREDIENT",
    },
    // Etiqueta de gôndola (nome, preço, EAN) para imprimir ou salvar em PDF —
    // por linha ou para a seleção inteira (components/product/ProductLabelsDialog.vue).
    pro: {
      bulkActions: [{ key: "product-labels", label: "Imprimir etiquetas", icon: "pi pi-tag", type: "product-labels" }],
      rowActions: [{ key: "product-labels", label: "Imprimir etiqueta", icon: "pi pi-tag", type: "product-labels" }],
    },
    columns: [
      { key: "logo_p", label: "Imagem", type: "image" },
      { key: "internal_code", label: "Código" },
      { key: "ean", label: "Cód. barras" },
      { key: "name", label: "Produto" },
      { key: "restaurant_names", label: "Restaurantes", type: "badges", sortable: false },
      { key: "category_name", label: "Categoria" },
      { key: "current_price", label: "Preco", type: "money", align: "right" },
      { key: "current_stock_display", label: "Estoque", align: "right" },
      { key: "sector_name", label: "Setor" },
      { key: "is_active", label: "Ativo", type: "boolean" },
    ],
    formFields: [
      // Seções (STC-021): informações básicas, preços, classificação, disponibilidade, produção.
      { name: "name", label: "Nome do produto", type: "text", maxlength: 180, required: true, full: true, section: "Informações básicas" },
      { name: "restaurants", label: "Restaurantes que utilizam o produto", type: "remote-multiselect", endpoint: "/restaurants/", optionLabel: "trade_name", optionValue: "id", globalScope: true, required: true, full: true, section: "Informações básicas", hint: "Disponibilize o mesmo produto em vários restaurantes da franquia." },
      { name: "internal_code", label: "Código interno", type: "text", required: true, maxlength: 60, section: "Informações básicas" },
      // Texto, nunca número: `0000012345670` e `12345670` são códigos
      // diferentes, e perder os zeros faria o leitor não achar o produto.
      { name: "ean", label: "Código de barras (EAN/GTIN)", type: "text", maxlength: 32, placeholder: "7891000100103", section: "Informações básicas", hint: "Opcional e único na conta. O PDV usa este código na leitura do scanner; o dígito verificador é conferido no salvamento." },
      { name: "description", label: "Descricao", type: "textarea", full: true, section: "Informações básicas" },
      { name: "logo_p_upload", label: "Imagem principal", type: "file", uploadMode: "avatar", previewField: "logo_p", full: true, section: "Imagens", hint: "Usada como capa do produto na tela inicial e no cardapio." },
      { name: "photo_uploads", label: "Galeria do produto", type: "file", uploadMode: "gallery", multiple: true, fileLimit: 20, removeField: "photo_remove_ids", previewField: "photo_list", full: true, section: "Imagens", hint: "Arraste ate 20 fotos. Use a lixeira para remover uma foto salva ou ainda pendente." },
      { name: "sector", label: "Setor principal (opcional)", type: "remote-dropdown", endpoint: "/tables/sectors/", optionLabel: "name", optionValue: "id", section: "Informações básicas" },
      // UM CAMPO DE VALOR E UM DE PROMOCIONAL, como sempre foi. Os dois gravam o CADASTRO: nenhuma tabela de desconto encosta nestes numeros.
      //
      // O que muda e o AVISO abaixo: o preco que o PDV vai cobrar pode nao ser
      // o que esta digitado aqui, porque uma tabela de desconto ativa tem
      // prioridade. Sem dizer isso no proprio campo, o gerente ve o cadastro
      // intacto, o caixa cobra outro valor, e a conclusao dele e que o sistema
      // errou — quando o sistema esta obedecendo a promocao que ele mesmo criou.
      { name: "sale_price", label: "Preco de venda (R$)", type: "decimal", required: true, section: "Preços", noticeFor: avisoDePreco },
      { name: "promotional_price", label: "Preco promocional (R$)", type: "decimal", section: "Preços", hint: "Promocional do proprio cadastro, sem data. Tabela de desconto tem prioridade sobre ele.", noticeFor: avisoDePreco },
      { name: "pricing_unit", label: "Cobranca", type: "dropdown", options: PRICING_OPTIONS, default: "unit", section: "Preços" },
      { name: "current_stock_display", label: "Quantidade em estoque", type: "text", readonly: true, default: "0 UN", module: "logistica", section: "Estoque", hint: "Saldo calculado pelo histórico de movimentações. Para corrigir a contagem, use Logística > Ajuste em lote." },
      // Categoria opcional (STC-022): pode ficar vazia — o produto aparece como "Sem categoria".
      { name: "category", label: "Categoria", type: "remote-dropdown", endpoint: "/menu/categories/", optionLabel: "name", optionValue: "id", placeholder: "Sem categoria", section: "Classificação" },
      { name: "product_type", label: "Tipo de produto", type: "dropdown", options: PRODUCT_TYPE_OPTIONS, default: "meal", section: "Classificação" },
      // Perfil fiscal (NCM/CFOP/CSOSN/aliquotas) usado ao emitir NFC-e. O mesmo
      // perfil serve vários produtos (1:N) e é cadastrado em Financeiro › Perfis fiscais.
      { name: "fiscal_profile", label: "Perfil fiscal", type: "remote-dropdown", endpoint: "/fiscal/profiles/", optionLabel: "name", optionValue: "id", placeholder: "Sem perfil (item sai sem tributação)", module: "financeiro", section: "Classificação", quickCreate: "fiscal-profile", hint: "Grupo tributário reutilizável. Cadastre em Financeiro › Perfis fiscais ou crie um novo no \"+\"." },
      { name: "production_sector", label: "Produção", type: "dropdown", options: SECTOR_OPTIONS, default: "kitchen", section: "Produção" },
      { name: "average_preparation_time", label: "Tempo de preparo (min)", type: "number", default: 15, section: "Produção" },
      // Switches de disponibilidade — alinhados em grid na seção "Disponibilidade".
      { name: "available_for_table", label: "Disponível para mesa", type: "boolean", default: true, section: "Disponibilidade" },
      { name: "available_for_counter", label: "Disponível para balcão", type: "boolean", default: true, section: "Disponibilidade" },
      // Campo do Modulo Entrega: so aparece se a conta tiver o modulo habilitado.
      { name: "available_for_delivery", label: "Disponível para entrega", type: "boolean", default: true, module: "entrega", section: "Disponibilidade" },
      // Switches de permissão — alinhados em grid na seção "Permissões".
      { name: "allows_addons", label: "Permite adicionais", type: "boolean", default: true, section: "Permissões" },
      { name: "allows_notes", label: "Permite observacoes", type: "boolean", default: true, section: "Permissões" },
      { name: "requires_variation", label: "Exigir escolha de variacao", type: "boolean", default: false, section: "Permissões" },
      // "Ativo" isolado e destacado, em sua própria seção.
      { name: "is_active", label: "Ativo", type: "boolean", default: true, section: "Status" },
    ],
  },
  {
    name: "categorias",
    title: "Categorias",
    endpoint: "/menu/categories/",
    // Compartilhadas entre restaurantes (reutilizáveis) — sem vínculo obrigatório.
    sharedAcrossRestaurants: true,
    columns: [
      { key: "logo_url", label: "Logo", type: "image" },
      { key: "name", label: "Nome" },
      { key: "display_order", label: "Ordem" },
      { key: "is_active", label: "Ativa", type: "boolean" },
    ],
    formFields: [
      RESTAURANTES_VINCULADOS,
      { name: "logo_upload", label: "Logo da categoria", type: "file", uploadMode: "avatar", previewField: "logo_url", full: true, section: "Imagem" },
      { name: "name", label: "Nome", type: "text", maxlength: 120, required: true },
      { name: "display_order", label: "Ordem de exibicao", type: "number", default: 0 },
      { name: "is_active", label: "Ativa", type: "boolean", default: true },
    ],
  },
  {
    name: "ingredientes",
    title: "Insumos",
    endpoint: "/menu/ingredients/",
    pro: {
      headerActions: [
        { key: "bulk-create", label: "Cadastrar em lote", icon: "pi pi-list", type: "route", routeName: "ingredientes-lote" },
      ],
      rowActions: [
        {
          // Para o insumo que deveria ter sido produto de revenda (ex.: bebida
          // vinculada como insumo na NF-e). O insumo continua existindo.
          key: "to-product",
          label: "Transformar em produto",
          icon: "pi pi-box",
          type: "post-detail",
          action: "to-product",
          confirmMessage:
            "Criar um produto com os dados deste insumo (nome, unidade, custo e estoque mínimo)? " +
            "As notas de entrada ainda não recebidas e o vínculo do fornecedor passam para o produto novo. " +
            "O insumo continua existindo e o saldo dele não muda.",
          confirmAcceptLabel: "Transformar",
          successSummary: () => "Produto criado",
          successDetail: (data) => `"${data.name}" já está no cadastro de produtos.`,
          errorSummary: "Não foi possível transformar em produto",
        },
      ],
    },
    // Reutilizável: vale nos restaurantes vinculados (campo RESTAURANTES_VINCULADOS).
    sharedAcrossRestaurants: true,
    // Regra de negocio (Modulo Base): o ingrediente serve para composicao/ficha
    // tecnica, SEM dados de custo/preco. Custo e estoque sao do Modulo Logistica.
    columns: [
      { key: "name", label: "Insumo" },
      { key: "unit", label: "Unidade" },
      { key: "supplier_name", label: "Fornecedor", module: "logistica" },
      { key: "current_stock_display", label: "Saldo em Estoque", align: "right" },
      { key: "minimum_stock", label: "Estoque min.", align: "right" },
      { key: "average_cost", label: "Custo medio", type: "money", align: "right", module: "logistica" },
      { key: "is_active", label: "Ativo", type: "boolean" },
    ],
    formFields: [
      RESTAURANTES_VINCULADOS,
      { name: "name", label: "Nome", type: "text", maxlength: 160, required: true, section: "Identificação" },
      { name: "unit", label: "Unidade de medida", type: "dropdown", options: UNIT_OPTIONS, section: "Identificação" },
      { name: "supplier", label: "Fornecedor padrão", type: "remote-dropdown", endpoint: "/stock/suppliers/", optionLabel: "name", optionValue: "id", placeholder: "Sem fornecedor padrão", module: "logistica", section: "Logística" },
      // Estoque mínimo (STC-031/032): opcional e só aparece com o Módulo Logística.
      { name: "minimum_stock", label: "Estoque minimo", type: "decimal", module: "logistica", section: "Logística" },
      { name: "is_active", label: "Ativo", type: "boolean", default: true, section: "Identificação" },
    ],
  },
  {
    name: "fornecedores",
    module: "logistica",
    title: "Fornecedores",
    endpoint: "/stock/suppliers/",
    sharedAcrossRestaurants: true,
    columns: [
      { key: "name", label: "Fornecedor" },
      { key: "tax_id", label: "CPF / CNPJ" },
      { key: "contact_name", label: "Contato" },
      { key: "phone", label: "Telefone" },
      { key: "email", label: "E-mail" },
      { key: "is_active", label: "Ativo", type: "boolean" },
    ],
    formFields: [
      RESTAURANTES_VINCULADOS,
      { name: "name", label: "Nome", type: "text", maxlength: 160, required: true, section: "Identificação" },
      { name: "legal_name", label: "Razão social", type: "text", maxlength: 180, section: "Identificação" },
      { name: "tax_id", label: "CPF / CNPJ", type: "text", maxlength: 18, section: "Identificação" },
      { name: "state_registration", label: "Inscrição estadual", type: "text", maxlength: 20, section: "Identificação" },
      { name: "zip_code", label: "CEP", type: "text", maxlength: 9, section: "Endereço" },
      { name: "street", label: "Logradouro", type: "text", maxlength: 160, section: "Endereço" },
      { name: "number", label: "Número", type: "text", maxlength: 20, section: "Endereço" },
      { name: "district", label: "Bairro", type: "text", maxlength: 80, section: "Endereço" },
      { name: "city", label: "Cidade", type: "text", maxlength: 80, section: "Endereço" },
      { name: "state", label: "UF", type: "text", maxlength: 2, section: "Endereço" },
      { name: "contact_name", label: "Pessoa de contato", type: "text", maxlength: 120, section: "Contato" },
      { name: "phone", label: "Telefone", type: "text", maxlength: 30, section: "Contato" },
      { name: "email", label: "E-mail", type: "text", maxlength: 254, inputType: "email", section: "Contato" },
      { name: "notes", label: "Observações", type: "textarea", full: true, section: "Observações" },
      { name: "is_active", label: "Ativo", type: "boolean", default: true, section: "Identificação" },
    ],
  },
  {
    name: "receitas",
    title: "Fichas técnicas de preparo",
    endpoint: "/menu/recipes/",
    columns: [
      { key: "product.name", label: "Produto" },
      { key: "yield_quantity", label: "Rendimento" },
      { key: "total_cost", label: "Custo total", type: "money", align: "right" },
      { key: "auto_deduct_stock", label: "Baixa auto.", type: "boolean" },
      { key: "is_active", label: "Ativa", type: "boolean" },
    ],
    formFields: [
      { name: "product", label: "Produto", type: "remote-dropdown", endpoint: "/menu/products/", optionLabel: "name", optionValue: "id", required: true, section: "Identificação" },
      { name: "yield_quantity", label: "Rendimento (porções)", type: "decimal", default: 1, section: "Identificação" },
      { name: "preparation_instructions", label: "Modo de preparo (passo a passo)", type: "textarea", rows: 8, full: true, section: "Preparo", placeholder: "Descreva cada etapa do preparo, na ordem de execução." },
      // Todo consumo de estoque do produto é definido pelos insumos da ficha.
      { name: "auto_deduct_stock", label: "Baixar insumos automaticamente", type: "boolean", default: true, module: "logistica", section: "Logística" },
      { name: "is_active", label: "Ativa", type: "boolean", default: true, section: "Status" },
    ],
  },
  {
    // Menus no estilo Shopify: listas nomeadas que os BLOCOS do site consomem
    // (carrossel de banners, barra de navegacao, vitrine de categorias). O
    // `menu_type` diz para que o menu foi feito; a `source` diz se os itens
    // sao escolhidos a mao ou respondidos por consulta.
    name: "menus",
    module: "ecommerce",
    permission: "storefront.edit",
    title: "Menus",
    endpoint: "/menu/menus/",
    pro: {
      rowActions: [
        {
          key: "resolved",
          label: "Ver itens resolvidos",
          icon: "pi pi-eye",
          type: "resolved",
          // Unico jeito de conferir um menu dinamico ("mais vendidos") antes
          // de publicar: ele nao tem item cadastrado para olhar no formulario.
          endpointSuffix: "resolved",
        },
      ],
    },
    columns: [
      { key: "name", label: "Menu" },
      { key: "slug", label: "Apelido" },
      { key: "menu_type", label: "Tipo", type: "status", map: MENU_TYPE_LABELS },
      { key: "source", label: "Origem", map: MENU_SOURCE_LABELS },
      { key: "source_category_name", label: "Categoria de origem" },
      { key: "items_count", label: "Itens", align: "right" },
      { key: "channel", label: "Canal", map: MENU_CHANNEL_LABELS },
      { key: "is_active", label: "Ativo", type: "boolean" },
    ],
    formFields: [
      { name: "name", label: "Nome do menu", type: "text", maxlength: 120, required: true, section: "Identificacao" },
      { name: "slug", label: "Apelido (handle)", type: "text", maxlength: 140, section: "Identificacao", placeholder: "navegacao-principal", hint: "Como os blocos do site apontam para este menu. Vazio ao criar gera a partir do nome." },
      { name: "menu_type", label: "Para que serve", type: "dropdown", options: MENU_TYPE_OPTIONS, default: "showcase", section: "Identificacao", hint: "Filtra o que o editor sugere em cada bloco. Nao impede usar o menu em outro lugar." },
      { name: "is_active", label: "Ativo", type: "boolean", default: true, section: "Identificacao" },
      { name: "source", label: "Origem dos itens", type: "dropdown", options: MENU_SOURCE_OPTIONS, default: "manual", section: "Conteudo", hint: "\"A mao\" usa os itens cadastrados. As demais respondem sozinhas e nunca ficam desatualizadas." },
      { name: "source_category", label: "Categoria (para \"produtos de uma categoria\")", type: "remote-dropdown", endpoint: "/menu/categories/", optionLabel: "name", optionValue: "id", placeholder: "Nenhuma", section: "Conteudo" },
      { name: "item_limit", label: "Maximo de itens (0 = todos)", type: "number", default: 0, section: "Conteudo", hint: "So vale para as origens automaticas." },
      { name: "channel", label: "Canal", type: "dropdown", options: CHANNEL_OPTIONS, default: "all", section: "Disponibilidade" },
      { name: "available_from", label: "Disponível de (HH:MM)", type: "text", placeholder: "08:00", section: "Disponibilidade" },
      { name: "available_until", label: "Disponível até (HH:MM)", type: "text", placeholder: "22:00", section: "Disponibilidade" },
    ],
  },
  {
    // Entradas de um menu. Cada uma aponta para um produto, uma categoria, uma
    // imagem (banner) ou um link proprio — e pode ter um item pai, formando os
    // submenus da barra de navegacao (ate 3 niveis, como no Shopify).
    name: "menu-itens",
    module: "ecommerce",
    permission: "storefront.edit",
    title: "Itens de Menu",
    endpoint: "/menu/menu-items/",
    columns: [
      { key: "menu", label: "Menu", showInList: false },
      { key: "label", label: "Item" },
      { key: "image", label: "Foto", type: "image" },
      { key: "item_type", label: "Tipo", type: "status", map: MENU_ITEM_TYPE_LABELS },
      { key: "product_name", label: "Produto" },
      { key: "category_name", label: "Categoria" },
      { key: "url", label: "Link" },
      { key: "display_order", label: "Ordem", align: "right" },
      { key: "children_count", label: "Subitens", align: "right" },
      { key: "is_active", label: "Ativo", type: "boolean" },
    ],
    formFields: [
      { name: "menu", label: "Menu", type: "remote-dropdown", endpoint: "/menu/menus/", optionLabel: "name", optionValue: "id", required: true, section: "Onde entra" },
      { name: "parent", label: "Item pai (submenu)", type: "remote-dropdown", endpoint: "/menu/menu-items/", optionLabel: "label", optionValue: "id", placeholder: "Nenhum (item de topo)", section: "Onde entra", hint: "Ate 3 niveis. Use para os submenus da barra de navegacao." },
      { name: "display_order", label: "Ordem", type: "number", default: 0, section: "Onde entra" },
      { name: "item_type", label: "Tipo do item", type: "dropdown", options: MENU_ITEM_TYPE_OPTIONS, default: "product", required: true, section: "Conteudo", hint: "Decide qual campo abaixo e obrigatorio." },
      { name: "product", label: "Produto", type: "remote-dropdown", endpoint: "/menu/products/", optionLabel: "name", optionValue: "id", placeholder: "Nenhum", section: "Conteudo" },
      { name: "category", label: "Categoria", type: "remote-dropdown", endpoint: "/menu/categories/", optionLabel: "name", optionValue: "id", placeholder: "Nenhuma", section: "Conteudo" },
      { name: "url", label: "Link", type: "text", maxlength: 500, full: true, placeholder: "/promocoes ou https://...", section: "Conteudo" },
      // `previewField` é obrigatório aqui: sem ele a prévia cai no padrão
      // `record.url` — que num item de menu é o LINK de destino, não a foto.
      // O formulário mostrava um <img src="/combos"> quebrado no lugar da
      // imagem salva, e a foto parecia nunca ter sido gravada.
      { name: "image", label: "Imagem", type: "file", uploadMode: "avatar", previewField: "image", accept: "image/jpeg,image/png,image/webp,image/avif,image/gif", section: "Conteudo", hint: "Obrigatoria no tipo Imagem. Nos demais, substitui a foto padrao do produto/categoria." },
      { name: "title", label: "Titulo exibido", type: "text", maxlength: 180, section: "Aparencia", hint: "Vazio herda o nome do produto/categoria." },
      { name: "subtitle", label: "Subtitulo", type: "text", maxlength: 255, full: true, section: "Aparencia" },
      { name: "opens_in_new_tab", label: "Abrir em nova aba", type: "boolean", default: false, section: "Aparencia" },
      { name: "override_price", label: "Preco so neste menu (R$)", type: "decimal", section: "Aparencia", hint: "So para item de produto. Vazio usa o preco do cadastro." },
      { name: "is_active", label: "Ativo", type: "boolean", default: true, section: "Aparencia" },
    ],
  },
  {
    name: "adicionais",
    title: "Adicionais",
    endpoint: "/menu/addons/",
    // Reutilizável: vale nos restaurantes vinculados (campo RESTAURANTES_VINCULADOS).
    sharedAcrossRestaurants: true,
    columns: [
      { key: "name", label: "Adicional" },
      { key: "price", label: "Preco", type: "money", align: "right" },
      { key: "production_sector", label: "Setor" },
      { key: "is_active", label: "Ativo", type: "boolean" },
    ],
    formFields: [
      RESTAURANTES_VINCULADOS,
      { name: "name", label: "Nome", type: "text", maxlength: 120, required: true },
      { name: "price", label: "Preco (R$)", type: "decimal", required: true },
      { name: "production_sector", label: "Setor", type: "dropdown", options: SECTOR_OPTIONS },
      // O vínculo com produtos é gerenciado na edição do PRODUTO (não aqui).
      { name: "is_active", label: "Ativo", type: "boolean", default: true },
      // Sem este vínculo, "bacon extra" vende sem tirar bacon do estoque.
      { name: "ingredient", label: "Insumo consumido", type: "remote-dropdown", endpoint: "/menu/ingredients/", optionLabel: "name", optionValue: "id", placeholder: "Nenhum (apenas comercial)", module: "logistica", section: "Consumo de estoque" },
      { name: "consumption_quantity", label: "Quantidade por unidade vendida", type: "decimal", module: "logistica", section: "Consumo de estoque", hint: "Quanto do insumo sai a cada adicional vendido." },
      { name: "consumption_unit", label: "Unidade do consumo", type: "dropdown", options: UNIT_OPTIONS, module: "logistica", section: "Consumo de estoque", hint: "Precisa ser da mesma grandeza da unidade do insumo." },
    ],
  },

  // ── Estoque ────────────────────────────────────────────────────────
  {
    name: "estoque",
    module: "logistica",
    title: "Estoque",
    endpoint: "/stock/movements/",
    // A posicao de estoque manda o operador para ca com o insumo ja escolhido.
    pro: {
      linkFilters: [
        { key: "ingredient", label: "um insumo" },
        { key: "location", label: "um local" },
      ],
    },
    columns: [
      { key: "item_name", label: "Item / Insumo" },
      { key: "location_name", label: "Local" },
      { key: "movement_type", label: "Movimento", type: "status", map: MOVEMENT_TYPE_LABELS },
      { key: "quantity", label: "Qtd.", align: "right" },
      { key: "stock_unit", label: "Unid.", align: "center" },
      { key: "total_cost", label: "Custo", type: "money", align: "right" },
      { key: "created_at", label: "Data", type: "date" },
    ],
  },
  {
    name: "locais-estoque",
    module: "logistica",
    title: "Locais de Estoque",
    endpoint: "/stock/locations/",
    columns: [
      { key: "name", label: "Local" },
      { key: "description", label: "Descricao" },
      { key: "is_active", label: "Ativo", type: "boolean" },
    ],
    formFields: [
      { name: "name", label: "Nome do local", type: "text", maxlength: 120, required: true },
      { name: "description", label: "Descricao", type: "textarea", full: true },
      { name: "is_active", label: "Ativo", type: "boolean", default: true },
    ],
  },
  {
    // Lista das entradas. O documento em si (cabecalho + linhas) tem tela
    // propria: um formulario de campos fixos nao da conta de uma lista de
    // insumos que cresce enquanto o operador digita.
    name: "estoque-entradas",
    documentView: true,
    pro: {
      primaryAction: { label: "Nova entrada", icon: "pi pi-plus", route: "estoque-entrada-nova" },
      detailRoute: "estoque-entrada-documento",
      // Recompra do mesmo fornecedor e a rotina: abre a nova entrada com as
      // linhas da anterior ja preenchidas, para so ajustar o que mudou.
      headerActions: [
        { key: "copy-last-entry", label: "Copiar última entrada", icon: "pi pi-copy", type: "route", routeName: "estoque-entrada-nova", query: { copy: "last" } },
      ],
      rowActions: [
        { label: "Duplicar entrada", icon: "pi pi-copy", type: "duplicate", routeName: "estoque-entrada-nova" },
      ],
    },
    module: "logistica",
    title: "Entradas de Estoque",
    endpoint: "/stock/entries/",
    columns: [
      { key: "effective_date", label: "Data", type: "date" },
      { key: "document_number", label: "Documento" },
      { key: "supplier", label: "Fornecedor" },
      { key: "location_name", label: "Local" },
      { key: "status", label: "Situação", type: "status", map: STOCK_DOC_STATUS_LABELS },
    ],
  },
  consumptionMenuResource,
  {
    name: "estoque-saidas",
    documentView: true,
    pro: {
      primaryAction: { label: "Nova saída", icon: "pi pi-plus", route: "estoque-saida-nova" },
      detailRoute: "estoque-saida-documento",
      headerActions: [
        { key: "copy-last-exit", label: "Copiar última saída", icon: "pi pi-copy", type: "route", routeName: "estoque-saida-nova", query: { copy: "last" } },
      ],
      rowActions: [
        { label: "Duplicar saída", icon: "pi pi-copy", type: "duplicate", routeName: "estoque-saida-nova" },
      ],
    },
    module: "logistica",
    title: "Saídas de estoque",
    endpoint: "/stock/exits/",
    columns: [
      { key: "effective_date", label: "Data", type: "date" },
      { key: "exit_type", label: "Tipo", type: "status", map: STOCK_EXIT_TYPE_LABELS },
      { key: "location_name", label: "Local" },
      { key: "reason", label: "Motivo" },
      { key: "status", label: "Situação", type: "status", map: STOCK_DOC_STATUS_LABELS },
    ],
  },
  {
    // Somente leitura: um lote nasce da confirmacao de uma entrada, e e o
    // movimento positivo dela que explica de onde veio o saldo.
    name: "estoque-lotes",
    module: "logistica",
    title: "Lotes e Validades",
    endpoint: "/stock/lots/",
    columns: [
      { key: "code", label: "Lote" },
      { key: "ingredient_name", label: "Insumo" },
      { key: "location_name", label: "Local" },
      { key: "quantity", label: "Saldo", align: "right" },
      { key: "entered_at", label: "Entrada", type: "date" },
      { key: "expires_at", label: "Validade", type: "date" },
      { key: "status", label: "Situação", type: "status", map: STOCK_LOT_STATUS_LABELS },
    ],
  },
  {
    name: "etiquetas-estoque",
    module: "logistica",
    title: "Modelos de Etiqueta",
    endpoint: "/stock/label-templates/",
    columns: [
      { key: "name", label: "Modelo" },
      { key: "width_mm", label: "Largura (mm)", align: "right" },
      { key: "height_mm", label: "Altura (mm)", align: "right" },
      { key: "code_type", label: "Código", type: "status", map: LABEL_CODE_TYPE_LABELS },
      { key: "is_active", label: "Ativo", type: "boolean" },
    ],
    formFields: [
      { name: "name", label: "Nome do modelo", type: "text", maxlength: 120, required: true, section: "Identificação" },
      { name: "code_type", label: "Tipo de codigo", type: "dropdown", options: LABEL_CODE_TYPE_OPTIONS, section: "Identificação" },
      { name: "is_active", label: "Ativo", type: "boolean", default: true, section: "Identificação" },
      { name: "width_mm", label: "Largura (mm)", type: "decimal", default: 60, required: true, section: "Papel" },
      { name: "height_mm", label: "Altura (mm)", type: "decimal", default: 40, required: true, section: "Papel" },
      { name: "margin_mm", label: "Margem (mm)", type: "decimal", default: 2, section: "Papel" },
      { name: "columns", label: "Etiquetas por linha", type: "number", default: 1, section: "Papel" },
      { name: "font_size_pt", label: "Tamanho da fonte (pt)", type: "decimal", default: 8, section: "Papel" },
      { name: "show_ingredient", label: "Mostrar insumo", type: "boolean", default: true, section: "Campos impressos" },
      { name: "show_lot_code", label: "Mostrar código de barras", type: "boolean", default: true, section: "Campos impressos" },
      { name: "show_supplier_lot", label: "Mostrar lote do fornecedor", type: "boolean", default: true, section: "Campos impressos" },
      { name: "show_entered_at", label: "Mostrar data de entrada", type: "boolean", default: true, section: "Campos impressos" },
      { name: "show_expires_at", label: "Mostrar validade", type: "boolean", default: true, section: "Campos impressos" },
      { name: "show_quantity", label: "Mostrar quantidade", type: "boolean", default: true, section: "Campos impressos" },
      { name: "show_location", label: "Mostrar local", type: "boolean", default: true, section: "Campos impressos" },
      { name: "custom_text", label: "Texto livre", type: "text", maxlength: 200, full: true, section: "Campos impressos" },
    ],
  },

  // ── Delivery ───────────────────────────────────────────────────────
  {
    name: "zonas-entrega",
    module: "entrega",
    title: "Zonas de Entrega",
    endpoint: "/delivery/zones/",
    columns: [
      { key: "name", label: "Zona" },
      { key: "min_radius_km", label: "Raio min. (km)", align: "right" },
      { key: "max_radius_km", label: "Raio max. (km)", align: "right" },
      { key: "delivery_fee", label: "Taxa", type: "money", align: "right" },
      { key: "estimated_minutes", label: "Tempo (min)", align: "right" },
      { key: "is_active", label: "Ativo", type: "boolean" },
    ],
    formFields: [
      { name: "name", label: "Nome da zona", type: "text", maxlength: 120, required: true },
      { name: "min_radius_km", label: "Raio minimo (km)", type: "decimal" },
      { name: "max_radius_km", label: "Raio maximo (km)", type: "decimal", required: true },
      { name: "delivery_fee", label: "Taxa de entrega (R$)", type: "decimal" },
      { name: "estimated_minutes", label: "Tempo estimado (min)", type: "number" },
      { name: "is_active", label: "Ativo", type: "boolean", default: true },
    ],
  },
  {
    name: "entregadores",
    module: "entrega",
    title: "Entregadores",
    endpoint: "/delivery/deliverymen/",
    columns: [
      { key: "name", label: "Nome" },
      { key: "phone", label: "Telefone" },
      { key: "vehicle_type", label: "Veiculo", map: VEHICLE_TYPE_LABELS },
      { key: "vehicle_plate", label: "Placa" },
      { key: "is_active", label: "Ativo", type: "boolean" },
    ],
    formFields: [
      { name: "name", label: "Nome completo", type: "text", maxlength: 160, required: true },
      { name: "phone", label: "Telefone", type: "text", maxlength: 32 },
      { name: "vehicle_type", label: "Tipo de veiculo", type: "dropdown", options: VEHICLE_OPTIONS },
      { name: "vehicle_plate", label: "Placa", type: "text", maxlength: 20 },
      { name: "is_active", label: "Ativo", type: "boolean", default: true },
    ],
  },

  // ── Pagamentos ─────────────────────────────────────────────────────
  {
    // A forma de pagamento pertence a UM restaurante (PaymentMethod é TenantModel) e
    // todo restaurante novo nasce com o mesmo conjunto padrão (apps/payments/defaults.py):
    // com mais de um restaurante a conta tem vários "Dinheiro"/"PIX" homônimos. Por isso
    // NÃO é `globalScope` — a lista segue o restaurante do seletor do topo e o formulário
    // ganha o campo "Restaurante" (injetado por ResourceFormView) — e a coluna
    // `restaurant_name` distingue os homônimos quando o escopo é "Todos".
    name: "formas-pagamento",
    title: "Formas de Pagamento",
    endpoint: "/payments/methods/",
    columns: [
      { key: "name", label: "Forma" },
      { key: "restaurant_name", label: "Restaurante" },
      { key: "method_type", label: "Tipo", map: PAYMENT_METHOD_TYPE_LABELS },
      { key: "requires_reference", label: "Exige referencia", type: "boolean" },
      { key: "is_active", label: "Ativo", type: "boolean" },
    ],
    formFields: [
      { name: "name", label: "Nome", type: "text", maxlength: 80, required: true },
      { name: "method_type", label: "Tipo", type: "dropdown", required: true, options: PAYMENT_TYPE_OPTIONS },
      { name: "requires_reference", label: "Exige referencia", type: "boolean", default: false },
      { name: "is_active", label: "Ativo", type: "boolean", default: true },
    ],
  },
  {
    name: "pagamentos",
    module: "financeiro",
    title: "Historico de Pagamentos",
    endpoint: "/payments/",
    globalScope: true,
    columns: [
      { key: "order", label: "Pedido" },
      { key: "payment_method_name", label: "Forma" },
      { key: "amount", label: "Valor", type: "money", align: "right" },
      { key: "change_amount", label: "Troco", type: "money", align: "right" },
      { key: "created_at", label: "Data", type: "date" },
    ],
  },

  // ── Fiscal ─────────────────────────────────────────────────────────
  {
    name: "notas-fiscais",
    module: "financeiro",
    title: "Notas Fiscais",
    endpoint: "/invoices/",
    globalScope: true,
    pro: invoiceProConfig,
    columns: invoiceColumns,
  },
  {
    // Grupo tributario reutilizavel: quem escolhe o perfil e o PRODUTO (1:N),
    // igual a categoria. Nao pertence a restaurante nenhum — e da conta.
    name: "perfis-fiscais",
    module: "financeiro",
    title: "Perfis Fiscais",
    endpoint: "/fiscal/profiles/",
    sharedAcrossRestaurants: true,
    columns: [
      { key: "name", label: "Perfil" },
      { key: "ncm", label: "NCM" },
      { key: "cfop", label: "CFOP" },
      { key: "csosn", label: "CSOSN" },
      { key: "cst_icms", label: "CST ICMS" },
      { key: "ibs_cbs_cst", label: "CST IBS/CBS" },
      { key: "ibs_cbs_cclass_trib", label: "cClassTrib" },
      { key: "is_default", label: "Padrao", type: "boolean" },
      { key: "is_active", label: "Ativo", type: "boolean" },
    ],
    formFields: [
      RESTAURANTES_VINCULADOS,
      { name: "name", label: "Nome do perfil", type: "text", maxlength: 120, required: true, full: true, placeholder: "Ex.: Bebida, Prato padrao", section: "Identificacao", hint: "Como voce vai reconhecer este grupo tributario ao cadastrar um produto." },
      { name: "ncm", label: "NCM", type: "text", maxlength: 8, placeholder: "22021000", section: "Classificacao", hint: "8 digitos. Obrigatorio na NF-e/NFC-e." },
      { name: "cest", label: "CEST", type: "text", maxlength: 7, placeholder: "0300100", section: "Classificacao", hint: "Somente para produtos sujeitos a substituicao tributaria." },
      { name: "cfop", label: "CFOP de venda", type: "text", maxlength: 4, default: "5102", placeholder: "5102", section: "Classificacao", hint: "5102 = venda dentro do estado. 6102 = fora do estado." },
      { name: "origem", label: "Origem da mercadoria", type: "dropdown", options: FISCAL_ORIGEM_OPTIONS, default: "0", section: "Classificacao" },
      { name: "csosn", label: "CSOSN (Simples Nacional)", type: "dropdown", options: FISCAL_CSOSN_OPTIONS, placeholder: "Selecione se a empresa e do Simples", section: "ICMS", hint: "Use este campo quando o CRT da empresa for Simples Nacional." },
      { name: "cst_icms", label: "CST ICMS (Regime Normal)", type: "dropdown", options: FISCAL_CST_ICMS_OPTIONS, placeholder: "Selecione se a empresa e do Regime Normal", section: "ICMS", hint: "Preencha CSOSN ou CST ICMS — o que valer para o enquadramento da empresa." },
      { name: "icms_rate", label: "Aliquota ICMS (%)", type: "decimal", default: 0, section: "ICMS" },
      { name: "pis_cst", label: "CST PIS", type: "dropdown", options: FISCAL_CST_PIS_COFINS_OPTIONS, default: "49", section: "PIS / COFINS" },
      { name: "pis_rate", label: "Aliquota PIS (%)", type: "decimal", default: 0, section: "PIS / COFINS" },
      { name: "cofins_cst", label: "CST COFINS", type: "dropdown", options: FISCAL_CST_PIS_COFINS_OPTIONS, default: "49", section: "PIS / COFINS" },
      { name: "cofins_rate", label: "Aliquota COFINS (%)", type: "decimal", default: 0, section: "PIS / COFINS" },
      { name: "ibs_cbs_cst", label: "CST do IBS/CBS", type: "dropdown", options: FISCAL_CST_IBS_CBS_OPTIONS, placeholder: "Selecione", section: "IBS / CBS (reforma tributaria)", hint: "Um CST so para os dois tributos. A aliquota NAO e cadastrada aqui: vem do ano da emissao (2027: CBS 10,4%, IBS 0,1%)." },
      { name: "ibs_cbs_cclass_trib", label: "Classificacao tributaria (cClassTrib)", type: "text", maxlength: 6, placeholder: "000001", section: "IBS / CBS (reforma tributaria)", hint: "6 digitos, comeca pelo CST (ex.: 200047 = prato preparado na casa, com reducao de 40%; 000001 = revenda e bebida alcoolica). Confirme com o contador." },
      { name: "ibs_cbs_reducao", label: "Reducao de aliquota (%)", type: "decimal", default: 0, section: "IBS / CBS (reforma tributaria)", hint: "So nos CST 200 e 515 (ex.: 60 = paga 40% da aliquota). Deixe 0 nos outros." },
      { name: "ibs_cbs_diferimento", label: "Diferimento (%)", type: "decimal", default: 0, section: "IBS / CBS (reforma tributaria)", hint: "So nos CST 510 e 515. Deixe 0 nos outros." },
      { name: "approx_tax_rate", label: "Tributos aprox. (Lei 12.741) (%)", type: "decimal", default: 0, full: true, section: "Outros", hint: "Obrigatório (Lei 12.741): o cupom mostra o tributo aproximado. Com 0% sai R$ 0,00 — use o percentual da tabela do IBPT para o NCM." },
      { name: "is_default", label: "Sugerir como padrao", type: "boolean", default: false, section: "Outros", hint: "Destaca este perfil no cadastro de produtos. Nao altera sozinho a emissao." },
      { name: "is_active", label: "Ativo", type: "boolean", default: true, section: "Outros" },
    ],
  },

  // ── Impressao ──────────────────────────────────────────────────────
  {
    name: "impressoras",
    title: "Impressoras",
    endpoint: "/printers/",
    columns: [
      { key: "name", label: "Nome" },
      { key: "sector_name", label: "Setor" },
      { key: "driver_type", label: "Driver", map: PRINTER_DRIVER_LABELS },
      { key: "connection_type", label: "Conexao", map: PRINTER_CONNECTION_LABELS },
      { key: "endpoint", label: "Dispositivo / porta" },
      { key: "cash_drawer_enabled", label: "Gaveta", type: "boolean" },
      { key: "is_active", label: "Ativa", type: "boolean" },
    ],
    formFields: [
      { name: "name", label: "Nome", type: "text", maxlength: 120, required: true },
      { name: "driver_type", label: "Driver", type: "dropdown", options: PRINTER_DRIVER_OPTIONS, default: "browser" },
      { name: "connection_type", label: "Tipo de conexao", type: "dropdown", options: PRINTER_CONNECTION_OPTIONS, default: "windows", required: true },
      { name: "sector", label: "Setor (opcional)", type: "remote-dropdown", endpoint: "/tables/sectors/", optionLabel: "name", optionValue: "id", placeholder: "Todos os setores" },
      { name: "endpoint", label: "Impressora do Windows ou porta serial", type: "text", maxlength: 255, placeholder: "Ex.: EPSON TM-T20 ou COM3", hint: "Obrigatorio para conexao Windows/USB ou serial." },
      { name: "host", label: "Endereco IP", type: "text", placeholder: "192.168.1.100", hint: "Obrigatorio para conexao TCP/IP." },
      { name: "port", label: "Porta TCP", type: "number", default: 9100, min: 1 },
      { name: "timeout_seconds", label: "Timeout (segundos)", type: "number", default: 10, min: 1 },
      { name: "auto_print", label: "Imprimir automaticamente", type: "boolean", default: false },
      { name: "cash_drawer_enabled", label: "Abrir gaveta de dinheiro", type: "boolean", default: false, hint: "Exige driver ESC/POS. A gaveta abre junto com a venda em dinheiro e com os comprovantes de caixa." },
      { name: "cash_drawer_pin", label: "Saida da gaveta", type: "dropdown", options: PRINTER_DRAWER_PIN_OPTIONS, default: 2, hint: "Saida acionada no conector RJ12 da impressora." },
      { name: "cash_drawer_on_ms", label: "Pulso ligado (ms)", type: "number", default: 100, min: 1, max: 510, hint: "Comece por 100 ms e so aumente se a gaveta nao destravar." },
      { name: "cash_drawer_off_ms", label: "Intervalo desligado (ms)", type: "number", default: 400, min: 1, max: 510, hint: "Precisa ser maior ou igual ao tempo ligado." },
      { name: "settings", label: "Configuracoes avancadas (JSON)", type: "json", default: {}, full: true, rows: 4, hint: "Opcional. Use somente para parametros especificos do equipamento." },
      { name: "is_active", label: "Ativa", type: "boolean", default: true },
    ],
  },
  {
    name: "balancas",
    title: "Balanças",
    endpoint: "/scales/",
    columns: [
      { key: "name", label: "Nome" },
      { key: "sector_name", label: "Setor" },
      { key: "protocol", label: "Protocolo", map: SCALE_PROTOCOL_LABELS },
      { key: "port", label: "Porta" },
      { key: "auto_print", label: "Auto-lancamento", type: "boolean" },
      { key: "is_active", label: "Ativa", type: "boolean" },
    ],
    formFields: [
      { name: "name", label: "Nome", type: "text", maxlength: 120, required: true },
      { name: "sector", label: "Setor (opcional)", type: "remote-dropdown", endpoint: "/tables/sectors/", optionLabel: "name", optionValue: "id", placeholder: "Todos os setores" },
      { name: "protocol", label: "Protocolo", type: "dropdown", options: SCALE_PROTOCOL_OPTIONS, default: "generic" },
      { name: "port", label: "Porta serial (agente local)", type: "text", maxlength: 64, placeholder: "COM3 ou /dev/ttyUSB0" },
      { name: "product", label: "Produto por kilo", type: "remote-dropdown", endpoint: "/menu/products/", optionLabel: "name", optionValue: "id", placeholder: "Nenhum produto vinculado" },
      { name: "printer", label: "Impressora da nota de pesagem", type: "remote-dropdown", endpoint: "/printers/", optionLabel: "name", optionValue: "id", placeholder: "Nenhuma impressora vinculada" },
      { name: "reading_max_age_seconds", label: "Validade da leitura (segundos)", type: "number", default: 120 },
      { name: "auto_print", label: "Lançar e imprimir automaticamente ao estabilizar", type: "boolean", default: false, hint: "Usa o tempo de estabilização definido no cadastro do restaurante." },
      { name: "settings", label: "Configuracoes avancadas (JSON)", type: "json", default: {}, full: true, rows: 4, hint: "Opcional. Parametros adicionais usados pelo agente local." },
      { name: "is_active", label: "Ativa", type: "boolean", default: true },
    ],
  },

  // ── Gestao ─────────────────────────────────────────────────────────
  {
    name: "setores",
    title: "Setores",
    endpoint: "/tables/sectors/",
    columns: [
      { key: "name", label: "Setor" },
      { key: "is_active", label: "Ativo", type: "boolean" },
    ],
    formFields: [
      { name: "name", label: "Nome do setor", type: "text", maxlength: 80, required: true },
      { name: "is_active", label: "Ativo", type: "boolean", default: true },
    ],
  },
  {
    name: "restaurantes",
    title: "Restaurantes",
    endpoint: "/restaurants/",
    globalScope: true,
    pro: {
      // A configuração fiscal (emitente, CSC, certificado, Focus NFe) tem tela
      // própria — é um cadastro à parte, com dados e riscos próprios, e ficava
      // disputando o salvamento com o cadastro do restaurante quando morava
      // dentro dele. Ver views/RestaurantFiscalConfigView.vue.
      rowActions: [
        {
          key: "fiscal",
          label: "Configuração fiscal (Focus NFe)",
          icon: "pi pi-receipt",
          type: "route",
          routeName: "restaurante-fiscal",
          module: "financeiro",
        },
      ],
    },
    columns: [
      { key: "logo_url", label: "Logo", type: "image" },
      { key: "trade_name", label: "Nome fantasia" },
      { key: "legal_name", label: "Razao social" },
      { key: "city", label: "Cidade" },
      { key: "state", label: "UF" },
      { key: "is_active", label: "Ativo", type: "boolean" },
    ],
    formFields: [
      { name: "logo_upload", label: "Logo da empresa", type: "file", uploadMode: "avatar", previewField: "logo_url", full: true, section: "Identidade visual" },
      { name: "trade_name", label: "Nome fantasia", type: "text", maxlength: 180, required: true },
      { name: "legal_name", label: "Razao social", type: "text", required: true, maxlength: 180 },
      { name: "cnpj", label: "CNPJ (opcional)", type: "text", maxlength: 18, document: "cnpj", placeholder: "00.000.000/0000-00" },
      { name: "phone", label: "Telefone", type: "text", maxlength: 32 },
      { name: "email", label: "Email", type: "text", maxlength: 254, inputType: "email" },
      { name: "address", label: "Endereco", type: "text", maxlength: 255, full: true },
      { name: "district", label: "Bairro", type: "text", maxlength: 120 },
      { name: "city", label: "Cidade", type: "text", maxlength: 120 },
      { name: "state", label: "UF", type: "text", maxlength: 2, placeholder: "SP" },
      { name: "zip_code", label: "CEP", type: "text", maxlength: 16, placeholder: "00000-000" },
      { name: "default_service_fee_percent", label: "Taxa de servico (%)", type: "decimal", default: 10, section: "Operacao" },
      { name: "require_open_cash_register", label: "Exigir caixa aberto para pagamentos", type: "boolean", default: true, section: "Operacao" },
      { name: "allow_change_on_non_cash", label: "Permitir troco em cartão, PIX e voucher", type: "boolean", default: true, section: "Operacao", hint: "Desligado, só o dinheiro dá troco: no cartão, PIX ou voucher o valor recebido não pode passar do restante da conta. Vale para o PDV desktop, o PDV web e o servidor." },
      { name: "cash_closing_tolerance", label: "Margem de diferença no fechamento (R$)", type: "decimal", default: 0.5, min: 0, max: 100, section: "Operacao", hint: "Diferença de gaveta aceita sem gerente, em falta ou sobra (ex.: 0,50). Acima dela o fechamento vai para aprovação gerencial. A diferença real continua registrada no caixa. 0 exige aprovação para qualquer centavo." },
      { name: "ip_server_local", label: "IP server local", type: "text", placeholder: "192.168.0.10:8000", section: "Operacao", hint: "O endereço do servidor da loja na rede interna. O PDV e o app do garçom pegam este IP na nuvem ao logar — não é preciso digitar em cada aparelho. Vazio = o restaurante usa só a nuvem." },
      { name: "somente_nuvem", label: "Usar só a nuvem (ignorar o IP server local)", type: "boolean", default: false, section: "Operacao", hint: "Ligado, o PDV e o app do garçom entram e ficam na nuvem mesmo com o IP server local preenchido. Use quando o servidor da loja estiver fora de uso." },
      { name: "max_commands_per_table", label: "Comandas por mesa (0 = sem limite)", type: "number", default: 4, min: 0, section: "Operacao", hint: "Quantas comandas podem ficar vinculadas à mesma mesa. O servidor barra a próxima com aviso no PDV e no app do garçom." },
      { name: "cancellation_grace_seconds", label: "Carência de cancelamento (segundos)", type: "number", default: 0, min: 0, max: 600, section: "Operacao", hint: "Tempo entre enviar para a cozinha e a comanda sair de fato. Dentro dele, cancelar não pede a senha do caixa nem imprime cupom de cancelamento. 0 desliga." },
      { name: "cancel_without_password", label: "Cancelar item e pedido sem senha", type: "boolean", default: false, section: "Operacao", hint: "Ligado, qualquer usuário da loja cancela item e pedido (no PDV, na web e no app do garçom) sem a senha do restaurante. O cancelamento continua registrado com quem fez e o motivo. Desconto continua pedindo senha." },
      { name: "item_cancel_window_seconds", label: "Prazo para cancelar item na produção (segundos)", type: "number", default: 0, min: 0, max: 3600, section: "Operacao", hint: "Conta DEPOIS que o item chega à cozinha. Passado o prazo, cancelar o item exige autorização de um supervisor. 0 desliga." },
      { name: "pdv_layout", label: "Layout do PDV", type: "dropdown", options: [{ label: "Restaurante", value: "restaurant" }, { label: "Mercado", value: "market" }], default: "restaurant", section: "Operacao", hint: "A tela de venda do StarChef Desktop. Restaurante: produtos em cartões, escolhidos com as setas e o Espaço. Mercado: frente de caixa com leitor de código e lista de itens. Muda ao abrir o PDV ou em segundos com ele aberto." },
      { name: "auto_print_receipt", label: "Imprimir recibo automaticamente ao concluir a venda", type: "boolean", default: true, section: "Impressão", hint: "Desligado, o PDV não imprime o recibo sozinho. O botão Imprimir recibo continua funcionando." },
      // QUANDO a NFC-e sai (`backend/apps/restaurants/emissao_da_nota.py`).
      { name: "nfce_emission_mode", label: "Emissão da NFC-e", type: "radio", default: "always", section: "Impressão", full: true, options: [
        { value: "always", label: "Sempre emitir", hint: "A nota é emitida sozinha ao concluir a venda." },
        { value: "on_print", label: "Emitir ao confirmar a impressão", hint: "O PDV pergunta se imprime a NFC-e: só o \"Imprimir\" emite. Cancelar deixa a venda sem nota. Liga a pergunta abaixo." },
        { value: "never", label: "Nunca emitir", hint: "Nenhuma nota sai sozinha. Dá para emitir pelo botão Emitir NFC-e do pedido." },
      ] },
      { name: "ask_print_danfe", label: "Perguntar antes de imprimir a NFC-e", type: "boolean", default: false, section: "Impressão", travadoPor: { campo: "nfce_emission_mode", valores: ["on_print"], valor: true }, hint: "Ligado, ao concluir a venda o PDV pergunta se imprime o DANFE (ENTER imprime, ESC cancela). No modo \"Sempre emitir\" só o papel depende da resposta; no \"Emitir ao confirmar a impressão\" ela fica sempre ligada." },
      { name: "print_cancellation_receipt", label: "Imprimir comprovante ao cancelar pedido", type: "boolean", default: false, section: "Impressão", hint: "Ligado, cancelar um pedido imprime o comprovante com itens, valor, motivo e quem autorizou. Pedido vazio descartado não imprime." },
      { name: "quick_scale_command_timeout_seconds", label: "Tempo para ler comanda na Balança Rápida (segundos)", type: "number", default: 45, min: 10, max: 600, section: "Balança Rápida", hint: "Prazo compartilhado por todos os terminais do restaurante. Ao vencer, a pesagem é cancelada." },
      { name: "quick_scale_stability_seconds", label: "Tempo de estabilização da Balança Rápida (segundos)", type: "number", default: 3, min: 1, max: 30, section: "Balança Rápida", hint: "Quanto tempo o peso deve permanecer dentro da tolerância antes de ser aceito. Vale para todas as balanças e terminais deste restaurante." },
      // O CODIGO DE QUEM LANCOU, para aparelho compartilhado.
      //
      // Nasce desligado: uma exigencia nova que nasce ligada tranca o lancamento
      // no dia do deploy, com o salao cheio e ninguem sabendo que codigo digitar.
      { name: "require_operator_code", label: "Pedir código do operador no app do garçom", type: "boolean", default: false, section: "Operacao", hint: "Para totem ou aparelho compartilhado: antes de criar pedido ou lançar item, o app pede um código (só números) e o grava no registro. E atribuição, nao senha: qualquer número é aceito e ele nao da permissão de nada. Aparece na nota como \"Operador: nome - código\"." },
      // O operador digita a senha comum; a API gera a hash e nunca devolve o valor.
      { name: "cash_action_password", label: "Definir senha de ações do caixa", type: "password", configuredField: "has_cash_action_password", placeholder: "Digite a senha desejada (ex.: 123)", section: "Operacao", full: true, hint: "As bolinhas indicam que já existe uma senha salva. Digite apenas para substituir. Não cole uma hash." },
    ],
  },
  {
    // Terminais (instalações) que já operaram na conta. O cadastro nasce
    // sozinho na primeira operação de cada terminal — esta tela existe para
    // dar nome ao que seria um UUID ("Balcão 01" em vez de "Navegador a1b2c3",
    // que é o que aparece na mensagem de caixa ocupado) e para revogar uma
    // instalação que não deve mais abrir caixa.
    name: "terminais",
    title: "Terminais do PDV",
    endpoint: "/pdv-terminals/",
    globalScope: true,
    module: "base",
    columns: [
      { key: "name", label: "Terminal" },
      { key: "installation_id", label: "Instalacao" },
      { key: "device_type", label: "Tipo", type: "status", map: TERMINAL_TYPE_LABELS },
      { key: "role", label: "Papel", type: "status", map: TERMINAL_ROLE_LABELS },
      { key: "restaurant_name", label: "Restaurante" },
      { key: "last_seen_at", label: "Ultimo contato", type: "date" },
      // StarChef Desktop: regras da loja aplicadas no caixa, versões e o motivo de algum bloqueio.
      { key: "rules_status", label: "Regras", type: "status", map: TERMINAL_RULES_LABELS },
      { key: "rules_message", label: "Motivo" },
      { key: "app_version", label: "Versao do PDV" },
      { key: "communicator_version", label: "Comunicador" },
      { key: "reported_at", label: "Ultimo relatorio", type: "date" },
      { key: "is_active", label: "Ativo", type: "boolean" },
    ],
    formFields: [
      { name: "name", label: "Nome do terminal", type: "text", maxlength: 120, required: true, placeholder: "Balcao 01", full: true, hint: "É este nome que aparece em \"o caixa já está aberto por João no terminal ...\"." },
      { name: "device_type", label: "Tipo", type: "dropdown", options: TERMINAL_TYPE_OPTIONS },
      { name: "role", label: "Papel na rede local", type: "dropdown", options: TERMINAL_ROLE_OPTIONS },
      { name: "restaurant", label: "Restaurante", type: "remote-dropdown", endpoint: "/restaurants/", optionLabel: "trade_name", optionValue: "id", placeholder: "Todos os restaurantes", globalScope: true },
      { name: "is_active", label: "Ativo", type: "boolean", default: true, hint: "Desative para impedir que esta instalação volte a abrir caixa." },
      { name: "revoked_reason", label: "Motivo da revogacao", type: "textarea", full: true, section: "Revogacao" },
    ],
  },
  {
    name: "usuarios",
    title: "Usuários",
    endpoint: "/users/",
    globalScope: true,
    columns: [
      { key: "username", label: "Usuário" },
      { key: "email", label: "Email" },
      { key: "first_name", label: "Nome" },
      { key: "profile.role_name", label: "Cargo" },
      { key: "is_active", label: "Ativo", type: "boolean" },
    ],
    formFields: [
      { name: "username", label: "Nome de usuario", type: "text", maxlength: 150, required: true, section: "Acesso" },
      { name: "email", label: "Email", type: "text", maxlength: 254, inputType: "email", required: true, section: "Acesso" },
      { name: "password", label: "Senha", type: "password", section: "Acesso" },
      { name: "first_name", label: "Nome", type: "text", maxlength: 150, section: "Identificação" },
      { name: "last_name", label: "Sobrenome", type: "text", maxlength: 150, section: "Identificação" },
      { name: "profile.phone", label: "Telefone", type: "text", placeholder: "(11) 90000-0000", section: "Identificação" },
      // Perfil (UserProfile) — enviado aninhado como `profile.*`.
      { name: "profile.restaurant", label: "Restaurante", type: "remote-dropdown", endpoint: "/restaurants/", optionLabel: "trade_name", optionValue: "id", placeholder: "Todos os restaurantes", globalScope: true, section: "Perfil de acesso" },
      { name: "profile.role", label: "Cargo / permissões", type: "remote-dropdown", endpoint: "/roles/", optionLabel: "name", optionValue: "id", required: true, globalScope: true, section: "Perfil de acesso" },
      { name: "is_active", label: "Ativo", type: "boolean", default: true, section: "Perfil de acesso" },
    ],
  },
  {
    // Perfis fixos (Garçom, Caixa, Gerente, Administrador) — ver backend
    // apps/accounts/role_catalog.py. Sem `formFields`: tela somente-leitura,
    // não há mais opção de criar/editar/apagar perfil (API também bloqueia).
    name: "perfis",
    title: "Perfis de Acesso",
    endpoint: "/roles/",
    globalScope: true,
    columns: [
      { key: "name", label: "Perfil" },
      { key: "code", label: "Código" },
      { key: "is_account_admin", label: "Admin da conta", type: "boolean" },
      { key: "max_discount_percent", label: "Desconto max. (%)" },
      { key: "created_at", label: "Criado em", type: "date" },
    ],
  },
  {
    name: "inbound-nfe",
    title: "Notas Fiscais de Entrada",
    endpoint: "/inbound-nfe/",
    globalScope: true,
    module: "logistica",
    pro: {
      pageSize: 20,
      dateField: { param: "issue_date", label: "Emissão" },
      description: "O StarChef conecta-se aos webservices oficiais da SEFAZ (NFeDistribuicaoDFe) utilizando o Certificado Digital A1. As notas destinadas ao seu CNPJ são obtidas sequencialmente por NSU. Para proteger seu CNPJ contra bloqueios por Consumo Indevido (Rejeição 656), as consultas respeitam uma janela de segurança mínima entre requisições. A rotina automática roda a cada 5 horas em segundo plano.",
      headerActions: [
        { key: "upload-xml", label: "Importar XMLs", icon: "pi pi-upload", type: "upload-xml" },
        { key: "sync", label: "Sincronizar SEFAZ", icon: "pi pi-sync", type: "sync-sefaz" },
      ],
    },
    columns: [
      { key: "nsu", label: "NSU", align: "center" },
      { key: "number", label: "Número" },
      { key: "supplier_name", label: "Fornecedor" },
      { key: "issue_date", label: "Emissão", type: "date" },
      { key: "total_invoice", label: "Valor", type: "money", align: "right" },
      { key: "status", label: "Status", type: "status", map: INBOUND_NFE_STATUS_LABELS }
    ],
    formFields: [
      { name: "supplier_name", label: "Fornecedor", type: "text" },
      { name: "supplier_cnpj", label: "CNPJ do Fornecedor", type: "text" },
      { name: "number", label: "Número da NF", type: "text" },
      { name: "series", label: "Série", type: "text" },
      { name: "access_key", label: "Chave de Acesso", type: "text" },
      { name: "nsu", label: "NSU", type: "text" },
    ],
  },
  {
    name: "patrimonio",
    title: "Patrimônio e Equipamentos",
    endpoint: "/assets/",
    module: "logistica",
    pro: {
      pageSize: 15,
      description: "Controle patrimonial de equipamentos e maquinários com número de série, localização física atual, QR code e histórico de manutenções e garantias.",
      bulkActions: [
        { key: "bulk-status", label: "Alterar Status", icon: "pi pi-tag", type: "asset-bulk-status" },
        { key: "bulk-location", label: "Mover Local de Estoque", icon: "pi pi-map-marker", type: "asset-bulk-location" },
      ],
    },
    columns: [
      { key: "asset_code", label: "Código", align: "center" },
      { key: "name", label: "Equipamento / Ativo", value: (row) => row.name || row.product_name || (row.product && row.product.name) || "-" },
      { key: "location_name", label: "Localização Atual" },
      { key: "serial_number", label: "Nº de Série" },
      { key: "purchase_price", label: "Valor de Compra", type: "money", align: "right" },
      { key: "warranty_end_date", label: "Garantia até", type: "date" },
      { key: "status", label: "Status", type: "status", map: ASSET_STATUS_LABELS },
    ],
    formFields: [
      { name: "name", label: "Nome do equipamento", type: "text", required: true, full: true, section: "Identificação" },
      { name: "product", label: "Produto / Modelo mestre", type: "remote-dropdown", endpoint: "/menu/products/", optionLabel: "name", optionValue: "id", section: "Identificação" },
      { name: "location", label: "Local de alocação", type: "remote-dropdown", endpoint: "/stock/locations/", optionLabel: "name", optionValue: "id", required: true, section: "Identificação" },
      { name: "serial_number", label: "Número de série", type: "text", section: "Identificação" },
      { name: "patrimony_tag", label: "Plaqueta física", type: "text", section: "Identificação" },
      { name: "purchase_price", label: "Preço de aquisição (R$)", type: "decimal", section: "Aquisição e Garantia" },
      { name: "purchase_date", label: "Data de compra", type: "text", placeholder: "AAAA-MM-DD", section: "Aquisição e Garantia" },
      { name: "warranty_end_date", label: "Término da garantia", type: "text", placeholder: "AAAA-MM-DD", section: "Aquisição e Garantia" },
      { name: "status", label: "Status operacional", type: "dropdown", options: ASSET_STATUS_OPTIONS, default: "IN_USE", section: "Status" },
    ],
  },
  {
    name: "reutilizaveis",
    title: "Vasilhames & Reutilizáveis",
    endpoint: "/assets/reusables/",
    module: "logistica",
    pro: {
      pageSize: 20,
      description: "Controle agrupado de vasilhames retornáveis, engradados, garrafas KS, copos, canecas e louças com controle de saldo acumulado (entradas menos perdas/quebras) e alertas de estoque mínimo.",
    },
    columns: [
      { key: "internal_code", label: "Código", align: "center" },
      { key: "name", label: "Material / Vasilhame" },
      { key: "current_stock_display", label: "Saldo Atual", align: "right" },
      { key: "minimum_stock", label: "Estoque Mín.", align: "right" },
      { key: "stock_status", label: "Alerta Mínimo", align: "center" },
      { key: "total_entries", label: "Entradas (+)", align: "right" },
      { key: "total_losses", label: "Quebras (-)", align: "right" },
      { key: "location_name", label: "Local Atual" },
    ],
    formFields: [
      { name: "name", label: "Descrição do vasilhame / material", type: "text", required: true, full: true, section: "Identificação" },
      { name: "internal_code", label: "Código interno", type: "text", section: "Identificação" },
      { name: "brand", label: "Marca / Fabricante", type: "text", section: "Identificação" },
      { name: "model", label: "Modelo / Especificação", type: "text", section: "Identificação" },
      { name: "stock_unit", label: "Unidade de estoque", type: "text", default: "UN", section: "Identificação" },
      { name: "minimum_stock", label: "Estoque mínimo de alerta", type: "decimal", section: "Estoque e Alertas", hint: "Quantidade mínima desejada em circulação. Emite alerta se o saldo for menor." },
      { name: "estimated_cost", label: "Custo unitário de reposição (R$)", type: "decimal", section: "Valores" },
    ],
  },
  {
    name: "lotes-estoque",
    title: "Lotes e Validades (FEFO)",
    endpoint: "/stock/inventory-lots/",
    module: "logistica",
    pro: {
      pageSize: 15,
      description: "Rastreabilidade de insumos perecíveis por lote e data de validade com consumo automático prioritário pelo método FEFO (First Expired, First Out).",
    },
    columns: [
      { key: "product_name", label: "Produto / Insumo" },
      { key: "lot_number", label: "Nº do Lote" },
      { key: "location_name", label: "Local" },
      { key: "available_quantity", label: "Qtd. Disponível", align: "right" },
      { key: "unit_cost", label: "Custo Unit.", type: "money", align: "right" },
      { key: "expiration_date", label: "Validade", type: "date" },
      { key: "status", label: "Status", type: "status", map: INVENTORY_LOT_STATUS_LABELS },
    ],
  },
  {
    name: "recebimentos",
    title: "Conferências de Recebimento",
    endpoint: "/stock/receipts/",
    module: "logistica",
    pro: {
      pageSize: 15,
      description: "Histórico de recebimento físico e conferência de notas fiscais com registro de divergências de quantidade e itens rejeitados.",
    },
    columns: [
      { key: "receipt_number", label: "Conferência", align: "center" },
      { key: "invoice_number", label: "NF-e" },
      { key: "supplier_name", label: "Fornecedor" },
      { key: "location_name", label: "Local de Entrada" },
      { key: "received_at", label: "Data de Recebimento", type: "date" },
      { key: "status", label: "Status", type: "status", map: GOODS_RECEIPT_STATUS_LABELS },
    ],
  },
  posControleIntegracao,
  posControleVendas,
  smartTefCards,
];
