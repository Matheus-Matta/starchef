# StarChef Backend — Guia Completo

> Django REST API multi-tenant para gestão de restaurantes: pedidos, PDV, KDS, caixa, cardápio, estoque, impressão/balanças e relatórios. Este documento cobre visão geral, arquitetura, como rodar em desenvolvimento e como funciona em produção. Para o inventário de features de negócio faltando, veja [`GAP_ANALYSIS.md`](GAP_ANALYSIS.md); para a arquitetura de código/estrutura em nível macro, veja [`ARCHITECTURE.md`](ARCHITECTURE.md) (mais enxuto, complementar a este).

## 1. Stack tecnológica

| Camada | Tecnologia |
|---|---|
| Framework | Django 5 + Django REST Framework |
| Tempo real | Django Channels + Redis (WebSocket) |
| Fila/agendamento | Celery + Redis (broker/result backend) |
| Auth | `djangorestframework-simplejwt`, JWT em cookies httpOnly |
| Banco | PostgreSQL (produção) / SQLite (dev e testes) |
| Documentação de API | `drf-spectacular` (OpenAPI/Swagger) |
| Admin | `django-unfold` (UI customizada sobre o Django Admin) |
| Config/env | `python-decouple` |
| Servidor ASGI | Daphne (dev) / Gunicorn + `uvicorn.workers.UvicornWorker` (produção) |
| Erros/observabilidade | Sentry (opcional, via `SENTRY_DSN`) |
| Lint | `ruff` |
| Testes | `pytest` + `pytest-django` + `pytest-cov` |

## 2. Estrutura de pastas

```
backend/
  config/                 settings (base/development/production/test), urls.py, routing.py (WS), celery.py, asgi.py
  apps/
    core/                 infraestrutura transversal (ver §4)
    images/               acervo central de imagens e galerias de produto
    accounts/             conta (tenant raiz), planos, usuários, perfis, papéis/permissões, login
    restaurants/          Restaurant/Branch, mesas, setores, comandas, zonas/entregadores de delivery
    customers/             clientes e endereços
    menu/                  categorias, produtos, variações, adicionais, insumos, fichas técnicas, catálogos (Menu/MenuItem)
    orders/                pedidos, itens, lotes de produção, WebSocket de cozinha (KitchenConsumer)
    kitchen/               telas/config do KDS (estações e colunas)
    payments/              formas de pagamento, pagamentos, caixa (CashRegister/CashMovement)
    printers/              impressoras, balanças, leituras de peso, fila de impressão (PrintJob)
    stock/                 fornecedores, locais, entradas, lotes e movimentações de estoque
    invoices/               perfil/config fiscal, notas e provedores Manual + Focus NFe
    integrations/           contratos de integração externa (ex.: FiscalProvider)
    reports/                endpoints de relatórios agregados
    sla/                    acordos de nível de serviço operacionais
    notifications/          notificações internas + WebSocket
    realtime/               canal WebSocket genérico por conta (broadcast de eventos de modelo)
    data_exchange/          import/export CSV
  requirements/            base.txt / development.txt / production.txt
  tests/                   testes de integração cross-app (fluxo de pedido, auth, balança, impressão de comanda)
  gunicorn.conf.py         config do Gunicorn em produção
  pyproject.toml           config do ruff
  pytest.ini
```

Cada app de domínio segue o padrão: `models.py`, `serializers.py`, `views.py` (ViewSets DRF), `admin.py`, e `services.py` quando há regra transacional não trivial (ex.: `orders/services.py`, `payments/services.py`, `printers/services.py`).

As credenciais da Focus NFe ficam em `accounts.FocusNfeConfig`, numa relação `OneToOne` com `Account`. O `.env` apenas provisiona esse registro na migration/criação da conta; chamadas externas nunca usam o `.env` como fallback.

O certificado A1 e sua senha ficam somente nos campos canônicos
`FiscalConfig.certificate_file` e `certificate_password`. A consulta direta à
SEFAZ e a sincronização da empresa na Focus leem esses mesmos campos. A migration
`invoices.0010_unifica_certificado_focus` copia os valores legados da Focus para
o cadastro canônico e remove os dois campos duplicados.

As credenciais da Bluesoft Cosmos ficam em `accounts.CosmosConfig`, também em
`OneToOne` com `Account`. A integração nasce desativada e não usa fallback do
`.env`: cada conta informa seu próprio `X-Cosmos-Token` e `User-Agent`. O token
é somente escrita; a API devolve apenas `api_token_configured`/`is_ready`.
`apps/invoices/cosmos.py` pesquisa produtos por descrição, sugere NCM/CEST e
mantém o resultado em cache por sete dias para economizar a cota da Cosmos.

## 3. Como rodar em desenvolvimento

Pré-requisito: um venv Python com `pip install -r backend/requirements/development.txt`. Por padrão, dev usa **SQLite** e serviços locais em memória (sem precisar de Postgres/Redis rodando).

A partir da raiz do monorepo (`package.json` raiz tem os atalhos):

```bash
npm run dev            # sobe backend (Daphne) + frontend (Vite) + Celery worker/beat juntos, um Ctrl+C encerra tudo
npm run dev:backend    # só o backend: manage.py runserver 0.0.0.0:8001 --noreload
npm run migrate        # manage.py migrate
npm run seed           # manage.py seed_demo — popula dados de demonstração
npm run shell          # manage.py shell
```

`npm run dev` usa o comando customizado `manage.py runservices`, que orquestra tudo num terminal só (libera a porta antes de subir, roda migrations com `--migrate`, pula Celery worker/beat se `CELERY_TASK_ALWAYS_EAGER=True`, que é o padrão em dev).

Comandos de management úteis (`apps/*/management/commands/`):

| Comando | O que faz |
|---|---|
| `seed_demo [--reset-sqlite]` | Popula/reseta dados de demonstração (conta, filial, papéis, usuário, produtos) |
| `sync_permissions` | Upsert idempotente do catálogo canônico de permissões a partir de `apps/accounts/permission_catalog.py` |
| `create_tenant_user` | Cria/atualiza um usuário com perfil de tenant corretamente configurado (account/restaurant/branch/role) |
| `runservices` | Orquestra backend+frontend+Celery localmente |

Rodar os testes:

```bash
cd backend
python -m pytest -q                                    # suíte completa
python -m pytest --cov=apps --cov-report=term-missing   # com cobertura
python -m pytest apps/<app> -q                          # só um app
ruff check .                                             # lint
manage.py makemigrations --check --dry-run               # checar migration pendente
```

## 4. `apps/core` — infraestrutura transversal

Todo modelo de domínio herda de classes base em `apps/core/models.py`:

- `UUIDModel` — PK `UUID`.
- `TimeStampedModel` — `created_at`/`updated_at`.
- `SoftDeleteModel` — soft delete (`deleted_at`); o manager padrão filtra deletados, `all_objects` acessa tudo.
- `TenantModel` — combina UUID + timestamps + auditoria + escopo automático por conta (a base usada pela maioria dos modelos de domínio).
- `AuditLog` — log de auditoria genérico (usado por `apps/core/audit.py:record_audit`).
- `IdempotencyRecord` — suporte ao middleware de idempotência (abaixo).

Outras peças centrais:

- **`apps/core/idempotency.py`** — `IdempotencyMiddleware`, registrado globalmente no `MIDDLEWARE`. Aplica-se a **todo** `POST/PUT/PATCH/DELETE` da API (exceto `/api/v1/auth/` e `/admin/`) que enviar o header `Idempotency-Key`: a primeira execução grava a resposta junto da chave; repetições devolvem a resposta gravada sem reexecutar nada. Existe justamente para o PDV Flutter poder reenviar operações da fila offline sem duplicar venda.
- **`apps/core/serializers.py`** — `TenantModelSerializer`, base de todo serializer de domínio. Além do escopo por conta, aplica **piso zero em todo numérico gravável** (`DecimalField`/`FloatField`/`IntegerField`), teto de inteiro de 64 bits e `restaurant`/`branch` opcionais no input. Campo que existe negativo de propósito se declara em `Meta.signed_fields` (`price_delta`, `margin_percent`, `quantity` de movimento de estoque). Não existe mais lista opt-in de não-negativos.
- **`apps/core/envelope.py`** — `ApiErrorEnvelopeMiddleware`, o mais externo do `MIDDLEWARE`. **Todo erro (>= 400) sob `/api/` sai em `{success: false, status_code, error: {code, message}}`**, venha de onde vier: exceção do DRF (já tratada em `apps/core/exceptions.py`), `Response({"detail": ...}, 400)` direto na view, `JsonResponse` dos middlewares de tenant/idempotência, ou a página HTML de 404/405 do Django numa rota que não existe. `{"detail": "x"}` vira `message: "x"`; `{"campo": [...]}` fica inteiro em `message`; um corpo já estruturado com `code` + `message` + extras (o 409 de caixa ocupado, com `session`) entra inteiro em `error`. Nas views, `response.data` continua o que era — só os bytes mudam; testes que leem `resp.json()` leem `["error"]["message"]`.
- **`apps/core/permissions.py`** — `HasTenantAccess` (usuário precisa pertencer a um tenant) e `HasModulePermission` (bloqueia endpoints de módulos opcionais não contratados pela conta — ver módulos abaixo).
- **`apps/core/modules.py`** — sistema de módulos: `MODULE_BASE` (sempre liberado) + opcionais `financeiro`, `logistica`, `ecommerce`, `entrega`, habilitados por conta em `Account.enabled_modules` (JSON field). Views declaram `required_module = MODULE_FINANCEIRO` (por exemplo `invoices` e `stock`); sem o módulo, a API responde 403.
- **`apps/core/admin_mixins.py`** — `TenantAdminMixin`/`TenantModelAdmin` (base do Unfold) filtram automaticamente queryset e FKs por tenant no admin, preenchem `account` ao salvar e ignoram soft-deleted.
- **`apps/core/tenant.py`** — `ContextVar` que expõe a conta corrente fora do ciclo request/response (ex.: dentro de tasks Celery, via `celery_tenant_context`).

