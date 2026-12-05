"""O catálogo: cada model do sistema e a decisão tomada sobre ele.

A ordem das entradas é a ordem de carga do plano (§14.4) — conta e lojas
primeiro, documentos fiscais e histórico por último. A ordem real usada na
carga é a topológica das `dependencies`; esta lista é a que um humano lê.

Mexeu num model do domínio? Ou ele entra aqui, ou entra em `EXCLUDED` com o
motivo (ver `decisions.py`). `manage.py sync_check_registry` não deixa passar
um terceiro caminho.

**A loja é um CLONE da nuvem, e tudo viaja nos dois sentidos.** Não há mais
entidade de mão única: o terminal alterna entre os dois servidores quando a
loja oscila, e o que ele gravou em qualquer um precisa chegar ao outro. Quem
vence é a versão mais nova (`conflicts.py`); a política de cada entrada só
decide a ADOÇÃO, quando os dois lados criaram o mesmo registro com ids
diferentes (`adoption.py`).
"""
from apps.synchronization.constants import ConflictResolution as CR
from apps.synchronization.services.registry import SyncEntry, registry

CLOUD, LOJA, VERSAO, MANUAL = CR.CLOUD_WINS, CR.LOCAL_WINS, CR.LAST_VERSION, CR.MANUAL


def _e(entity_type, model_label, **kwargs):
    return registry.register(SyncEntry(entity_type=entity_type, model_label=model_label, **kwargs))


# 1-2. Conta, empresa, lojas e configurações gerais. Descem da nuvem.
# `plan` sai do payload porque `accounts.Plan` está em `decisions.py` — a loja
# não opera planos. Mandar a chave estrangeira sem mandar o alvo tornava o
# evento da conta IMPOSSÍVEL de aplicar: ele falhava com "Plan … ainda não
# existe aqui", retentava e falhava de novo, para sempre. A conta ficava presa
# no esqueleto "(aguardando sincronização)", inativa — e conta inativa derruba
# o isolamento por tenant do backend inteiro.
#
# O campo é nulável, então a loja fica com `plan=None`, que é exatamente o que
# "a loja não opera planos" quer dizer.
_e("account", "accounts.Account", conflict_policy=CLOUD, exclude_fields=("plan",))
# `cash_action_password` é o hash da senha de operação do caixa. O filtro
# global de segredos já o barrava; declarar aqui é o que torna isso uma DECISÃO
# em vez de um efeito colateral do nome do campo.
# O HASH da senha de ações do caixa viaja com o restaurante.
#
# Ela estava excluída, e a exclusão não protegia nada: o MESMO hash já sai do
# servidor por `/restaurants/{id}/cash-auth/`, que é como o PDV o guarda para
# verificar sem rede. O que a exclusão fazia era deixar a LOJA sem ele — e a
# loja é justamente quem precisa autorizar sangria e cancelamento quando a
# nuvem cai, que é a razão de ela existir.
#
# Mesmo argumento do hash da senha do usuário, algumas linhas abaixo: é PBKDF2
# autocontido, não usa a `SECRET_KEY`, e já É a forma protegida da senha.
#
# O texto puro continua sem existir em lugar nenhum: `set_cash_action_password`
# codifica antes de gravar.
# `cancel_without_password` é uma opção sim/não, não segredo: só cai no filtro
# porque tem "password" no nome — e sem ela a loja seguia pedindo a senha.
_e("restaurant", "restaurants.Restaurant", conflict_policy=CLOUD, dependencies=("account",),
   allow_fields=("cash_action_password", "cancel_without_password"))
_e("branch", "restaurants.Branch", conflict_policy=CLOUD, dependencies=("restaurant",))

# 3. Perfis fiscais e regras tributárias.
_e("fiscal_profile", "invoices.FiscalProfile", conflict_policy=CLOUD, dependencies=("account", "restaurant"),
   m2m_fields={"restaurants": "id"})
