# StarChef Frontend — Guia Completo

> SPA Vue 3 que consome a API do backend Django ([`BACKEND.md`](BACKEND.md)): PDV, KDS, cardápio, caixa, relatórios e cadastros. Este documento cobre visão geral, arquitetura, como rodar em desenvolvimento e como funciona em produção.

## 1. Stack tecnológica

| Camada | Tecnologia |
|---|---|
| Framework | Vue 3 (Composition API, `<script setup>`) |
| UI kit | PrimeVue 3.53 (tema `aura-light-teal`) + PrimeIcons |
| Estado global | Pinia |
| Roteamento | Vue Router 4 |
| Build | Vite 5, `vite-plugin-compression` (gzip + brotli) |
| HTTP | Axios, com interceptor de refresh de token |
| Testes | Vitest (jsdom) + `@vue/test-utils` |
| Lint | ESLint (`eslint-plugin-vue`) |
| Observabilidade | Sentry (`@sentry/vue`, opcional via `VITE_SENTRY_DSN`) |
| Servidor de produção | `serve` (Node) — só estáticos; TLS e proxy reverso ficam fora do compose |

Não há framework de estrutura por "features" — tudo vive em `src/views` (telas) e `src/components` (blocos reutilizáveis), sem uma pasta `src/features`.

## 2. Estrutura de pastas

```
frontend/
  src/
    assets/               imagens/ícones estáticos
    components/
      auth/                 componentes da tela de login
      data/                 StatCard, ReportDataTable
      display/               Card e afins
      form/                  AppFormField, AppFormSection, AppFormGrid, AppErrorSummary,
                              AppEntityDialog, AppAddressForm, AppDateRange, PermissionAccordion
      layout/                AppPageHeader e afins
      product/               ProductAddonsEditor, ProductVariationsEditor, RecipeItemsEditor
      AppIcon.vue            abstração de ícone (testado)
      NotificationBell.vue, GlobalSearch.vue, MobileBottomNav.vue
    composables/            useResourceList, useResourceForm, useRealtimeResource, useGlobalErrorHandler
    config/
      resources.js          schema declarativo do CRUD genérico (ver §5)
    layout/                 AppLayout.vue, Topbar.vue, Sidebar.vue, AuthLayout.vue
    router/                 index.js — rotas manuais + rotas geradas de resources.js
    services/               api.js (axios), realtimeService.js, dataExchangeService.js, reportService.js
    stores/                 auth.js, notifications.js  (só duas — Pinia)
    styles/
      tokens/                 colors.css, base.css, spacing.css, typography.css, fonts.css, density.css
      compact.css, motion.css, primevue-tokens.css
    utils/                  apiError.js, dateRange.js
    views/                  todas as telas (ver §3)
    sentry.js               init condicional do Sentry
    main.js                 bootstrap da app
    App.vue                 shell raiz (Toast/ConfirmDialog globais, error handler)
  public/                  runtime-config.js (default de dev), favicon etc.
  runtime-config.js.template  template usado no build de produção (ver §12)
  Dockerfile               build de produção (multi-stage → `serve`, sem nginx)
```

## 3. Rotas (`src/router/index.js`)

**Públicas**: `/login`, `/esqueci-senha`, `/redefinir-senha`.

**Autenticadas** (sob `AppLayout`):

| Rota | View | O que é |
|---|---|---|
| `/home` | `HomeView` | Home mobile-first: atalhos e navegação agrupada por módulo |
| `/relatorio-geral` | `DashboardView` | KPIs gerais |
| `/pdv` | `PdvView` | Tela de venda (PDV) |
| `/caixa` | `CashRegisterView` | Abertura/fechamento de caixa, sangria/suprimento — tela própria, fora do CRUD genérico |
| `/caixa/divergencias?sessoes=a,b` | `CashDiscrepancyReportView` | Relatório de divergências de vendas das sessões marcadas no histórico do caixa |
| `/pedidos/:id/editar-itens` | `OrderEditView` | Wrapper fino sobre `PdvView` em modo edição |
| `/kds` | `KdsView` | Painel de cozinha ao vivo |
| `/kds-estacoes` | `KdsStationsView` | Cadastro de estações/colunas do KDS — tela própria |
| `/configuracao-focus` | `FocusNfeConfigView` | Credenciais, endpoints e webhook Focus isolados por conta |
| `/configuracao-cosmos` | `CosmosConfigView` | Token, User-Agent e ativação da busca fiscal Cosmos por conta |
| `/relatorios/{vendas,pedidos,produtos,pagamentos,garcons,restaurantes}` | `ReportsView` | Uma view compartilhada, `section` muda o conteúdo |
| `/<resource>`, `/<resource>/create`, `/<resource>/:id`, `/<resource>/:id/edit` | `ResourceListViewPro` / `ResourceFormView` | Geradas automaticamente a partir de `config/resources.js` |