## 5. Autenticação e multi-tenancy

- **Login** (`LoginView`, baseado em `TokenObtainPairView`): valida credenciais, retorna os tokens no corpo **e** grava em cookies httpOnly (`apps/core/cookies.py:set_auth_cookies`) — a menos que a requisição peça `no_cookie=true` (usado na reautenticação gerencial temporária do caixa, ver `CashRegisterView` no frontend). Também grava `sc_session`, um cookie legível (sem valor sensível) só para o frontend saber que há sessão sem precisar decodificar o JWT.
- **Refresh**: `CookieTokenRefreshView` lê o refresh token do corpo ou do cookie, reemite tokens e regrava os cookies.
- **Logout**: `LogoutView` faz blacklist do refresh token e limpa os cookies.
- **Autenticação por requisição**: `apps/core/authentication.py:CookieJWTAuthentication` tenta primeiro `Authorization: Bearer`, senão cai no cookie httpOnly. Proteção CSRF vem do `SameSite=Lax` (cookie não trafega em POST/PUT/PATCH/DELETE cross-site).
- **Dois escopos de cookie**: o painel usa `sc_access`/`sc_refresh`/`sc_session`; um segundo escopo (`sf_access`/`sf_refresh`/`sf_session`) existe para um aplicativo que bata no mesmo backend pelo mesmo domínio. Os dois aplicativos batem no mesmo backend, então os cookies caem no mesmo domínio — com o mesmo nome, entrar no segundo aplicativo derrubaria a sessão do painel na outra aba, e as duas telas passariam a agir como o último usuário que entrou. Quem escolhe qual escopo ler é o header `X-Auth-Scope` (`apps/core/cookies.py`, `request_auth_scope`); sem ele, painel. Forjar o header não dá privilégio nenhum: ele só seleciona entre cookies do próprio navegador.
- **Resolução de tenant**: `apps/core/middleware.py:TenantMiddleware` roda em toda request (exceto rotas públicas) e autentica o JWT manualmente antes do DRF. Resolve `request.account` a partir de `user.profile.account`; o superusuário pode injetar `X-Account-ID` no header para escolher outro tenant. **A API nunca opera em escopo global** — nem para superusuário, que age como admin da conta a que está vinculado. Sem conta resolvida a request é barrada (403 com mensagem explícita) e o login nem completa; os querysets tenant ainda devolvem vazio como segunda camada (`TenantQuerySetMixin`). Enxergar todas as contas de uma vez é papel do `/admin`, que é isento deste middleware. A identidade também vem sempre do JWT, nunca do `sessionid`: estar logado no `/admin` no mesmo navegador não muda o que a API entrega ao app (e o cookie de sessão fica restrito a `/admin/` via `SESSION_COOKIE_PATH`). Há uma segunda camada, `TenantResponseSafetyMiddleware`, que varre o JSON de resposta e bloqueia qualquer registro cujo `account_id` não bata com o tenant da requisição — defesa em profundidade contra vazamento cross-tenant.
- **Cadastro reutilizável vinculado a restaurantes** (`apps/core/vinculo_restaurantes.py`): categoria, adicional, insumo, fornecedor e perfil fiscal são UM registro por conta ("farinha" não se duplica por unidade), com a lista `restaurants` dizendo onde valem — o mesmo desenho do produto. Quem não é admin vê só o que está vinculado ao restaurante do perfil; o admin em "Todos" vê tudo, e com uma unidade na barra lateral vê as dela. `restaurant` (o FK) é só o dono. Antes eram "da conta toda" (`restaurant = NULL`) e o gerente do A via os cadastros do B; a migração `menu/0014` ligou cada um ao restaurante mais antigo e a todo restaurante que já o usava. O vínculo se mantém sozinho (`menu/vinculo_automatico.py`): estoque que mexe num armazém do B liga o insumo ao B, e produto que vende no B leva para o B a categoria e o perfil fiscal dele. O saldo do insumo na lista e a posição de estoque contam só os armazéns do restaurante do recorte.
- **Perfis de Acesso fixos** (`apps/accounts/role_catalog.py`): Garçom ⊂ Caixa ⊂ Gerente, Administrador (catálogo inteiro), e duas especialidades fora dessa escada, com nível abaixo do garçom: **E-commerce** (site) e **Balança** (`scale`, só `scale.operate` + `menu.view`). O perfil Balança lança a pesagem na comanda (`CanOperateScale`) e LÊ balanças e impressoras (`CanUseOrManageDevices` em GET); trocar a impressora da balança continua exigindo `devices.manage`. O código do perfil chega aos apps em `profile_type`, e o PDV desktop abre direto na Balança Rápida quando ele é `scale`. Perfil ou código novo pede migration de seed (`accounts.0009`, `accounts.0011`).

## 6. WebSocket / tempo real

`config/routing.py` agrega as rotas WebSocket autenticadas via `apps/core/jwt_middleware.py:JwtAuthMiddlewareStack`. A credencial é lida primeiro de `Authorization: Bearer <access JWT>`, depois do cookie httpOnly e, apenas para clientes antigos, de `?token=`. O Caixa Principal usa o header Bearer para que o token não apareça em URLs nem em logs de proxy.

| Rota | Consumer | Uso |
|---|---|---|
| `/ws/realtime/` | `apps/realtime/consumers.py:RealtimeConsumer` | Canal genérico por conta; qualquer app pode publicar eventos de modelo via `broadcast_model_event` (`apps/realtime/events.py`) para o frontend atualizar listas/boards sem polling |
| `/ws/pdv/<restaurant_id>/` | `apps/realtime/consumers.py:PdvRealtimeConsumer` | Canal dedicado do Caixa Principal. Exige JWT válido, confirma que o restaurante está ativo e pertence à conta do usuário e descarta eventos de outras unidades. Envia mudanças de mesas, comandas, pedidos/itens, produtos, clientes, pagamentos, caixa, impressoras, balanças e demais modelos do tenant |
| `/ws/kitchen/<branch_id>/<sector>/` | `apps/orders/consumers.py:KitchenConsumer` | Específico do KDS. Grupo por conta+filial+setor; acesso restrito a quem pertence à filial ou tem perfil admin/owner/manager. Eventos: `order_item.sent` (item mandado à cozinha) e `order_item.status_changed` |
| `/ws/notifications/...` | `apps/notifications/consumers.py:NotificationConsumer` | Grupo por usuário; envia contagem de não lidas na conexão e um evento `notification` por notificação nova |

O protocolo do PDV usa mensagens `{"event":"model.created|model.updated|model.deleted","payload":{...}}`. O payload contém somente metadados de invalidação (`resource`, `id`, `restaurant_id`, `branch_id`, `changed_fields`, `occurred_at` e `protocol_version`), nunca senhas ou dados completos. Ao receber o evento, o desktop relê pela API REST autenticada apenas o conjunto afetado e atualiza seu cache. A conexão mantém heartbeat, reconecta com backoff e faz uma única reconciliação ao reconectar; não há polling periódico de dados.

A troca da senha de ações do caixa publica a invalidação dedicada
`restaurants.cashauth`, restrita ao restaurante. A hash não viaja no evento; o
PDV consulta `cash-auth` uma vez ao recebê-lo ou ao reconectar.

Os signals de `apps/realtime/signals.py` cobrem criação, alteração, exclusão lógica/física e relações N:N de todos os `TenantBaseModel`. Operações em lote de mesas/comandas, que não executam signals do Django, publicam um evento compacto de coleção explicitamente.

### Divergência de vendas (`apps/payments/discrepancy*.py`)

Num pico, pedidos passam sem lançamento: o caixa recebe, mas não existe
pedido nem NFC-e. Criar um "pedido fictício" com o valor que falta mistura
conciliação financeira com documento fiscal — a NFC-e emitida depois não
regulariza a mercadoria que já circulou sem nota (a SEFAZ-RJ aponta a
denúncia espontânea). Por isso a `SalesDiscrepancy` é um registro
ADMINISTRATIVO: sessão de caixa, valor por forma de pagamento (o total é
calculado no servidor), motivo e desfecho. Não cria pedido, venda nem nota.

```
POST /api/v1/cash-discrepancies/                    registra (cash.manage ou cash.approve)
POST /api/v1/cash-discrepancies/{id}/review/        aberta → analisada (cash.approve)
POST /api/v1/cash-discrepancies/{id}/regularize/    → regularizada, com `note` (o desfecho fiscal)
POST /api/v1/cash-discrepancies/{id}/cancel/        → cancelada, com `reason` (não se apaga)
GET  /api/v1/cash-discrepancy-report/?cash_registers=a,b   relatório das sessões (até 100)
```