_e("fiscal_config", "invoices.FiscalConfig", conflict_policy=CLOUD, dependencies=("restaurant",),
   # Segredo de emissão: o CSC vai por canal próprio, cifrado (ver a memória
   # "CSC no terminal"). Ele NUNCA viaja no payload de sincronização.
   # Estes nomes precisam EXISTIR no model — havia dois aqui
   # (`csc_token_homologation`, `csc_token_production`) que nunca existiram, e
   # a exclusão mirava no vazio. O CSC só estava protegido por acidente, porque
   # `csc_token` contém "token" e o filtro global o pegava. Um teste agora
   # recusa `exclude_fields` apontando para campo inexistente.
   # O SEGREDO DE EMISSÃO NÃO VIAJA. Estes campos abrem a assinatura da nota:
   # o certificado A1 em si, a senha dele e os tokens do provedor. O CSC vai
   # por canal próprio, cifrado (ver a memória "CSC no terminal").
   exclude_fields=("csc_id", "csc_token", "certificate_ref",
                   "certificate_file", "certificate_password",
                   "provider_token", "focus_token_production",
                   "focus_token_homologation"),
   # OS TRÊS ABAIXO NÃO SÃO SEGREDO, e o filtro global os barrava só porque o
   # nome contém "certificate" — um casamento por substring.
   #
   # O buraco era silencioso, e é o pior formato: `fiscal_config` DESCE da
   # nuvem para a loja, então uma tela da loja avisando "seu certificado vence
   # em 10 dias" nunca receberia a data, e ninguém saberia por quê.
   #
   # Nenhum dos três revela a chave privada ou a senha: é uma data, um CNPJ
   # (que já viaja em `restaurant.cnpj`) e o nome do titular. A liberação é
   # NOMINAL de propósito — campo a campo, aparecendo no diff —, e
   # `CAMPOS_PROIBIDOS` continua intacto para todo o resto.
   allow_fields=("certificate_valid_until", "certificate_cnpj",
                 "certificate_name"),
   # `local_fiscal_url` é o endereço do Comunicador NAQUELA máquina, como o IP
   # da impressora: a nuvem não tem como saber e não pode zerar o que o
   # técnico configurou na loja.
   #
   # `next_number` é de quem EMITE: com "vence o mais novo", uma edição do
   # cadastro na nuvem trazia o contador velho de volta e a próxima nota da loja
   # (ACBrLib) repetia número. Cada nó guarda o seu (docs/FISCAL_ACBRLIB.md).
   # `cloud_next_number` idem: é o contador da série que só a nuvem emite.
   local_only_fields=("local_fiscal_url", "next_number", "cloud_next_number"))
# A série de NFC-e de cada StarChef Desktop (`invoices/serie_do_terminal.py`).
# Viaja porque o terminal alterna entre loja e nuvem: com uma tabela em cada
# lado, cada servidor distribuía a série sozinho — o mesmo terminal podia
# ganhar uma série em cada um, e dois terminais a mesma série, que é o 613 da
# SEFAZ que ela existe para evitar. Se os dois lados registrarem o mesmo
# terminal, a adoção fica com a linha da nuvem, como na `fiscal_config`.
_e("serie_do_terminal", "invoices.SerieDoTerminal", conflict_policy=CLOUD, dependencies=("restaurant",))