O guard global (`router.beforeEach`) valida sessão via `authStore.validateSession()`, bloqueia rotas de módulo não contratado (`meta.module` vs `auth.hasModule`), e um listener de `auth:unauthorized` (disparado pelo interceptor do axios) força logout e redireciona ao login.

## 4. Telas principais

- **`PdvView.vue`** — o coração do sistema. Fluxo em passos (`restaurant → type → context → order`), com um gate de caixa aberto (`pdvGateLoading`/`pdvBlocked`) antes de liberar a venda. Painel de catálogo de produtos à esquerda, carrinho à direita (itens já enviados vs. pendentes, totais, ações de enviar/pagar). Junto da taxa de serviço, o operador pode marcar **Incluir CPF na NFC-e**; o campo aplica máscara, valida os dígitos e grava `fiscal_customer_cpf` ao fechar o pedido. Aceita `editMode`/`orderId` para ser reaproveitada por `OrderEditView`.
- **Notas Fiscais** — a listagem abre da nota mais recente para a mais antiga; os selects de status e tipo de emissão ficam alinhados à busca e permitem reenviar em massa as selecionadas, ignorando documentos já emitidos. O detalhe mostra o número do pedido como link para a tela do próprio pedido.
- **`KdsView.vue`** — painel de cozinha: troca de estação, filtro por período, indicador "Ao vivo" com refresh manual (reforçado pelo WebSocket genérico, ver §6).
- **`KdsStationsView.vue`** — cadastro de estações/colunas do KDS, master-detail, mão feita (não usa o CRUD genérico).
- **`ReportsView.vue`** — componente único para todos os relatórios (`section: sales|orders|product|payment|waiter|restaurant`), com filtros de filial/categoria/setor, seletor de período, exportação CSV e StatCards de KPI. Cada endpoint devolve também `options`, com as opções necessárias aos filtros da própria seção; abrir a tela não dispara chamadas extras aos cadastros.
- **`DashboardView.vue` / Visão Geral** — separa o placar em **Hoje/Nesta semana/Neste mês** e **Comandas**. Faturamento, pedidos, pedidos pagos, ticket, comandas em uso agora, comandas pagas, comandas usadas e ticket por comanda permanecem visíveis mesmo zerados; cancelamentos, descontos e perdas aparecem quando existem. Abaixo ficam gráfico de vendas, formas de pagamento, caixas abertos e saídas de estoque.
- **`HomeView.vue`** — home mobile-first, atalhos e navegação condicionados a papel do usuário e módulos habilitados na conta.
- **`CashRegisterView.vue`** — gestão de caixa (estações, abrir/fechar sessão, sangria/suprimento e aprovação gerencial). Para uma sessão presa a uma máquina indisponível, mostra somente ao administrador a ação **Forçar liberação**, que exige justificativa, cancela a sessão sem simular conferência da gaveta e libera o caixa para outro terminal. Mão feita, fora do CRUD genérico.
- **Divergência de vendas** — dinheiro que entrou sem venda no PDV. No histórico de sessões de `CashRegisterView.vue` as sessões têm caixa de seleção (marcar não abre o extrato) e o botão **Relatório de divergências** leva a `CashDiscrepancyReportView.vue`: vendas no PDV × divergência × recebido, por sessão e por forma de pagamento, com impressão. O extrato da sessão (`CashSessionDetailView.vue`) lista as divergências e tem **Registrar divergência** (`components/cash/SalesDiscrepancyDialog.vue`: valor por forma, somado em centavos, e motivo). `SalesDiscrepancyList.vue` analisa, regulariza (com a descrição do desfecho fiscal) e cancela; o 409 de outro gerente que decidiu antes recarrega a lista. Nada disso cria pedido ou NFC-e (ver `docs/BACKEND.md`).

### Comandas e checkout do PDV web