As transições travam a linha e releem o status depois da trava: decisão
repetida ou concorrente responde 409; faltar a nota ou o motivo, 400. O
relatório soma, por sessão e no total, as vendas registradas no PDV
(pagamentos aprovados da sessão), as divergências (sem as canceladas) e o
recebido, por forma de pagamento — em LOTE: três consultas para qualquer
número de sessões. Sincroniza nos dois sentidos com "maior versão vence": o
status só anda para a frente, e "loja vence" faria de toda análise na nuvem
um conflito.

## 7. Pedidos, pagamento e impressão

**Ciclo de vida do `Order`** (`apps/orders/models.py`) tem três eixos independentes:

- `status`: `open → awaiting_payment → paid` (ou `cancelled`/`refunded`).
- `production_status`: `idle → sent_to_kitchen → preparing → partially_ready → ready → delivered`.
- `payment_status`: `pending → partial → paid` (ou `cancelled`/`refunded`). Ao cancelar o pedido, pagamentos pendentes ou parciais passam a `cancelled`; se ele estava pago, passa a `refunded` sem executar estorno financeiro nesta etapa.

Regras aplicadas em `apps/orders/services.py`: pedido pago/cancelado/estornado fica bloqueado para edição de itens e fechamento; o cancelamento de pedido pago marca `payment_status=refunded`, sem estorno financeiro; cancelamento exige motivo e cancela, na mesma transação, a nota fiscal vinculada (inclusive descartando a pendente para impedir emissão posterior); retroceder um item pronto exige perfil de gerente/dono/admin; mesa ocupada não abre pedido paralelo; fechamento e pagamento usam `transaction.atomic`; pagamento aceita `Idempotency-Key`. Para cartão, `metadata.card_subtype` (`debit` ou `credit`) é obrigatório no fluxo de pedido, persistido em `Payment.card_subtype` e usado para gerar o meio de pagamento correto na NFC-e.

No fechamento, `POST /orders/{id}/close/` aceita `fiscal_customer_cpf` ou
`fiscal_customer_cnpj`. O CPF/CNPJ é validado, normalizado para 11/14 dígitos e
armazenado no pedido antes do pagamento. A emissão automática e
`POST /invoices/emit/` usam o documento para preencher `recipient_cpf` ou
`recipient_cnpj`; o provider Focus envia `cpf_destinatario` ou
`cnpj_destinatario` na NFC-e. CPF e CNPJ são mutuamente exclusivos. Uma string
vazia remove a identificação do pedido. O campo CNPJ aceita os formatos
numérico e alfanumérico, com 14 caracteres e dígitos verificadores numéricos.

**Desconto manual aprovado** (`apps/orders/discount_approval.py`): o `discount`
do `/close/` que MUDA precisa de aprovação. Gerente aprova pelo cargo
(`own`); os demais, no mesmo corpo, com `cash_password` (senha de ações do
caixa) ou `authorization_username`/`authorization_password` de quem tem
`cash.approve` (`delegated`) — sem isso, **403**. O pedido grava
`discount_authorized_by`, `discount_authorization` e `discount_authorized_at`
(sincronizados), e a auditoria `order_discount_approved` guarda de quanto para
quanto. Desconto inalterado não pede de novo; zerar limpa o registro. Desconto
+ cupom não passam do subtotal (400). Na NFC-e, o desconto é rateado por item
sem que nenhum receba mais que o próprio valor (`_allocate_discount`): o rateio
antigo jogava a sobra no último item e, com um item barato no fim, gerava
`vDesc > vProd` — rejeição da SEFAZ.

`expected_total` é uma referência de concorrência enviada pelo PDV. Se
divergir, o backend não recusa o fechamento: conclui com o total autoritativo
recalculado sob lock e devolve `total_reconciled`, `client_expected_total` e
`authoritative_total` para o terminal atualizar a tela antes do pagamento.

**A taxa de serviço acompanha o subtotal.** O fechamento grava a alíquota
aplicada em `Order.service_fee_percent`, e `recalculate_order` refaz a taxa a
partir dela sempre que o subtotal muda. Sem isso, um item entregue depois do
fechamento — a fila offline do PDV entrega na ordem dela, e um item recusado por
preço sobe depois de corrigido — aumentava o subtotal com a taxa congelada no
subtotal antigo, e o total do servidor deixava de bater com o que o PDV cobrou.
Taxa digitada à mão pelo gerente (`service_fee` no corpo) grava
`service_fee_percent = NULL` e nunca é reescrita pelo recálculo.

A migration `orders.0006` conserta o que já estava no banco: realinha subtotal,
taxa e total dos pedidos em `awaiting_payment`. Não toca pedido pago, cancelado
ou estornado (livro fechado se corrige por estorno, não por UPDATE) nem pedido
aberto (a taxa nasce no fechamento; gravá-la antes a faria aparecer no
carrinho). Para rodar o mesmo reparo depois — um pedido específico, um
restaurante que mudou de percentual — existe
`python manage.py repair_order_totals --adopt-restaurant-percent --apply`
(sem `--apply` apenas relata; aceita `--order`, `--restaurant` e `--branch`).

`PATCH /orders/{id}/` aceita `discount` e `delivery_fee`; `perform_update`
recalcula taxa e total quando um deles muda, para a API genérica não deixar o
total defasado do jeito que o fechamento deixava.

**Senha de ações do caixa**: o cadastro de restaurante recebe a senha comum
escolhida pelo responsável (por exemplo, `123`), nunca uma hash. O modelo
converte automaticamente qualquer valor novo para PBKDF2-SHA256, inclusive
quando vem do Django Admin, import ou script; a API expõe apenas
`has_cash_action_password` e o endpoint autenticado `cash-auth` entrega a hash
ao PDV para verificação offline. A migration `restaurants.0003` converte valores
simples já existentes sem alterar hashes válidas.

**Impressão** (`apps/printers/services.py`): o backend **não** gera ESC/POS. `register_print_job` renderiza um template HTML (`apps/printers/templates/printers/{receipt,weigh_ticket}.html` etc. conforme o tipo) e grava em `PrintJob.html_content`, mais um payload de texto monoespaçado 48 colunas com código de barras Code128. Quem entrega fisicamente é o **agente local do desktop Flutter** (`local_device_agent.dart`, ver [`FLUTTER_DESKTOP.md`](FLUTTER_DESKTOP.md)). O agente recebe a criação do `PrintJob` pelo WebSocket do PDV, busca a fila pendente pela API e imprime via rede/serial/spool do SO; também reconcilia a fila uma vez ao conectar ou reconectar, sem polling periódico.

**Balanças**: `Scale` representa a balança física (porta, protocolo Toledo/Filizola/Urano/genérico), com `agent_instance_id` + `agent_lease_expires_at` — um lease de posse exclusiva por um agente desktop, para dois terminais não disputarem a mesma balança. `ScaleReading` é o peso reportado (pelo agente ou digitado manualmente no PDV), e quando vinculado a um `order_item` alimenta a precificação por quilo.

**KDS só mostra produto por unidade.** O produto vendido por peso
(`Product.pricing_unit == "kg"`, o prato da balança) já está servido: no envio
à produção — do pedido (`dispatch_kitchen_batch`) e da comanda
(`dispatch_command_batch`) — ele sai **entregue** (`orders/weighed_production.py`),
com `sent_to_kitchen_at` gravado (cancelar depois continua exigindo autorização).
Assim ele não aparece no quadro nem prende o `production_status` do pedido em
"enviado"; pedido só de peso termina `delivered`. `/kitchen/items/` também
exclui o peso, o que tira da tela o que foi enviado antes desta regra. A
impressão da cozinha não mudou.

**KDS e estações**: `KdsStation.rules` guarda até 50 regras declarativas por
estação. As ações são incluir, excluir e mover; as condições cobrem tipo do
pedido, setor, status do item/pedido/pagamento/produção/entrega, mesa, comanda,
observação e tempo desde o envio ou na coluna. Estações existentes continuam
com `rules=[]`; o editor oferece `POST /kitchen/stations/{id}/apply-template-rules/`
para aplicar um modelo a essas estações, preservando as colunas existentes e
recusando a substituição de regras próprias. Estações novas criadas em branco
recebem a regra editável “Incluir todos os pedidos”. Os modelos de cozinha, bar,
pizzaria, confeitaria e simples criam regras para receber itens em produção,
mover itens em preparo/prontos conforme o status e um SLA de preparo
vinculado ao quadro (alerta em dois terços do tempo configurado). O SLA só
mostra urgência; o tempo decorrido nunca conclui um item.
O modelo de cozinha inclui a coluna “Cancelados”: itens enviados à produção
que forem cancelados no pedido ou individualmente passam para ela, com o
motivo. Cancelar exige o fluxo do pedido; arrastar um card para a coluna é
recusado com 409. Nos demais modelos, cancelados continuam ocultos.
`GET /kitchen/items/?station=<id>` avalia as regras e devolve
`kds_position`/`kds_entered_at`. A posição é persistida em `KdsItemPosition`
por item + estação, portanto mover o mesmo item em um quadro não altera sua
coluna em outro. `POST /kitchen/items/{id}/move/` mantém o campo legado
`OrderItem.kds_column` por compatibilidade.