# 4. Funções, permissões e usuários. Sessão autenticada nunca sincroniza.
# `permission` NÃO sincroniza — ver `decisions.py`. É catálogo global
# provisionado por código nos dois lados, com `code` único: os dois bancos
# chegam ao mesmo conteúdo sozinhos. Sincronizá-lo gerava um evento por
# permissão que era descartado na hora por não ter conta ("permission sem
# conta; evento descartado"), enchendo o log a cada `sync_permissions`.
#
# O que precisa viajar é o VÍNCULO: sem `m2m_fields`, o perfil de acesso
# chegava na loja sem permissão nenhuma, porque a serialização só olhava
# campos concretos e ManyToMany não é um deles.
_e("role", "accounts.Role", conflict_policy=CLOUD, dependencies=("account",), m2m_fields={"permissions": "code"})
# O HASH da senha viaja, e só ele entre os segredos. Sem isso a loja recebia os
# usuários com o campo vazio e ninguém entrava no backend local — derrubando a
# razão de ele existir, que é operar quando a nuvem cai.
#
# O hash do Django é autocontido (`algoritmo$iterações$salt$hash`) e NÃO usa a
# `SECRET_KEY`: ela assina sessão, CSRF e token de reset, nunca a senha. Por
# isso um hash gerado na nuvem confere na loja sem nenhum retrabalho.
#
# É um alargamento de superfície consciente: o banco da loja passa a ser
# material sensível. Mas um hash PBKDF2 já É a forma protegida da senha — é
# para isso que ele existe —, e a alternativa (login sempre contra a nuvem)
# apaga o login inteiro quando a internet cai.
#
# `last_login` fica de fora por outro motivo: é do nó onde a pessoa entrou.
# `groups` e `user_permissions` são o mecanismo de acesso do Django, que este
# projeto não usa: quem manda é `accounts.Role` + `accounts.Permission` (os dois
# estão em `decisions.py` como excluídos). Ficam declarados aqui em
# `exclude_fields` para a checagem de M2M não declarado passar por DECISÃO, e
# não por esquecimento — a diferença entre as duas é invisível no código sem
# isto escrito.
_e("user", "auth.User", conflict_policy=CLOUD, exclude_fields=("last_login", "groups", "user_permissions"),
   allow_fields=("password",))
# `specific_permissions` é acesso de verdade: permissão dada a UMA pessoa além
# das do perfil dela. Sem viajar, quem recebeu uma permissão extra na nuvem
# simplesmente não a tem na loja — e o sintoma é "o sistema não deixa", sem
# nada que explique por quê.
_e("user_profile", "accounts.UserProfile", conflict_policy=CLOUD, dependencies=("user", "role", "restaurant"),
   m2m_fields={"specific_permissions": "code"})

# 5. Terminais, caixas e operação.
# `operators` é o vínculo operador <-> caixa, e sem ele a loja NÃO ABRE CAIXA:
# a abertura recusa com "O operador não está vinculado a este caixa". O caixa
# chegava (o registro sincroniza), a pessoa chegava (o usuário sincroniza) e a
# ligação entre os dois não — que é o pior formato de falha, porque tudo que
# se olha na tela parece presente.
#
# A chave natural é o `username` porque o id do usuário é um inteiro
# sequencial: ele NÃO é o mesmo nos dois bancos, e casar por ele ligaria o
# caixa à pessoa errada.
_e("cash_station", "payments.CashStation", conflict_policy=CLOUD, dependencies=("restaurant", "user"),
   m2m_fields={"operators": "username"})
# O terminal: revogar é decisão do painel e a conexão (nome, papel,
# `last_seen_at`) quem vê é a loja; vence a edição mais nova. O id é derivado
# da instalação (`payments/terminals.py`):
# loja e nuvem cadastram o MESMO terminal com o MESMO id.
# A revogação é do painel da nuvem: a conexão que a loja manda o tempo todo
# não a desfaz (`cloud_owned_fields`).
_e("pdv_terminal", "payments.PdvTerminal", conflict_policy=CLOUD, dependencies=("restaurant",),
   cloud_owned_fields=("is_active", "revoked_at", "revoked_reason"))

# 6-7. Cardápio, preços e fichas técnicas.
# `restaurants` em categoria, adicional, insumo, fornecedor e perfil fiscal diz
# onde o cadastro aparece (core/vinculo_restaurantes.py), como no produto.
_e("product_category", "menu.ProductCategory", conflict_policy=CLOUD, dependencies=("restaurant",),
   m2m_fields={"restaurants": "id"})
# `restaurants` decide em QUAIS lojas o produto existe. Sem viajar, o produto
# desce e não aparece em loja nenhuma.
_e("product", "menu.Product", conflict_policy=CLOUD, dependencies=("product_category", "restaurant"),
   m2m_fields={"restaurants": "id"})
