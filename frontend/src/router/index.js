import { createRouter, createWebHistory } from "vue-router";

import { resources } from "../config/resources";
import { useAuthStore } from "../stores/auth";

const AppLayout = () => import("../layout/AppLayout.vue");
const PdvLayout = () => import("../layout/PdvLayout.vue");
const DashboardView = () => import("../views/DashboardView.vue");
const HomeView = () => import("../views/HomeView.vue");
const KdsView = () => import("../views/KdsView.vue");
const HelpCenterView = () => import("../views/HelpCenterView.vue");
const LoginScreen = () => import("../views/LoginScreen.vue");
const PasswordRecoveryView = () => import("../views/PasswordRecoveryView.vue");
const PdvView = () => import("../views/PdvView.vue");
const PdvCommandsView = () => import("../views/PdvCommandsView.vue");
const PdvVendaView = () => import("../views/PdvVendaView.vue");
const OrderEditView = () => import("../views/OrderEditView.vue");
const CashRegisterView = () => import("../views/CashRegisterView.vue");
const CashSessionDetailView = () => import("../views/CashSessionDetailView.vue");
const CashDiscrepancyReportView = () => import("../views/CashDiscrepancyReportView.vue");
const CommandHistoryView = () => import("../views/CommandHistoryView.vue");
const ReportsView = () => import("../views/ReportsView.vue");
const ProductSalesDetailView = () => import("../views/ProductSalesDetailView.vue");
const KdsStationsView = () => import("../views/KdsStationsView.vue");
const CosmosConfigView = () => import("../views/CosmosConfigView.vue");
const FocusNfeConfigView = () => import("../views/FocusNfeConfigView.vue");
const RestaurantFiscalConfigView = () => import("../views/RestaurantFiscalConfigView.vue");
const InvoiceXmlExportView = () => import("../views/InvoiceXmlExportView.vue");
const ConsumptionMenuView = () => import("../views/ConsumptionMenuView.vue");
const ResourceFormView = () => import("../views/ResourceFormView.vue");
const ResourceListViewPro = () => import("../views/ResourceListViewPro.vue");
const StockEntryFormView = () => import("../views/StockEntryFormView.vue");
const StockExitFormView = () => import("../views/StockExitFormView.vue");
const StockPositionView = () => import("../views/StockPositionView.vue");
const StockBulkAdjustView = () => import("../views/StockBulkAdjustView.vue");
const StockExitPickingView = () => import("../views/StockExitPickingView.vue");
const StockSettingsView = () => import("../views/StockSettingsView.vue");
const IngredientBulkFormView = () => import("../views/IngredientBulkFormView.vue");

/**
 * Gera as rotas de um recurso a partir do seu schema (config/resources.js):
 *   - lista    /<name>
 *   - criar    /<name>/create          (apenas se houver formFields)
 *   - ver      /<name>/:id              (substitui o antigo drawer de detalhe)
 *   - editar   /<name>/:id/edit         (apenas se houver formFields)
 * A pagina de recurso (ResourceFormView) recebe `mode` para saber o que renderizar.
 */
function buildResourceRoutes(resource) {
  const pageProps = {
    endpoint: resource.endpoint,
    title: resource.title,
    columns: resource.columns,
    formFields: resource.formFields || null,
    globalScope: !!resource.globalScope,
    // Recursos compartilhados entre restaurantes (ex.: categorias, adicionais)
    // não exibem o seletor de restaurante nem herdam um automaticamente.
    sharedAcrossRestaurants: !!resource.sharedAcrossRestaurants,
    ajuda: resource.pro?.ajuda || null,
  };
  const module = resource.module || "base";
  // Codigo de permissao (opcional) que a API tambem exige nesse recurso — ex.:
  // "storefront.edit". Sem isso, um usuario sem o codigo so descobriria pelo
  // 403 da API depois de já ter navegado ate a tela.
  const permission = resource.permission || "";
  const meta = (title) => ({ requiresAuth: true, title, nav: resource.name, module, permission });

  const routes = [
    {
      path: resource.name,
      name: resource.name,
      // Todas as listagens usam o novo padrão de tabela (Pro).
      component: ResourceListViewPro,
      props: { ...resource, subtitle: "API REST", formEnabled: !!resource.formFields },
      meta: { ...meta(resource.title), estadoNaUrl: true }, // filtros na URL: ver layout/chaveDaTela.js
    },
  ];

  if (resource.formFields) {
    routes.push({
      path: `${resource.name}/create`,
      name: `${resource.name}--create`,
      component: ResourceFormView,
      props: { ...pageProps, mode: "create" },
      meta: meta(`Novo — ${resource.title}`),
    });
  }

  if (resource.documentView) return routes;

  routes.push(
    {
      path: `${resource.name}/:id`,
      name: `${resource.name}--view`,
      component: ResourceFormView,
      props: (route) => ({ ...pageProps, id: route.params.id, mode: "view" }),
      meta: meta(`Detalhe — ${resource.title}`),
    },
    {
      path: `${resource.name}/:id/edit`,
      name: `${resource.name}--edit`,
      component: ResourceFormView,
      props: (route) => ({ ...pageProps, id: route.params.id, mode: "edit" }),
      meta: meta(`Editar — ${resource.title}`),
    },
  );

  return routes;
}