- **Zerar comandas**: ação em lote `command-bulk-reset` na lista `comandas`
  (`components/data/CommandBulkResetDialog.vue`) e botão "Zerar comanda" no
  painel do PDV (`components/pdv/CommandItemsPanel.vue`). Motivo obrigatório,
  senha de operação opcional. A tela manda todos os IDs em uma requisição,
  avisa para aguardar e libera o operador; o worker processa em segundo plano
  e o resultado final, incluindo o primeiro motivo de recusa, chega pelo sino.
  Cancelar/excluir pedidos e reenviar NFC-e em massa seguem o mesmo contrato.
  A conciliação SEFAZ e a importação de XML/ZIP de notas de entrada também
  ficam em segundo plano. O sino leva de volta à lista quando terminarem.
- **Venda inteira**: ao transformar o rascunho em pedido, a retaguarda envia
  pedido, todos os itens e comandas uma única vez para `/orders/submit/`. Por
  exemplo, uma venda com 20 itens não faz mais 20 chamadas HTTP separadas.
- **Histórico da comanda**: `/comandas/:id/historico` (`views/CommandHistoryView.vue`,
  linhas montadas por `services/commandHistory.js`), pela ação "Histórico" da
  lista e pelo link "Histórico completo" do painel do PDV. A tela pede
  `all=1`: uma resposta traz o número da comanda e todos os eventos; a
  paginação visual fica somente a cargo da tabela.
- **Checkout**: `composables/useCheckoutChoices.js` guarda taxa, desconto e
  CPF/CNPJ no pedido pelo `/checkout/` e os restaura ao reabrir (inclusive pelo
  endereço). "Fechar conta" chama `/checkout/`, não `/close/`.
- **Excluir item da venda**: com `409 cancel_blocked` o diálogo pede a senha de
  operação ali mesmo; item que veio de comanda é cancelado na origem pelo
  servidor.

## 5. O sistema de CRUD genérico

`src/config/resources.js` declara ~24 recursos (produtos, categorias, clientes, insumos, fichas técnicas, mesas, comandas, papéis, permissões, SLA etc.) como schema:

```js
{
  name: "produtos",
  title: "Produtos",
  endpoint: "/menu/products/",
  module: "logistica",        // opcional — gating por módulo
  columns: [{ key: "name", label: "Nome" }, { key: "sale_price", label: "Preço", type: "money" }],
  formFields: [{ name: "name", label: "Nome", type: "text", required: true, section: "Geral" }],
  pro: { primaryAction: {...}, quickFilters: [...], rowActions: [...] }  // recursos avançados da tabela Pro
}
```

`router/index.js` gera as 4 rotas (list/create/view/edit) para **todo** recurso, exceto os que têm tela própria (`CUSTOM_RESOURCES = ["caixa", "kds-estacoes"]`). A migração para a tabela "Pro" (`ResourceListViewPro`) está **completa** — não existe mais `ResourceListView.vue` clássico no código; todo recurso, incluindo mesas e produtos, usa o padrão novo.

Dois composables sustentam isso:
- **`useResourceList.js`** — paginação/ordenação/busca server-side para `ResourceListViewPro`. A ordem é SEMPRE do servidor e vale para todos os registros: a tabela é `lazy` (não reordena a página que tem na mão), e `canSort(coluna)` só oferece ordenar o que está em `orderable` da resposta (`apps/core/ordenacao.py`). Servidor antigo, sem `orderable`, mantém todas as colunas ordenáveis.
- **`useResourceForm.js`** — carrega o registro, monta o form a partir de `formFields`, faz POST/PATCH, mapeia erros de validação do backend para os campos.
  Antes do POST/PATCH, `utils/formValidation.js` aplica no cliente as regras que
  o servidor aplicaria de qualquer jeito, com o erro no campo: `required`,
  `type: "number"` (inteiro) / `"decimal"`, piso `min` (padrão 0; `allowNegative:
  true` libera valor assinado), `maxlength`, `document: "cpf" | "cnpj"` e a regra
  cruzada `notGreaterThan: { field, message }` (ex.: `alert_minutes` ≤
  `target_minutes` no SLA). Declare a regra em `formFields` — nunca no componente.

Em **Ingredientes**, a ação “Cadastrar em lote” abre um formulário repetível e
salva todas as linhas numa única operação atômica. A Logística também oferece o
CRUD de **Fornecedores**; o fornecedor padrão fica vinculado ao insumo. Na tela
de entrada, selecionar o insumo preenche sua unidade, fornecedor e, quando
disponível, o último custo médio, mantendo os campos editáveis para a compra
atual.