_e("product_unit_conversion", "menu.ProductUnitConversion", conflict_policy=CLOUD, dependencies=("product",))
_e("product_variation", "menu.ProductVariation", conflict_policy=CLOUD, dependencies=("product",))
_e("product_addon", "menu.ProductAddon", conflict_policy=CLOUD, dependencies=("product",),
   m2m_fields={"products": "id", "restaurants": "id"})
_e("ingredient", "menu.Ingredient", conflict_policy=CLOUD, dependencies=("restaurant",), include_in_bootstrap=False,
   m2m_fields={"restaurants": "id"})
_e("recipe", "menu.Recipe", conflict_policy=CLOUD, dependencies=("product",), include_in_bootstrap=False)
_e("recipe_item", "menu.RecipeItem", conflict_policy=CLOUD, dependencies=("recipe", "ingredient"), include_in_bootstrap=False)
_e("menu_catalog", "menu.Menu", conflict_policy=CLOUD, dependencies=("restaurant",), include_in_bootstrap=False)
_e("menu_item", "menu.MenuItem", conflict_policy=CLOUD, dependencies=("menu_catalog", "product"), include_in_bootstrap=False)

# 8-9. Impressoras, balanças e periféricos. `local_only_fields` protege o que
# só a loja sabe: o IP da impressora e a porta da balança mudam na loja.
# Os nomes aqui precisam EXISTIR no model. Estavam errados: protegiam
# `ip_address`, `is_online`, `last_seen_at` e `serial_port`, que nunca
# existiram nestes models — enquanto `host` e `endpoint`, o endereço REAL da
# impressora, viajavam e eram sobrescritos pela nuvem a cada sincronização.
# Exatamente o que o comentário abaixo jurava impedir.
_e("printer", "printers.Printer", conflict_policy=CLOUD, dependencies=("restaurant",),
   local_only_fields=("host", "port", "endpoint"))
# Na balança, além do endereço, a posse do agente: `agent_instance_id` e
# `agent_lease_expires_at` dizem QUAL processo daquela loja está segurando a
# balança agora. A nuvem não tem como saber e sobrescrever derruba a leitura.
# `active_command`/`active_command_until` NÃO viajam: eles são o cartão que
# está encostado NAQUELA balança, agora. Sincronizá-los deixaria o sync
# ressuscitar na loja o cartão de um cliente que já foi embora — e o prato do
# próximo cairia na conta dele. `weighing_mode` e `command_binding_seconds`
# são configuração e sincronizam normalmente.
_e("scale", "printers.Scale", conflict_policy=CLOUD, dependencies=("restaurant",),
   exclude_fields=("active_command", "active_command_until"),
   local_only_fields=("port", "protocol", "agent_instance_id",
                      "agent_lease_expires_at"))
_e("kds_station", "kitchen.KdsStation", conflict_policy=CLOUD, dependencies=("restaurant",))
_e("kds_column", "kitchen.KdsColumn", conflict_policy=CLOUD, dependencies=("kds_station",))
_e("kds_item_position", "kitchen.KdsItemPosition", conflict_policy=LOJA, dependencies=("kds_station", "kds_column", "order_item"),
   include_in_bootstrap=False)
# Os três M2M são o ESCOPO do acordo: sem eles o SLA desce valendo para nada.
_e("sla", "sla.ServiceLevelAgreement", conflict_policy=CLOUD,
   dependencies=("restaurant", "kds_station", "kds_column"),
   include_in_bootstrap=False,
   m2m_fields={"restaurants": "id", "stations": "id", "columns": "id"})

# 10. Salão.
_e("table_sector", "restaurants.TableSector", conflict_policy=CLOUD, dependencies=("restaurant",))
_e("table", "restaurants.Table", conflict_policy=CLOUD, dependencies=("table_sector",))
_e("command", "restaurants.Command", conflict_policy=LOJA, dependencies=("restaurant",))
_e("delivery_zone", "restaurants.DeliveryZone", conflict_policy=CLOUD, dependencies=("restaurant",),
   include_in_bootstrap=False)