## 8. Celery

Configurado (`config/celery.py`), com Redis como broker/result backend em produção e `CELERY_TASK_ALWAYS_EAGER=True` em dev/test. Importações, emissão fiscal, sincronização e operações pesadas em lote usam workers. `apps/bulk_jobs` persiste o lote antes de entregá-lo ao Celery: zerar comandas, cancelar/excluir pedidos, reenviar NFC-e, conciliar NF-e de entrada na SEFAZ e importar XML/ZIP respondem `202` imediatamente, processam cada registro em segundo plano e avisam o solicitante pelo sino. O arquivo da importação fica em storage durável até o worker consumi-lo e é apagado ao terminar. O beat reentrega jobs que ficaram na fila quando o Redis estava indisponível e recupera um worker interrompido; a identificação da task impede dois workers de executarem o mesmo lote ao mesmo tempo.

## 9. Superfície da API

Tudo sob `/api/v1/...` (sem outra versão hoje). Pontos notáveis:

- `GET /health/` — healthcheck (usado pelo Docker healthcheck e pelo proxy reverso externo).
- `GET /` — índice JSON com links (health/swagger/login).
- `GET /api/schema/` e `/api/schema/swagger-ui/` — OpenAPI via `drf-spectacular`.
- `/admin/` — Django Admin (Unfold), com `/admin/login/` cobrindo o fluxo de primeiro acesso.
- Todo o resto é `router.urls` (DRF `DefaultRouter`) — um ViewSet por recurso, RESTful padrão (list/retrieve/create/update/partial_update/destroy) mais actions customizadas onde necessário (ex.: `orders/send-to-kitchen`, `cash-register/open`, `cash-register/close`).

Relatórios (`apps/reports`): `SalesReportView` e derivadas por seção. Cada resposta JSON traz `options` com os cadastros necessários aos filtros daquela seção (restaurantes e, quando aplicável, categorias, setores ou caixas); assim a tela abre com uma chamada. A seção `orders` (`/reports/orders/`) traz, além dos agregados, o detalhe dos cancelamentos (`apps/reports/order_cancellations.py`): `cancelled_orders` (quem cancelou, quem liberou, `cancel_authorization` = própria/senha do caixa/usuário autorizado/dentro da carência, motivo, valor, minutos aberto), `voided_items` (desistência × cortesia, antes/depois da cozinha), `cancelled_by_user`, `cancelled_by_hour`, `cancelled_by_authorization`, KPIs e CSV. Esses dados vêm das colunas `Order.cancelled_at/cancelled_by/cancel_authorized_by/cancel_authorization` e `OrderItem.voided_at/voided_by`, preenchidas em `cancel_order`/`void_order_item`/`comp_order_item` e retroalimentadas do `AuditLog` pela migração `orders.0008`. O caixa tem relatório próprio em `/reports/cash-movements/` (`apps/reports/cash_movements.py`: gaveta do período, por tipo/caixa/operador/dia, sessões, movimentos, CSV) e o histórico `/cash-movements/` (somente leitura, filtros por período/caixa/sessão/operador/tipo/status, `export=csv`). `GET /cash-register/{id}/statement/` monta o extrato auditável de uma sessão com movimentos, recebimentos, pedidos e itens vinculados, usado pelo detalhamento, impressão e exportação da retaguarda. O escopo dos relatórios é conta + restaurante; a filial não filtra (pedido nasce com `branch=None`).

O histórico `GET /commands/{id}/history/` mantém `page`/`page_size` para clientes paginados e aceita `all=1` para a tela que precisa montar a tabela inteira. Nesse modo, uma resposta devolve o resumo da comanda e todos os eventos, sem o cliente repetir a mesma consulta para cada página.

`GET /reports/overview/` é o placar operacional da Visão Geral. `vendas` e `comandas` sempre vêm, inclusive zerados; os blocos auxiliares vazios são omitidos. Em comandas, `em_uso` é o estado atual e `pagas` usa `Order.closed_at`: uma conta aberta ontem e paga hoje entra no movimento de hoje. A resposta inclui também comandas usadas, itens lançados, perdas e tempo médio, além de formas de pagamento, caixas e estoque quando houver dados.

**Venda inteira (`POST /orders/submit/`, `apps/orders/venda_inteira.py`)**: pedido, itens, comandas, produção (`kitchen`), fechamento (`close`: taxa, desconto, CPF/CNPJ, cupom) e recebimentos (`payments`) num corpo, numa transação — entra inteiro ou não entra. Tudo é identificado pelo UUID que o PDV deu (pedido, linha, recebimento): o reenvio acrescenta só o que é novo e devolve a mesma venda. O item que nasce de uma anotação tem UUID calculado (`id_do_item_da_anotacao`: pedido + anotação), igual na loja e na nuvem. `simular: true` faz tudo e desfaz no fim (o total oficial para a tela de pagamento, sem gravar). `expected_total` (o total que o caixa mostrou) é conferido antes dos recebimentos: diferente — parte da comanda foi cobrada em outra conta entre simular e concluir —, a venda é recusada (409) sem gravar. `command_items` limita a cobrança às anotações que o caixa viu. Pedido já pago que recebe um recebimento de UUID novo (a venda reenviada à outra ponta depois de o pedido chegar pela sincronização) responde a venda e guarda o recebimento no histórico. Conflito de estado é 409; entrada errada, 400. As recusas que têm para onde ir saem estruturadas (`orders/conflitos.py`, `ConflitoComDestino`): `comanda_em_outra_conta`, `comanda_ja_cobrada`, `pedido_ja_pago` (agora 409, era 400) e `total_mudou`, com `order_id`/`sequence` (e `cobradas_em` no total) dentro de `error` — o PDV abre a conta certa.

Configuração operacional do restaurante (`Restaurant`): `max_commands_per_table` (padrão 4, 0 = sem limite; garantido em `link-table`, `create-with-item` e `transfer-commands` via `assert_table_accepts_commands`, 409 `limit_reached`) e `cancellation_grace_seconds` (padrão 0; com valor, `send_order_to_kitchen` agenda a rodada com `dispatch_at = agora + carência`, itens ficam `queued` e `order_within_cancellation_grace` dispensa a senha no `/cancel/`; comanda já impressa no terminal (`offline_printed`) ignora a carência). `allow_change_on_non_cash` (padrão ligado) decide se cartão, PIX e voucher podem receber acima do restante e devolver troco; desligado, só o dinheiro dá troco e `register_payment` recusa o excedente com 400 (`apps/payments/troco.py`). O PDV desktop, o PDV web e o app do garçom conferem a mesma regra antes de enviar, e o campo sincroniza com o restaurante. A sessão de caixa (`CashRegisterSerializer`) expõe `movements` (só o que passa pela gaveta: dinheiro, troco, sangria, suprimento) e `sales` (todo recebimento da sessão, em qualquer forma, ligado pelo `metadata.cash_register` gravado em `register_payment`). Os comprovantes são montados por `apps/printers/cash_documents.py` no endpoint `/cash-register/{id}/print-document/`; o fechamento discrimina dinheiro, crédito, débito, PIX e voucher, e `opening_divergence` documenta a autorização da divergência de abertura com justificativa e assinatura.

O cadastro do restaurante também guarda os tempos compartilhados da Balança
Rápida: `quick_scale_command_timeout_seconds` (10–600 s, padrão 45) e
`quick_scale_stability_seconds` (1–30 s, padrão 3). A API envia esses campos ao
PDV e a sincronização cloud-to-local os entrega aos terminais da loja.

Duas chaves de impressão no cadastro do restaurante, também sincronizadas:
`auto_print_receipt` (padrão ligado) decide se o PDV imprime o recibo sozinho
ao concluir a venda — o botão "Imprimir recibo" e a NFC-e não dependem dela —
e `print_cancellation_receipt` (padrão desligado) faz o `POST /orders/{id}/cancel/`
gerar o comprovante do pedido cancelado (`apps/printers/cancellation_receipt.py`,
`PrintJob.TYPE_ORDER_CANCEL`) e devolvê-lo em `cancellation_print` para o
terminal imprimir — quando o terminal avisa que imprime (`print_on_terminal`,
mandado pelo PDV desktop). Sem esse aviso (painel web, app), o comprovante vai
para a fila automática do agente da loja (`manual_only=False`) e não volta na
resposta. Pedido vazio descartado nunca gera comprovante, e a falta de
impressora não derruba o cancelamento: vem em `cancellation_print_error`. O
recibo que o próprio servidor imprime no pagamento sem terminal identificado
(`print_sale_documents`) também obedece a `auto_print_receipt`; o DANFE não.
PDV desktop e app mandam `X-Terminal-Id` também quando desviam para a nuvem. O
mesmo comprovante é reimpresso por `POST /orders/{id}/print/` com
`job_type=order_cancellation`, com a chave ligada ou não.

`nfce_emission_mode` (padrão `always`, sincronizado; regras em
`apps/restaurants/emissao_da_nota.py`) diz QUANDO a NFC-e sai:

| Modo | No pagamento (`issue_invoice_for_paid_order`) | No PDV |
| --- | --- | --- |
| `always` — Sempre emitir | emite (comportamento antigo) | pergunta só se `ask_print_danfe` |
| `on_print` — Emitir ao confirmar a impressão | NÃO emite | pergunta sempre; o "Imprimir" chama `/invoices/emit/` |
| `never` — Nunca emitir | NÃO emite | não pergunta nem emite |

O modo vale só para o caminho AUTOMÁTICO (sinal `order_fully_paid` e a varredura
`emitir_pagos_sem_nota`, que filtra `restaurant__nfce_emission_mode=always` para os
pedidos sem nota de propósito não ocuparem as vagas dela). `/invoices/emit/`
emite em qualquer modo: é a chamada do "Imprimir" e do botão "Emitir NFC-e" do
pedido. O serializer do restaurante força `ask_print_danfe=True` no `on_print`: é a
pergunta que emite. Vendas que não passam por pergunta nenhuma (app do garçom,
integrações) ficam SEM nota nos modos `on_print` e `never` — emita pelo pedido
ou em lote. A venda nasce paga igual em qualquer modo: a nota nunca é condição
para o pedido existir.

**Emissão em lote** (`apps/invoices/emissao_em_lote.py`): `POST
/orders/bulk-emit-invoice/ {ids}` (1 a 100 pedidos) só enfileira um `BulkJob`
`invoice_emit` — a requisição confere os pedidos visíveis numa consulta e
responde 202; a SEFAZ roda no worker e o resultado chega pelo sino. Por pedido:
não pago = falha; nota `pending`/`issued` = pulado (`skipped_issued`, nunca uma
segunda nota); nota cancelada = falha; nota com `error`/`draft` é emitida de
novo (mesmo número, `numero_desta_emissao`); sem configuração fiscal = falha
com o motivo. Vale em qualquer modo de emissão. A nota sai marcada com
`terminal_prints`: a autorização que chega depois não solta DANFE sozinho na
impressora da loja — venda antiga se imprime pelo pedido. O filtro
`?sem_nfce=true` da lista de pedidos traz os pagos sem nota válida (nenhuma, ou
em `error`/`draft`).

`ask_print_danfe` (padrão desligado, sincronizado): ligado, o PDV desktop e o PDV web
PERGUNTAM "Imprimir a NFC-e?" ao concluir a venda (ENTER imprime; ESC, Cancelar ou
clique fora cancelam). No modo `always` a nota é emitida sempre — a chave decide só
o papel; no `on_print` a resposta decide também a emissão. No
desktop a pergunta sai JUNTO com a venda, antes da emissão, e a resposta fica
gravada por pedido no terminal; no web, só para nota autorizada ou a caminho
(`processing`/`awaiting_transmission`). A resposta "Imprimir" dada antes da
autorização fica guardada e o DANFE sai quando a SEFAZ autorizar. O servidor não muda: a venda de
terminal já não gera DANFE automático (`terminal_prints`), e a sem terminal não
tem a quem perguntar e segue imprimindo sozinha.

`GET /api/v1/reports/coupons/` (`apps/reports/coupons.py`) é o relatório por
cupom: usos, `discount` (soma dos resgates), `net` (o que os pedidos cobraram) e
`gross` (`net + discount`, somando valores já arredondados), mais `totals`.
Só pedido pago entra. `?coupon=<id>` devolve cada uso com o CPF mascarado;
`export=csv` exporta. Período e escopo seguem os outros relatórios.

`GET /api/v1/reports/product-costs/` (`apps/reports/product_costs.py`): custo × venda por produto no período (pedidos pagos, sem cancelado/cortesia). O custo vem da **baixa de estoque da venda** (`StockMovement.total_cost` ligado ao item, com sinal; o estorno já se anula) — o custo da época. Sem baixa, usa o do cadastro (`current_average_cost`, senão `estimated_cost`) e a linha diz `cost_source: "cadastro"`. CSV com `export=csv`.

`GET /api/v1/reports/commands/` (`comandas_relatorio.py`): o relatório de comandas. `now` e `open_commands` são o salão NESTE instante, com a mesma regra de "em uso" da grade do PDV (`command_listing.anotar_estado`) — em uso, livres, valor e itens a receber, e `in_open_bill` (consumo já levado a uma conta que ninguém pagou, o caso que trava o próximo cliente); a lista vem da aberta há mais tempo. `period` e `by_command` seguem o filtro de datas (`comandas_periodo.py`): pagas e ticket médio (a mesma conta de `comandas_nas_vendas.py`), usadas (cartão com lançamento no período), itens lançados, perda (anotação encerrada como `cancelado` por conta cancelada), itens por comanda paga e o tempo médio do primeiro lançamento ao pagamento; `by_command` diz quantas vezes cada número foi pago. `export=csv` exporta as comandas em uso. As listas dos relatórios vão INTEIRAS até 1.000 linhas (`page_size`): a tabela da retaguarda ordena e pagina no navegador, e com 10 linhas ela ordenava só essas.

**Ordenação das listas** (`apps/core/ordenacao.py`, no lugar do `OrderingFilter` em `DEFAULT_FILTER_BACKENDS`): além dos `ordering_fields` da view, aceita a coluna que o serializer MOSTRA e que tem campo no banco (`customer_name` com `source="customer.name"` ordena por `customer__name`; chave estrangeira ordena pelo nome do registro). Coluna calculada só ordena se a view disser o caminho em `ordenacao_das_colunas`; campo fora do serializer (a senha) nunca. O `pk` entra como desempate, senão uma ordenação com empate repetia/pulava linhas entre páginas. A resposta paginada traz `orderable` (as colunas que o servidor sabe ordenar), que a tabela usa para não oferecer ordenação que não ordenaria nada.

Comandas nas vendas (`comandas_nas_vendas.py`, dentro de `/reports/sales/`): `commands_count` conta as comandas dos pedidos pagos — par (pedido, `OrderItem.command`) distinto, mais o pedido antigo que só tem `Order.command` —, então 100 pedidos podem ser 150 comandas na conta agrupada. `commands_average_ticket` = `commands_total` (soma só dos pedidos que tiveram comanda; o balcão fica fora) ÷ `commands_count`.

Mapa de calor (`mapa_de_calor.py`, chave `heatmap` só na seção `sales`): linhas × 24 horas pela hora em que o item ENTROU — comanda pelo `CommandItem.launched_at` (anotação, conta mesmo antes de paga), balcão pelo `OrderItem.launched_at` de pedido pago sem comanda (pago em qualquer data; o período é o do item). Cancelado e cortesia fora. Mostra sempre a semana atual, domingo a sábado (`start`/`end`), qualquer que seja o período do relatório; dia que ainda não chegou vem vazio. Cada célula traz `command_items/command_total/counter_items/counter_total`.

Relatório do garçom (`waiter_sales.py`): só item **lançado** — que saiu para a produção (`queued`/`sent`/`preparing`/`ready`/`delivered`) ou veio de anotação de comanda (`command_item`). Pendente que nunca foi lançado não conta.

Estoque: `/stock/positions/` aceita `supplier`, `category` (categoria dos produtos que consomem o insumo — venda direta ou ficha técnica) e `export=csv`, e traz `code` (código do produto vendido direto) e `supplier_name`. `POST /stock/movements/bulk-adjust/` (`apps/stock/services/bulk_adjustment.py`) aplica produtos e insumos no mesmo lote de ajustes (`mode`: `in`, `out` ou `set` = novo saldo). Cada item informa exatamente um `product` ou `ingredient`. O motivo é obrigatório; a transação trava os itens em ordem e relê o saldo depois da trava. Cada linha vira um movimento `INVENTORY_ADJUSTMENT_±` com o motivo, o operador e `AuditLog`.

Notas de entrada: EAN da nota igual ao `ean`/`gtin` de UM produto vincula sozinho (antes 0,95, abaixo do corte de 1,0); `SEM GTIN` e códigos inválidos não casam. O casamento roda em `tenant_context` da conta — na importação em segundo plano ninguém abria o contexto e nada era achado. O vínculo manual grava o EAN no produto que não tem nenhum (sem sobrescrever e sem colidir com o `ean` único da conta). A importação acha o fornecedor (`stock.Supplier`) pelo CNPJ/CPF do emitente (só dígitos) ou o cria com razão social, fantasia, IE, telefone e endereço (`apps/inbound_nfe/services/suppliers.py`); existente só ganha os campos vazios.

**Manifestação e XML da nota de entrada.** Três caminhos levam ao XML completo e os três terminam em `services/aplicar_xml.py`: ciência (`POST /inbound-nfe/{id}/register-science/`, 210210, 10 dias), confirmação (`POST /inbound-nfe/{id}/manifest/`, 210200, 90 dias) e importação de XML/ZIP. Ex.: nota de 14 dias → a ciência responde 409 `science_deadline_expired` (a SEFAZ devolveria 596) e a tela oferece confirmar ou importar. Regras:

- Confirmar exige `stock.manage` e `goods_received: true`; nunca é automático. `event` aceita `confirm`, `unknown` e `not_performed` (este com `reason` de 15 a 255 letras).
- Lote `128` não é sucesso: vale o cStat do EVENTO. `135` registra; `136` registra e espera o vínculo antes de pedir o XML; `656` suspende as consultas daquele CNPJ por 1 h.
- O prazo conta do `dhRecbto`. Só com a emissão, `deadlines.estimated` vem `true` e o prazo não bloqueia o envio.
- Passados 90 dias sem manifestação, a situação é `confirmed_by_deadline`: uma classificação, sem protocolo.
- Cada evento conclusivo aceita 2 registros, e a correção vai até 30 dias do primeiro. Corrigir nota que já deu entrada abre uma pendência (`NFeIssue`); não estorna estoque.
- A importação confere destinatário, chave, modelo 55, ambiente, protocolo e assinatura (a cadeia ICP-Brasil não é validada), completa o resumo de mesma chave e não manifesta nada. O mesmo XML não reabre nota já recebida.
- O fator de conversão aprendido vale por CNPJ + código + unidade comercial: "CX" não reaproveita o fator de "UN".
- `GET/PUT /inbound-nfe/settings/` guarda as opções da unidade (`InboundNFeSettings`): ciência automática (desligada por padrão) e a antecedência dos avisos, que saem às 9h.
- As duplicatas do XML aparecem em `fiscal_details.installments`; não há contas a pagar.

TLS da SEFAZ nacional (`apps/inbound_nfe/services/tls_da_sefaz.py`): desde 2026
`www.nfe.fazenda.gov.br`/`hom.nfe.fazenda.gov.br` (RecepcaoEvento, a manifestação)
usam Let's Encrypt na cadeia "Gen Y" (YR2 → ISRG Root YR), que o `certifi` ainda não
tem — toda manifestação falhava com `CERTIFICATE_VERIFY_FAILED unable to get local
issuer certificate`, com o A1 da loja válido. As chamadas à SEFAZ AN
(`manifestation.py`, `sefaz_client.py`) passam `verify=ca_da_sefaz()`: o `certifi`
mais a "Root YR assinada pela ISRG Root X1" (`apps/inbound_nfe/certs/`), publicada
pela Let's Encrypt — a cadeia fecha na X1, que já é confiada; nenhuma raiz nova. Nunca
resolva com `verify=False`: o A1 da loja iria para qualquer servidor que se passasse
pela SEFAZ.

A consulta de situação por UF (`status_query.py`) também passa `verify=ca_da_sefaz()`.
As SEFAZ estaduais (SP, GO, MS, MT, AM, BA, PR, RS, SVRS) usam certificado ICP-Brasil, que
fecha na "Autoridade Certificadora Raiz Brasileira v10" do ITI — fora do `certifi`, e
por isso o código andava com `verify=False`. O pacote traz as raízes ICP-Brasil v5, v10,
v11 e v12 (`certs/icp-brasil-raiz-*.pem`, de acraiz.icpbrasil.gov.br), valendo só para
as chamadas à SEFAZ. A impressão digital da v10 está fixada no teste. Testando sem o A1,
GO, MT, AM, PR e MG devolvem um alerta TLS do próprio servidor ("bad certificate",
"handshake failure"): é a SEFAZ pedindo o certificado do cliente, não falha de
verificação nossa. As URLs de PR (`nfe.sefa.pr.gov.br`) e RS (`nfe.sefazrs.rs.gov.br`)
estavam com domínio inexistente e foram corrigidas.

`POST /api/v1/imports/` (`apps/imports`): importação de planilha em segundo plano. Recebe `{endpoint, key, rows}`, responde 202 e o Celery processa cada linha pela **mesma view** da tela (`APIRequestFactory` autenticada como quem pediu: validação, permissões e restaurante de `X-Restaurant-ID` iguais). Atualiza pela chave (sem diferenciar maiúsculas) e cria o resto; erro numa linha não para as outras; o resultado vai pelo sino (`notify`). `GET /imports/{id}/` mostra o andamento só a quem pediu. `ImportJob` não sincroniza (`decisions.py`): o que ele grava sincroniza pelos próprios models.

- `POST /api/v1/orders/{id}/checkout/` grava desconto, taxa, CPF e cupom e recalcula o total **sem avançar o pedido** (`close_order(marcar_aguardando=False)`); quem avança é o primeiro recebimento, e cancelar o último devolve o pedido a `open`. O `/close/` segue marcando `awaiting_payment` para o PDV desktop e o app. Ver `docs/FLUXO_PAGAMENTO_EMISSAO_FISCAL.md` §2.
- `POST /api/v1/commands/bulk-reset/` recebe todo o lote em uma requisição, responde `202` e o worker zera as comandas sem apagar histórico (`apps/restaurants/command_reset.py`); `GET /api/v1/commands/{id}/history/` devolve a linha do tempo do cartão (`command_history.py`). O mesmo contrato assíncrono vale para `orders/bulk-cancel/`, `orders/bulk-delete/`, `invoices/bulk-resend/`, `orders/bulk-emit-invoice/`, `inbound-nfe/reconcile-status/` e `inbound-nfe/upload-xml/`. Ver `docs/CONTA_AGRUPADA_COMANDAS.md`.
- `POST /api/v1/orders/submit/` materializa a venda completa em uma transação: pedido, todos os itens e comandas. A retaguarda usa essa porta para não fazer uma requisição por item. A transferência de todas as comandas entre mesas e as ações coletivas de patrimônio também usam `bulk_update`/`bulk_create` com os sinais de sincronização preservados.
- `Restaurant.cash_closing_tolerance` (padrão R$ 0,50, 0–100, espelhada na filial): diferença de gaveta até a margem, em falta ou sobra, fecha o caixa sem aprovação; acima, `pending_manager_approval`. Esperado, contado e diferença ficam gravados como são.
- `POST /api/v1/cash-register/{id}/force-release/` é a recuperação administrativa de uma sessão presa a uma máquina indisponível. Somente o administrador da conta pode usá-la e a justificativa é obrigatória. A sessão e os lançamentos ainda pendentes são cancelados, o caixa fica livre e o evento é auditado; nenhum valor de conferência da gaveta é inventado.
- `GET/PATCH /api/v1/integrations/cosmos/config/` configura a Cosmos da conta (somente administrador); `GET /api/v1/fiscal/profiles/cosmos-status/` e `cosmos-suggest/?query=...` sustentam o preenchimento assistido dos perfis fiscais sem gravar automaticamente.
- `/api/v1/stock/suppliers/` mantém os fornecedores da conta. O insumo pode apontar para um fornecedor padrão e cada linha da entrada registra o fornecedor efetivamente usado.
- `POST /api/v1/menu/ingredients/bulk/` recebe `{ "items": [...] }` e cria até 100 insumos atomicamente. Unidade e fornecedor padrão do insumo também são aplicados pelo backend quando a linha de entrada os omite.

## 10. Configuração / variáveis de ambiente

Documentadas na íntegra em `.env.example` (produção — é o que `docker-compose.yml` lê via `.env`), na raiz do monorepo. Os grupos principais:

- **Django core**: `DJANGO_SECRET_KEY`, `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS`, `DJANGO_CORS_ALLOWED_ORIGINS`, `DJANGO_CSRF_TRUSTED_ORIGINS`, `DJANGO_FIRST_ACCESS_TOKEN`.
- **CORS entre subdomínios**: a allowlist de cabeçalhos inclui `X-Restaurant-ID`, `X-Terminal-ID`, `X-Terminal-Name` e `X-Auth-Scope`; sem eles, o navegador bloqueia o preflight antes de a requisição chegar à API.
- **Cookies/TLS**: `DJANGO_SECURE_SSL_REDIRECT`, `DJANGO_AUTH_COOKIE_SECURE`, `DJANGO_AUTH_COOKIE_SAMESITE`, `DJANGO_AUTH_COOKIE_DOMAIN`. Com painel e API em subdomínios distintos, `DJANGO_AUTH_COOKIE_DOMAIN` precisa ser o domínio-pai (`.seu-dominio.com`); um valor que não cubra o host da API faz o navegador descartar os cookies (login 200, depois 401 em tudo e 400 no refresh).
- **Banco**: `USE_SQLITE_DATABASE`, `SQLITE_DB_NAME`, `SQLITE_LOCK_TIMEOUT`, `POSTGRES_DB/USER/PASSWORD/HOST/PORT`, `POSTGRES_POOL` (padrão ligado) com `POSTGRES_POOL_MIN/MAX/TIMEOUT` — pool nativo Django 5.1 + psycopg 3, obrigatório sob ASGI: sem ele a conexão persistente vaza por thread e o Postgres estoura `max_connections` (achado do teste de carga em modo produção). `POSTGRES_CONN_MAX_AGE` só vale com o pool desligado.
- **Redis/Celery**: `REDIS_URL`, `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`, `CELERY_CONCURRENCY`.
- **Gunicorn** (opcional): `GUNICORN_WORKERS/TIMEOUT/MAX_REQUESTS/LOG_LEVEL`.
- **Throttling DRF** (opcional, tem defaults sensatos): `THROTTLE_RATE_{ANON,USER,LOGIN,TOKEN_REFRESH,PASSWORD_RESET,DEVICE_POLL,CASH_APPROVAL}`.
- **Imagens de cadastro** (opcional): `IMAGE_UPLOAD_MAX_BYTES` limita logos e fotos enviados nos formulários (8 MB por padrão).
- **Storage de objetos** (opcional): `AWS_STORAGE_BUCKET_NAME`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_S3_ENDPOINT_URL` (R2), `AWS_S3_REGION_NAME`, `AWS_S3_CUSTOM_DOMAIN`. Sem bucket, os uploads seguem em `MEDIA_ROOT`; com bucket, **todo** upload passa a ir para R2/S3.
- **Sentry** (opcional): `SENTRY_DSN`, `SENTRY_ENVIRONMENT`, `SENTRY_TRACES_SAMPLE_RATE`, `SENTRY_SEND_PII`. Sem `SENTRY_DSN` em produção, o boot grava um `logger.warning` avisando que não há error tracking ativo (não falha o boot).
- **E-mail transacional**: `DJANGO_EMAIL_*`, `DEFAULT_FROM_EMAIL`, `PASSWORD_RESET_TIMEOUT_MINUTES`.

`SECRET_KEY` fraca ou `POSTGRES_PASSWORD` com valor default fazem o boot de produção falhar com `ImproperlyConfigured` (`config/settings/production.py`) — não tem como subir produção com esses defaults por engano.

## 11. Produção

### O que roda (`docker-compose.yml`)

```
postgres          — Postgres 16, sem porta exposta ao host, healthcheck
redis             — cache + Channels layer + broker/result Celery
backend           — gunicorn + UvicornWorker (ASGI), roda migrate + collectstatic no start
celery_worker     — processa tasks (hoje, infraestrutura pronta sem jobs definidos)
celery_beat       — agendador Celery
frontend          — SPA (Vue) já embutido na imagem, servido em HTTP puro pelo `serve`
nginx             — portas 80/443 atrás da Cloudflare: api.starchef.com.br → backend, app.starchef.com.br → frontend
```

`backend`, `celery_worker`, `celery_beat` e `frontend` usam as imagens publicadas em `ghcr.io/<owner>/starchef-{backend,frontend}` (ver [§12](#12-cicd)), sempre fixas em `:latest` (a última tag de release publicada) — nada é buildado no host. Subir:

```
docker compose pull
docker compose up -d
```

Todos os serviços têm `mem_limit`/`cpus` (evita um vazamento em qualquer container derrubar o host inteiro) e log rotation (`json-file`, 10 MB × 5 arquivos). O backend roda com usuário não-root (uid 1000). `backend` e `frontend` publicam porta em HTTP puro, só em loopback por padrão (`BACKEND_PORT`/`FRONTEND_PORT`, `BACKEND_BIND`/`FRONTEND_BIND` no `.env.example`) — o tráfego público entra pelo `nginx`.

### Fluxo de request em produção

TLS e rate limiting por IP ficam no serviço `nginx`, atrás da Cloudflare em SSL "Full (strict)" — configuração e instalação em [`nginx/`](../nginx/README.md), copiada para `/opt/nginx` no servidor. O fluxo:

1. Cliente (browser ou app Flutter) → Cloudflare → `nginx` (Origin Certificate, rate limiting mais restrito em `/auth/{login,refresh,password-reset}` e `/admin/login/`).
2. `app.starchef.com.br` vai pro `frontend` (SPA via `serve`); `api.starchef.com.br` — `/api/`, `/ws/`, `/health/`, `/admin/`, `/static/`, `/media/` — pro `backend` (gunicorn). São hosts diferentes do mesmo site: os cookies `SameSite=Lax` valem, e o CORS/CSRF liberam `https://app.starchef.com.br`.
3. `backend` roda Django em ASGI (`config.asgi:application`) via `UvicornWorker` — necessário porque HTTP e WebSocket (Channels) precisam do mesmo processo.
4. Estáticos do Django (admin/DRF) são servidos pelo próprio app via WhiteNoise; mídia (uploads) é servida por um `re_path` de fallback em `config/urls.py` — nenhum dos dois depende de volume compartilhado com outro serviço.

**Limite de confiança:** o backend confia em `X-Forwarded-Proto`/`X-Forwarded-For`/`Host` de quem se conectar nele (`SECURE_PROXY_SSL_HEADER`, `real_ip` de auditoria/throttle). Por isso a porta do backend só é publicada em loopback, e o tráfego de fora entra pelo `nginx`.

### Segurança em produção