Na criação de um perfil fiscal, `CosmosFiscalAssist.vue` observa o nome e,
quando a integração da conta está ativa, consulta a Cosmos depois de uma pausa
curta na digitação. NCM e CEST encontrados preenchem o formulário para revisão,
sem sobrescrever campos alterados manualmente. O mesmo componente aparece no
diálogo de criação rápida aberto pelo cadastro de produto.

No recurso **Restaurantes**, o campo “Definir senha de ações do caixa” recebe a
senha que será digitada no PDV (por exemplo, `123`). O usuário nunca copia ou
cola uma hash: a API gera PBKDF2-SHA256. Em uma edição, o campo volta vazio e
deixá-lo assim preserva a senha atual, pois o texto e a hash nunca retornam no
payload do CRUD.

Em **Configuração fiscal do restaurante**, o A1 é enviado como `.pfx`/`.p12`
junto da senha. O mesmo arquivo atende à consulta direta de NF-e recebidas e ao
cadastro/sincronização da empresa na Focus; não existe um segundo upload. A tela
mostra se o certificado está configurado, seus metadados e o último NSU
consultado.

O botão de XML da nota de entrada vem de `xmlActionOf` (`utils/inboundSituation.js`): dar ciência, confirmar, baixar ou importar, um só por vez, igual na lista, no menu e no detalhe. `InboundManifestDialog.vue` envia a manifestação e, se a SEFAZ disser que a ciência venceu, troca para a oferta de confirmar ou importar, sem enviar sozinho. `InboundFiscalPanel.vue` mostra prazos, avisos, parcelas e histórico no detalhe; `InboundSettingsButton.vue` abre as opções da unidade.

Em **Notas Fiscais de Entrada**, o seletor à esquerda de “Exportar Selecionadas”
escolhe a unidade da lista e da consulta manual à SEFAZ. Ele carrega todas as
unidades permitidas para a conta e não depende da barra lateral. A opção
“Todas as unidades” mantém apenas a visão consolidada; para sincronizar, o
usuário escolhe uma unidade específica nesse seletor. O botão “Ajuda” abre a
explicação da consulta, e o card “Buscar por NSU” abre a consulta pontual.

No cadastro de **Produtos**, a seção Produção contém somente o setor que
recebe o item (cozinha, bar ou sobremesa) e o tempo estimado em minutos. A
composição não é cadastrada no produto. **Fichas técnicas de preparo**
concentram o rendimento, o modo de preparo passo a passo, a baixa automática e
os insumos com quantidade e unidade. Para um produto vendido pronto, como uma
lata, a ficha pode ter rendimento 1 e um único insumo de 1 unidade.
O formulário mostra a quantidade atual em estoque como leitura: o saldo vem do
livro de movimentos e não pode ser sobrescrito silenciosamente pelo cadastro.
Para corrigir uma contagem, **Ajuste em lote** permite escolher no topo entre
insumos, produtos, mercadorias, materiais de consumo, reutilizáveis,
equipamentos, ativos, embalagens e outros itens; a busca respeita esse tipo.

Logos e fotos usam `ImageUploadField.vue`, um campo reutilizável baseado no
`FileUpload` do PrimeVue. Restaurante, categoria e imagem principal do produto
usam o modo avatar. A galeria aceita seleção e arrastar-e-soltar, mostra as
fotos em cartões e permite excluir itens salvos ou pendentes. O envio usa
`multipart/form-data` com boundary gerado pelo navegador. JPG, JPEG e PNG são
aceitos. No editor de
variações, a imagem principal é escolhida entre as fotos já vinculadas ao
produto.

## 6. Tempo real

Dois canais WebSocket independentes, ambos same-origin (`/ws/...`, proxiado pelo Vite em dev e pelo proxy reverso externo em produção):