_e("deliveryman", "restaurants.Deliveryman", conflict_policy=CLOUD, dependencies=("restaurant",),
   include_in_bootstrap=False)

# 11. Clientes: os dois lados cadastram, então vence a maior versão e o empate
# vai para revisão.
#
# O GRUPO vem ANTES do cliente na ordem de carga, e isso não é estética: o
# vínculo N:N do cliente aponta para ele, e um cliente que chega antes do seu
# grupo fica em "ainda não existe aqui" em retentativa eterna.
_e("customer_group", "customers.CustomerGroup", conflict_policy=VERSAO,
   dependencies=("account",))
_e("customer", "customers.Customer", conflict_policy=VERSAO, dependencies=("account", "customer_group"),
   # O vínculo com os grupos viaja junto do cliente. Sem declará-lo aqui, a
   # loja receberia o cliente SEM os grupos dele — e a diferença só apareceria
   # no dia em que alguém filtrasse a base por grupo no balcão e visse menos
   # gente do que existe.
   m2m_fields={"groups": "id"})
_e("customer_address", "customers.CustomerAddress", conflict_policy=VERSAO,
   dependencies=("customer",))

# 11-b. Promocoes e cupons. O PRECO E DECISAO DO ESCRITORIO: quem cadastra
# tabela de desconto e cupom e a nuvem. Elas viajam nos dois sentidos como o
# resto do clone; quem restringe quem cadastra desconto e a permissao do
# perfil, nao a direcao da sincronizacao.
#
# A ORDEM AQUI E A ORDEM DE CARGA, e ela importa: a regra aponta a tabela, o
# vinculo aponta a regra e o produto, e o pedido aponta o cupom. Um filho que
# chega antes do pai fica em "ainda nao existe aqui" em retentativa eterna.
_e("discount_table", "promotions.DiscountTable", conflict_policy=CLOUD, dependencies=("restaurant",))
# `products` NAO viaja como m2m: ele passa por `PromotionProduct`, que tem
# campos proprios (o "de" e o "por" do encarte). Sincronizar o m2m gravaria o
# vinculo SEM esses valores — a promocao chegaria na loja apontando o produto
# certo com preco vazio, e o caixa cobraria o preco cheio.
_e("promotion", "promotions.Promotion", conflict_policy=CLOUD, dependencies=("discount_table", "product_category"),
   exclude_fields=("products",),
   m2m_fields={"categories": "id", "sectors": "id"})
_e("promotion_product", "promotions.PromotionProduct", conflict_policy=CLOUD, dependencies=("promotion", "product"))
_e("coupon", "promotions.Coupon", conflict_policy=CLOUD, dependencies=("account", "customer_group", "customer"),
   m2m_fields={"customer_groups": "id", "customers": "id"})

# 12. Estoque. Movimento é imutável: o destino insere e nunca reescreve.
_e("stock_location", "stock.StockLocation", conflict_policy=CLOUD, dependencies=("restaurant",))
_e("stock_supplier", "stock.Supplier", conflict_policy=CLOUD, dependencies=("account", "restaurant"),
   include_in_bootstrap=False, m2m_fields={"restaurants": "id"})
# O modelo de etiqueta, as entradas, saídas, lotes, recebimentos e a nota de
# entrada entraram no clone (`catalog_clone.py`): as chaves que o movimento e
# a configuração apontam para eles viajam inteiras.
_e("stock_settings", "stock.StockSettings", conflict_policy=CLOUD,
   dependencies=("restaurant", "stock_label_template"))
_e("stock_movement", "stock.StockMovement", conflict_policy=LOJA,
   dependencies=("stock_location", "product", "stock_lot", "stock_entry", "stock_exit",
                 "inbound_nfe", "inbound_nfe_item", "goods_receipt", "goods_receipt_item",
                 "inventory_lot"),
   include_in_bootstrap=False, immutable=True)