HSTS (30 dias + subdomínios + preload), `SECURE_SSL_REDIRECT`, cookies `Secure`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Content-Security-Policy` — `nosniff` e `X-Frame-Options` vêm do `nginx` (`nginx/nginx.conf`). A CSP ainda NÃO está ligada: o painel chama ViaCEP, Cosmos, Google Fonts e o S3/R2, e uma CSP precisa listar cada um (ver `nginx/README.md`). Rate limiting em duas camadas: IP no `nginx` + DRF throttle por usuário/rota.

### Backup

Não roda mais como serviço do compose (produção ficou restrita a `postgres`/`redis`/`backend`/`frontend` + Celery). `infra/scripts/backup_postgres.sh` continua no repo pra quem quiser rodar `pg_dump` diário via cron do host ou reintroduzir como serviço — só não está mais ligado por padrão.

## 12. CI/CD

`.github/workflows/backend.yml` roda o job `test` em push/PR que tocam `backend/**`:

```
ruff check .
manage.py makemigrations --check --dry-run     (settings=test, SQLite)
pytest --cov=apps --cov-report=term-missing
```

O `ruff` está configurado (`backend/pyproject.toml`) só com a regra `F` (pyflakes — bugs reais: import/variável não usada, nome indefinido) por enquanto; `E501`/`I001` (linha longa/ordem de import) ficam de fora até uma passada dedicada de formatação, pra não gerar um diff gigante fora de contexto.

**Imagem de produção**: depois do `test` passar, o job `build-and-push-image` builda `backend/` (`REQUIREMENTS=production`) e publica em `ghcr.io/<owner>/starchef-backend`. Roda **só em tag `vX.Y.Z`** (ver [`FLUTTER_DESKTOP.md`§12](FLUTTER_DESKTOP.md#12-build-e-release) pra o fluxo completo de release) — nunca em PR nem em commit direto na `main`, pra backend/frontend/flutter saírem sempre com a mesma versão sem duplicar build a cada push. Sai `sha-<curto>` + `X.Y.Z` + `X.Y` + `latest`. Sem secrets no build — settings de produção são lidos em runtime via `.env`.

**Limpeza do GHCR**: o job `cleanup-old-images` roda depois e poda versões por idade (`dataaxiom/ghcr-cleanup-action`, `older-than: 1 year`) — qualquer versão (com tag ou não) com mais de 1 ano é apagada, exceto a que estiver marcada `latest` no momento (protegida sempre, não importa a idade).

## 13. Testes

188 testes hoje (`pytest -q`), ~72% de cobertura de linha (`--cov=apps`). Todas as 17 apps de domínio têm ao menos smoke tests (GET nos endpoints principais, autenticado, checando que a rota responde e não estoura 500) — 8 apps têm suítes mais profundas cobrindo regra de negócio (`accounts`, `customers`, `kitchen`, `menu`, `orders`, `payments`, `restaurants`, `sla`). `backend/conftest.py` centraliza as fixtures multi-tenant (`account`, `restaurant`, `branch`, `api_client` autenticado como gerente, `admin_client` autenticado como admin do tenant).

## 14. Admin (Django Admin + Unfold)

`django-unfold` dá uma UI mais moderna ao admin padrão do Django. Customização central em `apps/core/admin_mixins.py` — `TenantAdminMixin` filtra automaticamente queryset e FKs por tenant (superusuário escolhe a conta via `X-Account-ID`, os demais ficam presos à própria `profile.account`), preenche `account` ao salvar, ignora registros soft-deleted, e tem variantes para inlines (`TenantTabularInline`). Praticamente todos os apps de domínio têm `admin.py` customizado nesse padrão.

## 15. Referências

- [`ARCHITECTURE.md`](ARCHITECTURE.md) — visão macro de camadas (mais antiga; este documento é a fonte mais completa/atual).
- [`GAP_ANALYSIS.md`](GAP_ANALYSIS.md) — o que falta de **feature de negócio** (fiscal real, delivery, CRM etc.) — não confundir com prontidão técnica.
- [`FRONTEND.md`](FRONTEND.md) — como o SPA Vue consome esta API.
- [`FLUTTER_DESKTOP.md`](FLUTTER_DESKTOP.md) — como o PDV desktop consome esta API offline-first, e como o agente local se conecta às filas de impressão/balança descritas aqui.

---

## Ambiente e armazenamento de mídia

### Acervo de imagens dos cadastros

`apps/images` centraliza os arquivos enviados para restaurante e cardápio. O
model `Image` guarda arquivo, nome original, MIME detectado, dimensões, tamanho,
SHA-256 e texto alternativo; `ProductImage` mantém a ordem da galeria. JPG,
JPEG e PNG são aceitos, o conteúdo real é conferido pelo Pillow e SVG é
recusado. Todos os vínculos são restritos à mesma conta.

Os serializers aceitam multipart pelos campos `logo_upload` (restaurante e
categoria), `logo_p_upload`, `photo_uploads` e `photo_remove_ids` (produto). A resposta expõe
`logo_url`, `logo_p`, `logo_p_id` e `photo_list`. A variação recebe
`logo_image`, que só pode apontar para uma imagem presente em `photo_list` do
produto. A variação sem vínculo fica sem imagem; ela não herda a principal do
produto. Remover uma foto também limpa seu uso em variações e, se ela era a
principal, promove a primeira foto restante. Os campos antigos `Restaurant.logo` e `Product.image` continuam como
fallback de leitura e a migration importa os arquivos já cadastrados.

### Uma variável define o ambiente

`DJANGO_ENV` é a única necessária. Ela escolhe o módulo de settings, liga/desliga
o `DEBUG`, decide o banco (SQLite em desenvolvimento, Postgres em produção) e o
`Secure` dos cookies. `DJANGO_DEBUG` e `DJANGO_SETTINGS_MODULE` não precisam mais
ser mantidos em sincronia — manter três variáveis dizendo a mesma coisa era a
origem de um bug silencioso: ambiente "de desenvolvimento" com `DJANGO_DEBUG=False`
ligava cookies `Secure` e o login parava de funcionar em HTTP, sem mensagem.

Valores aceitos: `development`/`dev`/`local` e `production`/`prod`/`staging`. Um
nome desconhecido é tratado como **produção** — errar para o lado seguro.

Precedência (`backend/config/env.py`):

1. `DJANGO_SETTINGS_MODULE` **exportado no processo** (docker-compose, CI, `--settings`);
2. `DJANGO_ENV` — no processo, depois no `.env`;
3. `DJANGO_DEBUG` — idem, só por compatibilidade;
4. nada informado: desenvolvimento.

O que está exportado no processo vence o arquivo `.env` por inteiro: um `.env`
esquecido não derruba uma variável que o deploy definiu de propósito.

### SQLite não trava mais com dois terminais vendendo

O SQLite na configuração padrão do Django devolvia `500 database is locked`
assim que dois clientes escreviam ao mesmo tempo — e no StarChef isso é rotina:
o PDV, a janela da Balança Rápida e o painel batem no mesmo processo. O teste de
carga ([`TESTE_CARGA.md`](TESTE_CARGA.md)) transformava isso em milhares de 5xx
que escondiam os defeitos de verdade.

`build_database_settings` agora abre o SQLite assim:

| Ajuste | Por que |
| --- | --- |
| `PRAGMA journal_mode=WAL` | leitor deixa de bloquear escritor. No modo padrão (rollback journal), qualquer `SELECT` em andamento derruba um `INSERT` concorrente na hora |
| `transaction_mode="IMMEDIATE"` | pega o lock de escrita ao **abrir** a transação. Em `DEFERRED` (padrão), uma transação que lê e depois escreve tenta se promover a escritora no meio — e essa promoção falha imediatamente, **sem respeitar o `timeout`**. É a causa mais comum de "database is locked" em Django, e o motivo de a opção existir desde o 5.1 |
| `timeout` (`SQLITE_LOCK_TIMEOUT`, padrão 30s) | quanto esperar por um lock. O padrão do Django é 5s, curto para o replay da fila offline do PDV, que sobe dezenas de operações em rajada |
| `PRAGMA synchronous=NORMAL` | par recomendado do WAL: mesma durabilidade contra queda de processo, sem `fsync` a cada commit |
| `temp_store=MEMORY`, `mmap_size`, `cache_size` | ordenação e leitura fora do disco |

O `journal_mode` fica gravado no próprio arquivo, então bancos já existentes
passam para WAL na primeira conexão. Isso vale para desenvolvimento e para os
testes; **produção continua em Postgres**, onde nada disso se aplica.

Não é bala de prata: SQLite continua tendo **um escritor por vez**. O que muda é
que o segundo escritor espera a vez em vez de receber 500. Para carga de
verdade, aponte para Postgres.

### Mídia: local em dev, S3/R2 em produção

Quem decide o destino é `apps/core/storage.py` — `MediaStorageService`, um
serviço só, consultado por `STORAGES["default"]`:

| `AWS_STORAGE_BUCKET_NAME` | Destino |
| --- | --- |
| vazio | disco local (`MEDIA_ROOT`), servido em `MEDIA_URL` |
| preenchido | S3/R2 via `django-storages` |

**Credencial faltando não derruba o processo.** O servidor sobe, o admin abre, a
API serve leitura e o healthcheck passa. O erro aparece só na **gravação**, como
`503` com `code=media_storage_unavailable` e o nome das variáveis que faltam — não
como um `NoCredentialsError` do boto3. A razão é operacional: um deploy com uma
variável esquecida deve degradar o upload de imagem, não tirar o sistema do ar.

`manage.py check` emite o aviso `core.W001` quando o S3 está configurado pela
metade — um **Warning**, nunca um Error, para o `runserver` continuar subindo.

Quando o S3 está configurado mas indisponível, a gravação falha em vez de cair no
disco local: em produção o container é efêmero, o upload "daria certo" e o arquivo
sumiria no próximo deploy.

---

## Fichas técnicas de preparo

`menu.Recipe` é a ficha técnica de um produto. Ela guarda rendimento, modo de
preparo em `preparation_instructions`, custo calculado e a decisão de baixa
automática. Cada `RecipeItem` informa o insumo, a quantidade e a unidade; o
motor de estoque rateia o consumo pelo rendimento. O cadastro de produto
mantém apenas setor e minutagem de produção. Os campos de consumo direto do
produto permanecem temporariamente na API para compatibilidade com dados
antigos, mas novos cadastros devem representar inclusive produtos prontos com
uma ficha de rendimento 1 e um único insumo.

---

## Menus (estilo Shopify)

`menu.Menu` deixou de ser só "curadoria de catálogo": virou uma **coleção
nomeada** que os blocos do site consomem. O mesmo modelo alimenta quatro coisas
que exigiriam quatro cadastros — a barra de navegação do cabeçalho (com
submenus), o carrossel de banners, a vitrine de categorias/produtos e a
curadoria de canal que o `MenuSite.catalog` já usava.

**Handle.** `slug` é único por **conta**, não globalmente. Antes era
`unique=True`: a primeira conta que criasse um menu "principal" travava o nome
para toda a plataforma.

**Tipos de item** (`MenuItem.item_type`) — o tipo diz o que a entrada *é*; o
destino diz para onde ela *leva*, e nem sempre coincidem:

| tipo | mostra | leva para |
| --- | --- | --- |
| `product` | o produto (nome, foto, preço) | a página do produto |
| `category` | a categoria | a listagem da categoria |
| `image` | a imagem enviada no item | o `url` informado |
| `custom` | só o título | o `url` informado |

`image` num item de produto/categoria **substitui** a foto padrão — é assim que
uma arte de campanha entra no carrossel sem trocar a foto do cardápio.

**Aninhamento.** `parent` monta os submenus da navegação, com teto de 3 níveis
(o mesmo do Shopify). O serializer recusa ciclo, pai de outro menu e o quarto
nível.

**Origens** (`Menu.source`) — de onde saem os itens:

| origem | resolve para |
| --- | --- |
| `manual` | os itens cadastrados, na ordem escolhida |
| `all_categories` | todas as categorias ativas |
| `category_products` | os produtos de `source_category` |
| `best_sellers` | mais vendidos (soma de `OrderItem.quantity`) |
| `promotions` | produtos com preço promocional |

As dinâmicas respondem sozinhas: criar uma categoria já a coloca no menu de
categorias, sem ninguém editá-lo.

**Menus padrão.** `menu/services/default_menus.py` cria quatro no
provisionamento do site (`categorias`, `destaques`, `ofertas`,
`navegacao-principal`) — sem eles, todo bloco que pede um menu ofereceria uma
lista vazia e o cliente teria de entender o conceito antes de ver um carrossel.

**No site.** `menu/services/menu_resolver.py` resolve qualquer menu numa lista
de entradas de forma idêntica, e o payload público leva todas em `menus`,
indexadas por handle. O `GET /api/v1/menu/menus/{id}/resolved/` devolve o mesmo
para o painel — é o único jeito de conferir um menu dinâmico antes de publicar,
já que ele não tem item cadastrado para olhar.

Uma venda **não** invalida o cache do payload de propósito: durante o serviço,
cada item de pedido derrubaria o cardápio inteiro. Um "mais vendidos" com até o
TTL do cache de atraso não incomoda ninguém.

## Config do PDV vinda da nuvem (`/pdv/config/`)

`GET /api/v1/pdv/config/` (autenticado) devolve o IP do server local do
restaurante do usuário (`Restaurant.ip_server_local`, já como endereço da API:
`192.168.0.10:8000` → `http://192.168.0.10:8000/api/v1`). O PDV desktop e o
app do garçom o leem no login, na nuvem, e passam a usar a loja
(`apps/restaurants/pdv_config.py`; ver FLUTTER_DESKTOP.md). Devolve também o
`ip_server_nuvem`: o `API_URL` desta instalação, quando absoluto — sem IP local,
o app manda tudo direto para ele, e mudar o domínio da nuvem não exige gerar o
app de novo. Relativo (`/api/v1`, o modo "mesma origem" do painel) volta vazio.