// "caixa" e "kds-estacoes" têm telas próprias (não usam o CRUD genérico).
const CUSTOM_RESOURCES = new Set(["caixa", "kds-estacoes"]);
const resourceRoutes = resources.filter((resource) => !CUSTOM_RESOURCES.has(resource.name)).flatMap(buildResourceRoutes);

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: "/docs",
      name: "docs",
      component: HelpCenterView,
      meta: { public: true, allowAuthenticated: true, title: "Central de ajuda" },
    },
    { path: "/login", name: "login", component: LoginScreen, meta: { public: true, title: "Login" } },
    { path: "/esqueci-senha", name: "forgot-password", component: PasswordRecoveryView, meta: { public: true, title: "Esqueci minha senha" } },
    { path: "/redefinir-senha", name: "reset-password", component: PasswordRecoveryView, meta: { public: true, title: "Redefinir senha" } },
    // O PDV fica FORA do AppLayout de propósito: nada de barra lateral nem
    // cabeçalho de retaguarda. É tela de operação, no mesmo desenho do
    // aplicativo desktop, e quem alterna entre os dois durante o turno não
    // deve ter de reaprender onde as coisas estão.
    //
    // Declarada ANTES da raiz porque `path: "/"` com filhos casa tudo o que
    // vier depois; invertido, o PDV voltaria a ser renderizado dentro do
    // painel sem ninguém notar.
    //
    // O acesso é por CÓDIGO DE PERMISSÃO (`pdv.operate`), não por lista de
    // perfis: é o mecanismo que o roteador já usa e o único lugar onde o
    // projeto declara acesso. Uma lista de perfis aqui seria a primeira coisa
    // a envelhecer quando alguém criar um perfil novo.
    {
      path: "/pdv",
      component: PdvLayout,
      meta: { requiresAuth: true, permission: "pdv.operate" },
      children: [
        // A ENTRADA do posto é o cardápio, como num PDV de mercado: produtos à
        // esquerda, carrinho à direita, e nenhum pedido aberto até alguém
        // precisar dele. `/pdv` continua existindo como a tela do pedido JÁ
        // aberto — é ela que recebe, emite e imprime.
        {
          path: "",
          name: "pdv-venda",
          component: PdvVendaView,
          meta: { requiresAuth: true, title: "PDV — Venda", nav: "pdv", pdvNav: "venda" },
        },
        {
          path: "pedido",
          name: "pdv",
          component: PdvView,
          meta: { requiresAuth: true, title: "PDV — Pedido", nav: "pdv", pdvNav: "venda" },
        },
        // Página das comandas: o que cada cartão tem, o histórico dele e a
        // conferência em papel. Mesma casca da venda e da conta agrupada —
        // quem alterna entre as três no turno não deve sentir a troca.
        {
          path: "comandas",
          name: "pdv-comandas",
          component: PdvCommandsView,
          meta: {
            requiresAuth: true,
            permission: "tables.view",
            title: "Comandas",
            nav: "pdv",
            pdvNav: "comandas",
          },
        },
      ],
    },
    {
      path: "/",
      component: AppLayout,
      meta: { requiresAuth: true },
      children: [
        { path: "", redirect: { name: "painel" } },
        { path: "home", name: "painel", component: HomeView, meta: { requiresAuth: true, title: "Home", nav: "painel" } },
        { path: "relatorio-geral", name: "relatorio-geral", component: DashboardView, meta: { requiresAuth: true, title: "Relatório geral", nav: "relatorio-geral" } },
        { path: "caixa", name: "caixa", component: CashRegisterView, meta: { requiresAuth: true, title: "Controle de caixa", nav: "caixa" } },
        { path: "comandas/:id/historico", name: "comanda-historico", component: CommandHistoryView, props: true, meta: { requiresAuth: true, permission: "tables.view", title: "Histórico da comanda", nav: "comandas" } },
        { path: "caixa/divergencias", name: "caixa-divergencias", component: CashDiscrepancyReportView, meta: { requiresAuth: true, title: "Divergências de vendas", nav: "caixa" } },
        { path: "caixa/sessoes/:id", name: "caixa-sessao-detalhe", component: CashSessionDetailView, meta: { requiresAuth: true, title: "Detalhamento da sessão de caixa", nav: "caixa" } },
        { path: "pedidos/:id/editar-itens", name: "pedido-editar-itens", component: OrderEditView, props: true, meta: { requiresAuth: true, title: "Editar pedido", nav: "pedidos" } },
        { path: "kds", name: "kds", component: KdsView, meta: { requiresAuth: true, title: "KDS Cozinha", nav: "kds", fullWidth: true } },
        { path: "kds-estacoes", name: "kds-estacoes", component: KdsStationsView, meta: { requiresAuth: true, title: "Estações KDS", nav: "kds-estacoes" } },
        { path: "configuracao-cosmos", name: "configuracao-cosmos", component: CosmosConfigView, meta: { requiresAuth: true, title: "Configuração Cosmos", nav: "configuracao-cosmos", module: "financeiro" } },
        { path: "configuracao-focus", name: "configuracao-focus", component: FocusNfeConfigView, meta: { requiresAuth: true, title: "Configuração Focus NFe", nav: "configuracao-focus", module: "financeiro" } },
        // Configuração fiscal de UM restaurante (emitente, CSC, certificado,
        // empresa na Focus). Fica fora de `buildResourceRoutes` porque não é
        // uma das telas do CRUD genérico — chega pelo menu de ações da lista.
        { path: "restaurantes/:id/fiscal", name: "restaurante-fiscal", component: RestaurantFiscalConfigView, props: true, meta: { requiresAuth: true, title: "Configuração fiscal do restaurante", nav: "restaurantes", module: "financeiro" } },
        { path: "notas-fiscais/exportar-xml/:id?", name: "notas-fiscais-exportar-xml", component: InvoiceXmlExportView, props: true, meta: { requiresAuth: true, title: "Exportar XML das notas", nav: "notas-fiscais", module: "financeiro" } },
        { path: "ingredientes/lote", name: "ingredientes-lote", component: IngredientBulkFormView, meta: { requiresAuth: true, title: "Cadastro de insumos em lote", nav: "ingredientes" } },
        { path: "estoque-posicao", name: "estoque-posicao", component: StockPositionView, meta: { requiresAuth: true, title: "Posição de estoque", nav: "estoque-posicao", module: "logistica" } },
        { path: "estoque-ajuste", name: "estoque-ajuste", component: StockBulkAdjustView, meta: { requiresAuth: true, title: "Ajuste de estoque", nav: "estoque-ajuste", module: "logistica" } },
        { path: "estoque-entradas/nova", name: "estoque-entrada-nova", component: StockEntryFormView, meta: { requiresAuth: true, title: "Nova entrada de estoque", nav: "estoque-entradas", module: "logistica" } },
        { path: "estoque-entradas/:id", name: "estoque-entrada-documento", component: StockEntryFormView, props: true, meta: { requiresAuth: true, title: "Entrada de estoque", nav: "estoque-entradas", module: "logistica" } },
        { path: "cardapios-consumo/novo", name: "cardapio-consumo-novo", component: ConsumptionMenuView, meta: { requiresAuth: true, title: "Novo cardápio de consumo", nav: "cardapios-consumo", module: "logistica" } },
        { path: "cardapios-consumo/:id", name: "cardapio-consumo-documento", component: ConsumptionMenuView, props: true, meta: { requiresAuth: true, title: "Cardápio de consumo", nav: "cardapios-consumo", module: "logistica" } },
        { path: "estoque-saidas/nova", name: "estoque-saida-nova", component: StockExitFormView, meta: { requiresAuth: true, title: "Nova saída de estoque", nav: "estoque-saidas", module: "logistica" } },
        { path: "estoque-saidas/:id/conferencia", name: "estoque-saida-conferencia", component: StockExitPickingView, props: true, meta: { requiresAuth: true, title: "Conferência de saída", nav: "estoque-saidas", module: "logistica" } },
        { path: "estoque-saidas/:id", name: "estoque-saida-documento", component: StockExitFormView, props: true, meta: { requiresAuth: true, title: "Saída de estoque", nav: "estoque-saidas", module: "logistica" } },
        { path: "configuracao-estoque", name: "configuracao-estoque", component: StockSettingsView, meta: { requiresAuth: true, title: "Configuração do estoque", nav: "configuracao-estoque", module: "logistica" } },
        { path: "relatorios", name: "relatorios", redirect: { name: "relatorio-vendas" } },
        { path: "relatorios/vendas", name: "relatorio-vendas", component: ReportsView, props: { section: "sales" }, meta: { requiresAuth: true, title: "Relatório de vendas", nav: "relatorio-vendas" } },
        { path: "relatorios/pedidos", name: "relatorio-pedidos", component: ReportsView, props: { section: "orders" }, meta: { requiresAuth: true, title: "Relatório de pedidos", nav: "relatorio-pedidos" } },
        { path: "relatorios/produtos", name: "relatorio-produtos", component: ReportsView, props: { section: "product" }, meta: { requiresAuth: true, title: "Relatório de produtos", nav: "relatorio-produtos" } },
        { path: "relatorios/produtos/:productId/vendas", name: "relatorio-produto-detalhe", component: ProductSalesDetailView, props: true, meta: { requiresAuth: true, title: "Vendas do produto", nav: "relatorio-produtos" } },
        { path: "relatorios/pagamentos", name: "relatorio-pagamentos", component: ReportsView, props: { section: "payment" }, meta: { requiresAuth: true, title: "Relatório de pagamentos", nav: "relatorio-pagamentos" } },
        { path: "relatorios/garcons", name: "relatorio-garcons", component: ReportsView, props: { section: "waiter" }, meta: { requiresAuth: true, title: "Relatório de garçons", nav: "relatorio-garcons" } },
        { path: "relatorios/restaurantes", name: "relatorio-restaurantes", component: ReportsView, props: { section: "restaurant" }, meta: { requiresAuth: true, title: "Relatório por restaurante", nav: "relatorio-restaurantes" } },
        // Atalho em Relatórios para a mesma tela de Estoque › Posição: quem
        // procura relatório não olha no menu de estoque.
        { path: "relatorios/estoque", name: "relatorio-estoque", component: StockPositionView, meta: { requiresAuth: true, title: "Relatório de estoque", nav: "relatorio-estoque", module: "logistica" } },
        { path: "relatorios/custos", name: "relatorio-custos", component: ReportsView, props: { section: "cost" }, meta: { requiresAuth: true, title: "Custo × venda por produto", nav: "relatorio-custos" } },
        { path: "relatorios/cupons", name: "relatorio-cupons", component: ReportsView, props: { section: "coupon" }, meta: { requiresAuth: true, title: "Relatório de cupons", nav: "relatorio-cupons" } },
        { path: "relatorios/comandas", name: "relatorio-comandas", component: ReportsView, props: { section: "command" }, meta: { requiresAuth: true, title: "Relatório de comandas", nav: "relatorio-comandas" } },
        { path: "relatorios/caixa", name: "relatorio-caixa", component: ReportsView, props: { section: "cash" }, meta: { requiresAuth: true, title: "Relatório de caixa", nav: "relatorio-caixa" } },
        { path: "relatorios/filiais", redirect: { name: "relatorio-restaurantes" } },
        ...resourceRoutes,
      ],
    },
    { path: "/:pathMatch(.*)*", redirect: { name: "painel" } },
  ],
});