# 13-14. Pedidos, vendas e pagamentos.
_e("payment_method", "payments.PaymentMethod", conflict_policy=CLOUD, dependencies=("restaurant",))
# Uma loja que está ASSUMINDO a operação começa com o banco vazio: sem a carga
# inicial, ela herdaria as mesas ocupadas sem nenhuma comanda para atender e os
# terminais sem a sessão de caixa que já está em turno. `seed_to_local` põe
# essas entidades na carga.
#
# `essential_filter` separa as duas cargas:
#   • "Dados essenciais" leva só o que está ABERTO — o suficiente para atender.
#   • "Sincronizar tudo" traz o histórico inteiro da conta, sem filtro.
ABERTOS = ["open", "awaiting_payment"]
CAIXA_VIVO = ["pending_opening", "open", "blocked",
              "pending_manager_approval", "pending_closing"]

# ── A VENDA VIAJA NOS DOIS SENTIDOS ────────────────────────────────────────
#
# O terminal desvia para a nuvem quando a loja está fora (`CloudFallback` nos
# dois PDVs), e o que ele grava lá precisa DESCER quando a loja voltar. Com a
# loja oscilando, o mesmo pedido é editado nos dois servidores com segundos de
# diferença: vence a edição mais nova, e as faixas de numeração
# (`orders/sequence_ranges.py`) garantem que os pedidos dos dois lados não
# colidem em número.
_e("order", "orders.Order", conflict_policy=LOJA, dependencies=("restaurant", "table", "customer", "coupon"),
   seed_to_local=True, essential_filter={"status__in": ABERTOS})
# A rodada é numerada por pai (`max + 1`) dos dois lados: na colisão, o id
# menor fica com o número (`services/renumeracao.py`).
_e("order_batch", "orders.OrderBatch", conflict_policy=LOJA, dependencies=("order",),
   renumber_on_collision=("order_id", "batch_number"),
   seed_to_local=True, essential_filter={"order__status__in": ABERTOS})
# `command` é a comanda de onde o item veio, copiada no lançamento: um pedido
# que paga 200 cartões responde "quais estão nesta conta" sem visitar 200
# anotações.
_e("order_item", "orders.OrderItem", conflict_policy=LOJA,
   dependencies=("order", "product", "command"),
   seed_to_local=True, essential_filter={"order__status__in": ABERTOS})
_e("order_item_addon", "orders.OrderItemAddon", conflict_policy=LOJA, dependencies=("order_item", "product_addon"),
   seed_to_local=True, essential_filter={"item__order__status__in": ABERTOS})
# O RESGATE SOBE. Ele nasce no pagamento, e o pagamento acontece na loja: sem
# `local_to_cloud` no `both`, um cupom de compra unica usado no balcao ficaria
# invisivel para a nuvem e a mesma pessoa usaria de novo no delivery. Nao entra
# na carga essencial porque a loja nao precisa do historico de resgate de
# ninguem para atender — ela precisa saber se ESTE CPF ja usou, e isso ela
# pergunta no momento da venda.
_e("coupon_redemption", "promotions.CouponRedemption", conflict_policy=LOJA, dependencies=("coupon", "order", "customer"), include_in_bootstrap=False)
# A COMANDA COMO BLOCO DE NOTAS. Ela anota o consumo sem pedido nenhum, e o
# pedido só nasce no caixa — então a anotação precisa descer na carga
# essencial por conta própria: uma loja que assume a operação herda cartões
# com consumo em aberto, e sem isto o garçom encontra a mesa vazia.
# Só o PENDENTE desce. O histórico do cartão fica na nuvem: ele é grande (todo
# almoço de todo cliente) e a loja não precisa dele para atender.
PENDENTE_NA_COMANDA = {"command_status": "pending"}
# ORDEM DE CARGA: `command_batch` depende de `command`; `command_item` das duas.
# Errar a ordem não quebra teste nenhum — quebra a carga inicial de uma
# loja nova, com "ainda não existe aqui" em retentativa eterna.
_e("command_batch", "orders.CommandBatch", conflict_policy=LOJA,
   renumber_on_collision=("command_id", "batch_number"), dependencies=("command",), seed_to_local=True,
   essential_filter={"items__command_status": "pending"})