- **`stores/notifications.js`** conecta em `/ws/notifications/` — sino de notificações, reconecta sozinho após 4s se cair. Mensagens: `{event:"notification", payload}` (nova notificação) e `{event:"connected", payload:{unread}}` (sync inicial do contador).
- **`services/realtimeService.js`** (singleton) conecta em `/ws/realtime/` — canal genérico de eventos de modelo do backend (`apps/realtime`, ver [`BACKEND.md`](BACKEND.md#6-websocket--tempo-real)). Reconecta com backoff exponencial, heartbeat de 25s, pub/sub por `event` com wildcard `"*"`. A URL do socket é derivada da **origem da API** (`RUNTIME_CONFIG.API_URL`), não da origem da página: com a API num subdomínio próprio (`api.dominio`), o `/ws/` só existe atrás do proxy dela. `RUNTIME_CONFIG.WS_URL` sobrescreve quando o WebSocket fica num host à parte. Consumido via `useRealtimeResource.js`, que filtra por nome de recurso e faz debounce (120ms padrão) antes de disparar um refresh de lista/board.

As **listas** (`ResourceListViewPro`) não relêem a página quando chega um evento: `useRealtimeRows.js` busca só o registro do evento (`GET /recurso/{id}/`) e mexe na linha (`utils/realtimeRows.js`). Item novo entra no topo e, com a página cheia, o último sai — a paginação continua com o mesmo tamanho; alterado troca no lugar; excluído (ou que saiu do escopo, 404, ou não bate os `defaultParams` da tela) sai. Só a "tela inicial" reage: página 1, sem filtro/busca/filtro de URL e na ordem padrão — com qualquer um deles, o evento é ignorado. Em lista ordenada por nome/número, um alterado que não está na página não sobe para o topo. Sem debounce (`debounce: 0` entrega cada evento): dois pedidos no mesmo instante entram os dois.

Numa **rajada** (mais de 20 eventos em 1,5 s — uma importação em massa) a lista para de buscar linha a linha e relê a página uma vez quando a rajada termina.

**Importação de planilha** (`enviarImportacao` em `composables/importUpsert.js`): resolve as relações no navegador e manda o lote inteiro para `POST /imports/` numa chamada; a tela mostra "enviada e está sendo processada em segundo plano" na hora e o resultado chega pelo sino.

Células de relatório (`utils/reportCell.js`): número decimal sai com no máximo 2 casas (`digits` na coluna pede mais, ex.: peso em kg); dinheiro em reais.

Os **relatórios** são soma, então relêem — mas em silêncio (sem tela de carregamento), só no período padrão (mês atual) sem filtro da seção, e o `StatCard` cujo valor mudou anima subindo (`provide("statCardLive")`; trocar filtro não anima).

### Economia de requisições GET

`services/apiGetCache.js` compartilha GETs idênticos que estejam em andamento.
Catálogos estáveis, como restaurantes, categorias, setores, formas de pagamento
e locais de estoque, ficam em cache por 60 segundos; relatórios, por 15 segundos.
Qualquer escrita e qualquer resposta 401 limpam o cache. Atualização manual e
evento em tempo real forçam uma nova leitura. A chave inclui parâmetros e o
restaurante selecionado, então dados de escopos diferentes não se misturam.

Os campos remotos do formulário genérico são agrupados por endpoint e escopo:
dois selects que usam a mesma lista fazem uma chamada, enquanto listas
diferentes carregam em paralelo.

## 7. Autenticação no frontend

- **Login**: `LoginScreen.vue` → `authStore.login()` → `services/api.js` (o backend grava os cookies httpOnly); a store então chama `fetchMe()` para popular `user`. Esse `fetchMe()` é também a prova de que o navegador guardou os cookies: se der 401 logo após o 200 do login (Domain que não cobre o host da API, Secure em HTTP), a store lança `SESSION_COOKIE_REJECTED` e a tela de login explica, em vez de entrar no painel e voltar. A store grava a flag `sc_session` no origin do frontend (`tokenStorage.markSession()`), porque com a API em outro host a flag que o backend grava fica lá e `hasSession()` nunca a veria.
- **Restauração de sessão**: o guard de rota chama `auth.validateSession()`, que confia num cache de 30s se já validado, senão bate em `/auth/me/`; em 401, tenta um `refreshAccessToken()` explícito + retry antes de desistir.
- **Logout**: `auth.logout()` chama `/auth/logout/` e limpa o estado local; também é disparado globalmente pelo evento `auth:unauthorized` (do interceptor do axios) que limpa a sessão e redireciona para `/login?next=...`.
- **Gating por módulo/papel**: `auth.hasModule(nome)` — superusuário sempre passa, os demais checam `user.enabled_modules`. Usado no guard de rota (bloqueia acesso direto a rotas de módulo desabilitado) e na UI (menus, campos de recurso com `module`). Permissões finas de negócio (papel → permissões) são modeladas no backend e editadas via o próprio CRUD genérico (`PermissionAccordion.vue`).

## 8. Tratamento de erro e observabilidade

- **`utils/apiError.js`** normaliza qualquer erro do axios/DRF: distingue rede/400/401/403/404/409/422/500+, separa erros de campo (`fieldErrors`) da mensagem geral, sempre devolve uma mensagem compreensível.
- **Handler global**: `main.js` define `app.config.errorHandler`, que despacha um `CustomEvent("app:unhandled-error")`. `App.vue` usa `composables/useGlobalErrorHandler.js` para escutar esse evento e mostrar um Toast — sem isso, um erro não tratado em qualquer componente quebrava a tela em silêncio.
- **Sentry** (`src/sentry.js`): só inicializa se `VITE_SENTRY_DSN` estiver definido (`.env`) — sem DSN, zero overhead, comportamento idêntico a hoje.

## 9. Tema e design tokens

Toggle claro/escuro no `Topbar.vue` (`toggle-theme`), estado via `provide/inject("theme")` em `AppLayout.vue`, aplicado como `data-theme` na raiz do app. Tokens em `src/styles/tokens/` (`colors.css` com blocos `[data-theme="light"|"dark"]`, `spacing.css`, `typography.css`, `density.css` — escala compacta) e `primevue-tokens.css` (mapeia variáveis de componente do PrimeVue para o sistema de tokens).

Em produção, tema, restaurante selecionado e identidade/nome do terminal são
persistidos por `services/browserPersistence.js` em cookies `Secure`,
`SameSite=Lax` e `Path=/`; o frontend não grava esses valores no
`localStorage`. Na primeira leitura, valores de versões antigas são migrados e
removidos do armazenamento local. Em desenvolvimento, o `localStorage`
continua habilitado porque o Vite normalmente roda em HTTP. Tokens de
autenticação não passam por esse serviço: continuam nos cookies `HttpOnly`
emitidos exclusivamente pelo backend.

## 10. Como rodar em desenvolvimento

```bash
npm --prefix frontend install
npm run dev:frontend      # a partir da raiz do monorepo — atalho para: npm --prefix frontend run dev
# ou, dentro de frontend/:
npm run dev               # vite, porta 5173
npm run build              # build de produção
npm run lint                # eslint src --ext .js,.vue
npm run test                 # vitest run
npm run preview               # serve o build localmente
```

`vite.config.js` carrega o `.env` da **raiz do monorepo** (não de `frontend/`) — um único arquivo de env compartilhado entre backend/frontend/Flutter. Em dev, o servidor Vite faz proxy de `/api` e `/ws` para `VITE_BACKEND_TARGET` (default `http://localhost:8001`) — assim o app sempre chama a própria origem, e os cookies httpOnly (`SameSite=Lax`) funcionam mesmo atrás de um devtunnel.

## 11. Configuração / variáveis de ambiente

Vem do mesmo `.env` documentado em [`BACKEND.md`](BACKEND.md#10-configuração--variáveis-de-ambiente) (raiz do monorepo). As relevantes para o frontend:

- `VITE_BACKEND_TARGET` — alvo do proxy do Vite em dev.
- Relatórios: `views/ReportsView.vue` monta a barra de filtros por seção e delega os painéis maiores a `components/reports/`: `OrdersCancellationsPanel.vue` (seção Pedidos: KPIs de cancelamento, por hora, por autorização, listas de pedidos cancelados e itens retirados; filtros de autorização e tipo) e `SalesHeatmap.vue` (seção Vendas: mapa de calor da semana atual, dia × hora com os horários no topo, com origem Tudo/Comanda/Balcão e medida Itens/Valor; tom relativo ao pico do período) e `CashMovementsReport.vue` (seção Caixa, rota `relatorios/caixa`: gaveta por dia, resumo, por caixa/operador, sessões e movimentos, com filtro por caixa). O CSV de cada seção sai do endpoint da própria seção (`reportService.endpoints`). Uma movimentação abre `CashMovementDetailsDialog.vue`; uma sessão abre `CashSessionDetailView.vue` (`caixa/sessoes/:id`), que reúne entradas, saídas, suprimentos, recebimentos, os totais por forma de pagamento com o total geral (`CashSessionPaymentTotals.vue`, somados no servidor: `payment_totals`/`payments_total` do `/statement/`), itens e ocorrências e permite imprimir ou exportar o extrato completo. Seção Comandas (`relatorios/comandas`, `components/reports/CommandsReport.vue`): o salão agora (em uso, a receber, presas em conta aberta, livres) e o período (pagas, ticket médio, usadas, tempo médio aberta, consumo perdido), com as comandas em uso e o resumo por número. As tabelas de relatório (`ReportDataTable`) ordenam a lista INTEIRA (`reportService` pede `LINHAS_DO_RELATORIO` = 1.000); passando disso, `total` faz a tabela avisar "Mostrando X de Y". Coluna de tempo usa `type: "duration"` (minutos como número, lidos "1 h 25 min"): como texto, "45 min" ordenava depois de "1 h". No PDV web, ao chegar em "Pedido pago!", `useDanfePrintQuestion` + `components/pdv/DanfePrintQuestion.vue` perguntam "Imprimir a NFC-e?" quando o restaurante tem `ask_print_danfe` (ENTER imprime, ESC/Cancelar/clique fora cancelam); a janela de impressão abre no gesto (senão o navegador a bloqueia) e espera a SEFAZ autorizar. Com `nfce_emission_mode=on_print` a pergunta sai sempre, sem nota ainda, e o "Imprimir" emite por `/invoices/emit/` antes de imprimir; com `never` não pergunta. No form de Restaurantes o modo é um campo `type: "radio"` (`components/form/RadioGroupField.vue`), e `travadoPor` (`composables/useCamposTravados.js`) liga e bloqueia "Perguntar antes de imprimir a NFC-e" quando o rádio está em "Emitir ao confirmar a impressão". Na lista de Pedidos, o filtro "NFC-e → Pagos sem NFC-e" (`sem_nfce`; `quickFilters[].fieldLabel` dá o nome do filtro) e a ação em lote "Emitir NFC-e" (`type: "invoice-bulk-emit"`, reaproveita `InvoiceBulkActionButton.vue` com `endpoint: "/orders/bulk-emit-invoice/"`) emitem no worker a nota das vendas que ficaram sem ela. `CashRegisterView.vue` reutiliza esses detalhes, autoriza sangria e divergência só com a senha de ações do caixa (`cash_password` no `/approve/`), como o PDV, e mostra operador, terminal, autorização e saldo após cada movimento. O form de Restaurantes (`config/resources.js`) tem "Comandas por mesa" e "Carência de cancelamento" na seção Operação.
- KDS: `KdsStationsView.vue` incorpora `KdsRulesEditor.vue`, que ordena e
  edita regras de inclusão, exclusão e movimentação automática por estação.
  Ao criar uma estação com um dos modelos, o backend configura recebimento,
  avanço por status e um SLA que ativa o alerta de tempo do quadro; todas as
  regras continuam editáveis. Para estações antigas sem regras, o editor pode
  aplicar um modelo sem apagar as colunas existentes. Cozinha ganha a coluna
  “Cancelados”, onde ficam os itens cancelados e seus motivos; os outros
  modelos continuam ocultando cancelados. Para cancelar, use o pedido e
  informe o motivo: arrastar um card para essa coluna não cancela o item.
  O board pede os itens já resolvidos para a estação selecionada, atualiza a
  cada 15 segundos para aplicar regras de tempo, oferece tela cheia nativa e
  aceita arrastar cards por mouse ou toque; tocar sem arrastar continua abrindo
  o detalhe com as ações anterior/próxima. A posição visual usa
  `kds_position`, independente para cada estação.
- Relatórios: a casca global reserva o espaço superior da página; o contêiner
  compartilhado usa `--page-section-gap` entre filtros, KPIs, gráficos e
  tabelas, inclusive nas seções que não usam os painéis especializados.
- `API_URL` — usado no build de produção (`docker-compose.yml`), normalmente `/api/v1` (same-origin, sem CORS).
- `VITE_SENTRY_DSN`, `VITE_SENTRY_ENVIRONMENT`, `VITE_SENTRY_TRACES_SAMPLE_RATE` — opcionais, Sentry do frontend (projeto separado do Sentry do backend).

Em produção, a URL da API não é fixada no build: `runtime-config.js.template` vira `runtime-config.js` via `sed` num `docker-entrypoint.sh` próprio, executado no start do container (`window.RUNTIME_CONFIG = { API_URL: "...", WS_URL: "..." }` — `WS_URL` é opcional e fica vazio quando o WebSocket acompanha a origem da API), permitindo promover a mesma imagem entre ambientes sem rebuild.

## 12. Produção

**Build** (`frontend/Dockerfile`, multi-stage, sem nginx):

1. `node:24-alpine` — `npm ci` + `npm run build` (sourcemaps desligados, `console`/`debugger` removidos pelo esbuild, chunks separados por vendor: `primevue`, `vue`, `axios`).
2. `node:24-alpine` (stage de runtime) — instala o pacote `serve` (versão pinada), copia só `dist/`, o template de runtime-config, `serve.json` (cache headers) e `docker-entrypoint.sh`.

**Serving**: o container roda `docker-entrypoint.sh` (gera `dist/runtime-config.js` a partir do template) e então `serve dist -l 8080` — só serve os estáticos da SPA em HTTP puro, com os `Cache-Control` de `serve.json` (`index.html`/`runtime-config.js` sem cache, `assets/` imutável 1 ano). **Sem `-s`**: o fallback de rota mora no `serve.json` e só reescreve caminho **sem ponto** (`/pedidos` → `index.html`); arquivo que falta dá **404**. Com o `-s` antigo, a aba aberta antes de um deploy pedia `assets/HomeView-<hash-velho>.js`, recebia o `index.html` com 200 (e cache de 1 ano) e quebrava com "Failed to fetch dynamically imported module". Do lado do painel, `utils/staleChunkReload.js` recarrega a página **uma vez** quando esse erro aparece, para a aba pegar a versão nova. **Não há proxy nem TLS neste container**: na nuvem, o serviço `nginx` do `docker-compose.yml` (atrás da Cloudflare, ver [`nginx/`](../nginx/README.md)) serve o painel em `app.starchef.com.br` e a API em `api.starchef.com.br`, com rate limiting, compressão e os cabeçalhos `nosniff`/`X-Frame-Options`. A CSP ainda não está ligada: com a API em outro host, a antiga `connect-src 'self'` bloquearia o painel, e ele também chama ViaCEP, Cosmos, Google Fonts e o S3/R2 — cada um precisa estar listado (o `style-src 'unsafe-inline'` continua necessário: o PrimeVue injeta estilo inline via JS).

Subir tudo: `docker compose pull && docker compose up -d` (baixa as imagens publicadas de backend/frontend, nada é buildado no host; `frontend` e `backend` ficam em HTTP puro, publicados só em loopback por padrão — ver [`BACKEND.md`](BACKEND.md#11-produção) para o que mais sobe e o fluxo de request completo).

## 13. Testes e CI

`npm run test` (Vitest + jsdom): hoje cobre `utils/apiError.js` (todos os casos de status HTTP) e `components/AppIcon.vue` (smoke de render). `.github/workflows/frontend.yml` roda o job `build` em push/PR tocando `frontend/**`: `npm ci` → `lint` → `test` → `build` → `npm audit --production`.

**Imagem de produção**: depois do `build` passar, o job `build-and-push-image` builda `frontend/` e publica em `ghcr.io/<owner>/starchef-frontend`. Roda **só em tag `vX.Y.Z`** (ver [`FLUTTER_DESKTOP.md`§12](FLUTTER_DESKTOP.md#12-build-e-release) pra o fluxo completo de release) — nunca em PR nem em commit direto na `main`, pra backend/frontend/flutter saírem sempre com a mesma versão sem duplicar build a cada push. Sai `sha-<curto>` + `X.Y.Z` + `X.Y` + `latest`. Sem build args/secrets — a mesma imagem serve qualquer ambiente (§11 acima).

**Limpeza do GHCR**: o job `cleanup-old-images` roda depois e poda versões por idade (`dataaxiom/ghcr-cleanup-action`, `older-than: 1 year`) — qualquer versão (com tag ou não) com mais de 1 ano é apagada, exceto a que estiver marcada `latest` no momento (protegida sempre, não importa a idade).

## 14. Referências

- [`BACKEND.md`](BACKEND.md) — a API que este frontend consome.
- [`FLUTTER_DESKTOP.md`](FLUTTER_DESKTOP.md) — o outro cliente da mesma API (PDV desktop offline-first); não compartilha código com este frontend, mas compartilha o `.env` da raiz e os mesmos contratos de API.

---

## Permissão por código

Além do gate de módulo que já existia, o schema de
recurso aceita `permission` (e colunas/campos/ações aceitam o mesmo). O
`auth.hasPermission(code)` lê `user.permissions`, que o `/auth/me/` já devolve
resolvido pelo backend. O router bloqueia acesso por URL direta e a Sidebar
oculta o item — em vez de o usuário descobrir pelo 403 depois de preencher um
formulário inteiro.

**Tipos novos no CRUD genérico**, reaproveitáveis por qualquer recurso:
`type: "file"` (upload multipart simples ou múltiplo com `multiple: true`, ver
`useResourceForm.buildMultipartPayload`),
colunas `image`/`bytes`, e as ações de linha `external`, `versions` (histórico
com restaurar) e `apply-template`.