/** Guarda de rota: valida a sessao e redireciona conforme autenticacao. */
router.beforeEach(async (to) => {
  const auth = useAuthStore();

  if (to.meta.public) {
    // A central de ajuda e publica para visitantes e tambem deve continuar
    // acessivel pelo menu de perfil de quem ja esta autenticado.
    if (!to.meta.allowAuthenticated && auth.isAuthenticated && (await auth.validateSession())) {
      return { name: "painel" };
    }
    return true;
  }

  if (to.matched.some((record) => record.meta.requiresAuth)) {
    // Depois da validação inicial, a troca entre páginas é local e imediata.
    // As chamadas da própria tela continuam validando o cookie e o interceptor
    // encerra a sessão caso o servidor responda 401.
    const valid =
      auth.initialized && auth.isAuthenticated && auth.user
        ? true
        : await auth.validateSession();
    if (!valid) {
      return { name: "login", query: { next: to.fullPath } };
    }

    // Bloqueia acesso forcado via URL a rotas de modulos desabilitados.
    const routeModule = to.matched.map((record) => record.meta.module).filter(Boolean).pop();
    if (routeModule && !auth.hasModule(routeModule)) {
      return { name: "painel" };
    }

    // Idem para rotas que exigem um codigo de permissao especifico (ex.:
    // paginas do storefront exigem "storefront.edit" — nem todo mundo com o
    // modulo E-commerce habilitado pode editar o site).
    const routePermission = to.matched.map((record) => record.meta.permission).filter(Boolean).pop();
    if (routePermission && !auth.hasPermission(routePermission)) {
      return { name: "painel" };
    }
  }

  return true;
});

// Logout global disparado pelo interceptor do axios quando a sessao expira.
window.addEventListener("auth:unauthorized", () => {
  const auth = useAuthStore();
  auth.clearSession();
  if (router.currentRoute.value.name !== "login") {
    window.location.href = "/login?next=" + encodeURIComponent(router.currentRoute.value.fullPath);
  }
});