_e("command_item", "orders.CommandItem", conflict_policy=LOJA, # `table` é o retrato de onde o item foi consumido, e a comanda anda pelo
   # salão: a dependência é real, não decorativa.
   dependencies=("command", "product", "command_batch", "table"),
   seed_to_local=True, essential_filter=PENDENTE_NA_COMANDA)
_e("command_item_addon", "orders.CommandItemAddon", conflict_policy=LOJA, dependencies=("command_item", "product_addon"), seed_to_local=True,
   essential_filter={"item__command_status": "pending"})
# A CHAVE DE IDEMPOTÊNCIA ATRAVESSA OS NÓS.
#
# Ela já foi excluída daqui, com a razão "vale só no nó que atendeu" — e era
# verdade enquanto UM nó atendia. Deixou de ser: quando a loja cai, o terminal
# desvia para a nuvem, e o mesmo gesto pode ser tentado nos dois lugares.
#
# Sem isto, a loja volta, a fila do terminal reenvia a operação que a NUVEM já
# executou, e a loja não reconhece a chave — porque nunca a viu. Vira uma
# segunda venda, um segundo pagamento, um segundo envio à cozinha.
#
# A impressão digital (`request_fingerprint`) é método + caminho + corpo: ela é
# IDÊNTICA nos dois nós, e é o que faz a mesma chave reconhecer a mesma
# operação do outro lado.
#
# `immutable` porque o registro nasce pronto e nunca muda: ele é a resposta já
# produzida. Reescrevê-lo seria trocar a resposta de uma operação encerrada.
_e("idempotency_record", "core.IdempotencyRecord", conflict_policy=LOJA, dependencies=("account",), immutable=True,
   # Não desce na carga inicial: uma loja nova não tem operação pendente para
   # deduplicar, e o histórico de chaves é grande e sem uso lá.
   seed_to_local=False)
# O CAIXA DESCE TAMBÉM. Ele nasce na loja, mas o gerente aprova a sangria,
# transfere e libera a sessão pelo painel da NUVEM — e com `local_to_cloud` a
# nuvem nem gerava o evento: o PDV ficava "aguardando aprovação" de algo já
# aprovado, e a próxima gravação da loja desfazia a aprovação lá em cima. Vence
# a edição mais nova.
#
# `pdv_terminal` é dependência porque `opened_terminal`/`closed_terminal`
# apontam para ele: sem o terminal do outro lado, a abertura não aplica.
_e("cash_register", "payments.CashRegister", conflict_policy=LOJA, dependencies=("restaurant", "cash_station", "pdv_terminal"),
   seed_to_local=True, essential_filter={"status__in": CAIXA_VIVO})
# O movimento de caixa NÃO é append-only, e dizer que era custava dinheiro.
#
# Ele foi declarado `immutable=True` com a frase "a loja insere e nunca
# reescreve". A frase descreve um livro-razão; o model não é um. Ele tem ciclo
# de vida:
#
#     pending  ──(o gerente aprova a sangria)──►  approved
#     approved ──(o recebimento é cancelado)───►  cancelled
#
# Com `immutable`, o destino insere e nunca atualiza: as duas setas morriam na
# chegada. E o saldo é `Sum(amount)` sobre `status="approved"`, então o efeito
# era aritmético — **a nuvem fechava o turno com um valor diferente do da
# loja, sempre para o mesmo lado**: a sangria aprovada continuava `pending` lá
# (dinheiro a mais na conferência) e a venda estornada continuava `approved`
# (dinheiro a mais de novo).
#
# O que protege contra reescrita não é o `immutable`, é a ordem de versão:
# `conflicts.decide` IGNORA um evento cuja versão seja anterior à local. Um
# evento atrasado não ressuscita um movimento cancelado — há teste para isso em
# `test_movimento_de_caixa_sincroniza.py`. Ele desce como a sessão (a sangria
# aprovada no painel da nuvem).
#
# Ele desce junto da sessão porque o saldo do caixa aberto é a soma deles —
# sem os movimentos, a sangria e o suprimento do turno sumiriam da conferência.
# `payment`: o troco e a venda em dinheiro apontam para o recebimento.
_e("cash_movement", "payments.CashMovement", conflict_policy=LOJA, dependencies=("cash_register", "payment"),
   seed_to_local=True, essential_filter={"cash_register__status__in": CAIXA_VIVO})
# Divergência de vendas: registrada num lado (o gerente, no fechamento) e
# analisada/regularizada no outro (o contador, na nuvem). `LOJA` ou `MANUAL`
# fariam de toda análise um conflito; o status só anda para a frente
# (aberta → analisada → regularizada/cancelada), então a versão mais nova é a
# certa.
_e("sales_discrepancy", "payments.SalesDiscrepancy", conflict_policy=VERSAO, dependencies=("cash_register", "user"), include_in_bootstrap=False)
_e("payment", "payments.Payment", conflict_policy=LOJA, dependencies=("order", "payment_method", "cash_register"),
   seed_to_local=True, essential_filter={"order__status__in": ABERTOS})

# 15. Documentos fiscais.
# A NOTA desce e sobe, e a razão é mais forte que imprimir o DANFE: é NÃO EMITIR
# DUAS VEZES. O pagamento feito na nuvem com a loja fora dispara a emissão LÁ
# (`invoices/signals.py`); de mão única, essa nota nunca chegava à loja, que
# via o pedido pago e sem nota — e o operador emitia a segunda NFC-e da mesma
# venda. Documento fiscal em duplicidade não se apaga, só se cancela.
#
# O número não colide: quem numera é o provedor, com um contador só (a loja
# transmite pela nuvem, `invoices/relay_client.py`). Entre duas versões da
# mesma nota vence a mais nova — `error` → `pending` → `issued` só anda para a
# frente —, e o fiscal nunca é adotado nem tratado como esqueleto.
_e("invoice", "invoices.Invoice", conflict_policy=LOJA, dependencies=("order", "fiscal_profile"),
   seed_to_local=True, essential_filter={"order__status__in": ABERTOS})
_e("invoice_item", "invoices.InvoiceItem", conflict_policy=LOJA, dependencies=("invoice",),
   seed_to_local=True, essential_filter={"invoice__order__status__in": ABERTOS})

# 16. Produção e periféricos em uso.
_e("print_job", "printers.PrintJob", conflict_policy=LOJA, dependencies=("printer",), include_in_bootstrap=False)
# A leitura NÃO é append-only: ela nasce e depois recebe o item da comanda em
# que virou (`command_item`). Com `immutable` o destino ignorava essa segunda
# gravação, e na nuvem toda leitura ficava sem item — achado pela simulação do
# dia a dia. Atualização atrasada não estraga nada: a versão decide.
_e("scale_reading", "printers.ScaleReading", conflict_policy=LOJA, dependencies=("scale",),
   include_in_bootstrap=False)

# 17. Auditoria: append-only.
_e("audit_log", "core.AuditLog", conflict_policy=LOJA, dependencies=("account",), include_in_bootstrap=False, immutable=True)
_e("command_log", "restaurants.CommandMovementLog", conflict_policy=LOJA, dependencies=("command",), include_in_bootstrap=False, immutable=True)

# 18. Metadados de anexo. O binário vai por HTTPS em chunks (ver services/files.py).
_e("image", "images.Image", conflict_policy=CLOUD, dependencies=("account",),
   include_in_bootstrap=False)
_e("product_image", "images.ProductImage", conflict_policy=CLOUD,
   dependencies=("image", "product"), include_in_bootstrap=False)

# 19. O resto do clone: estoque detalhado, nota de entrada e patrimônio.
from apps.synchronization import catalog_clone  # noqa: E402,F401
