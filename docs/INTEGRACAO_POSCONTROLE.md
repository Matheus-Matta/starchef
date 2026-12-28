# Integração POS Controle

Escrito para: quem vai configurar a integração numa loja e quem vai mexer no
código dela (`backend/apps/poscontrole/`).

A POS Controle é um sistema de maquininhas/terminais de venda. A integração
faz duas coisas:

1. **Envia os produtos** do restaurante para a POS (nome, preço, código, dados
   fiscais), para a maquininha vender o mesmo cardápio do StarChef.
2. **Recebe as vendas** feitas na POS e cria aqui um pedido já pago, com os
   itens e os recebimentos. O estoque baixa, a cozinha recebe e os relatórios
   contam a venda, como se ela tivesse passado pelo PDV.
3. **Cobra e imprime na maquininha** pelo Smart TEF (§6): o caixa aperta
   "Cobrar na maquininha" no pedido, o cliente passa o cartão, e o recebimento
   entra sozinho quando a maquininha aprova.

---

## 1. O que a API da POS Controle oferece (e o que não oferece)

Documentação: <https://poscontrole.developer.azure-api.net/>. O portal tem
cinco APIs no mesmo host, `https://api.poscontrole.com.br`, cada uma num
caminho:

| API do portal | Caminho  | O que tem                                                  | Uso aqui |
| ------------- | -------- | ---------------------------------------------------------- | -------- |
| V2            | `/v2`    | produtos, grupos, vendas, canceladas, tabelas (28)         | substituída pela V2New |
| **V2New**     | `/v2New` | os mesmos 28 endpoints da V2                               | **produtos e vendas (padrão)** |
| V3            | `/v3`    | pedidos, cardápio, impressão, cashless, combos (22)        | — |
| **V3New**     | `/v3New` | os da V3 menos `cashless/putRemoteDebit` (21)              | **só leitura** (ver abaixo) |
| External      | `/excv3` | 1 endpoint                                                 | — |

A V2New foi conferida endpoint a endpoint contra a V2 nos 11 que a integração
usa (`auth/token`, `products` GET/POST, `productgroups` GET/POST, `sales`,
`canceledSales` e as quatro tabelas): parâmetros, corpo e resposta iguais. Uma
integração cadastrada com `/v2` continua funcionando; o padrão novo é `/v2New`.

**A V3New não substitui a V2New.** Ela não tem produtos nem vendas: é outra
parte da POS (pedidos do cardápio, fila de impressão, cashless, combos). E a
documentação dela não serve para escrever o envio: todo `pedidos/*` e
`poscardapio/*` traz a descrição e o exemplo de "Combos"/produto copiados, e
**nenhum** traz o corpo da requisição — `pedidos/newPrint` inclusive. O schema
publicado (`/developer/apis/<id>/schemas`) só tem as definições da V2.

O que a integração faz com ela: o botão **Testar V3New (pedidos e impressão)**
entra com as mesmas credenciais (token próprio, em `/v3New/auth/token`) e só
**lê** `GET /poscardapio/lstPedidos` e `GET /prtcontrol/listPedidos`, guardando
até 5 registros de cada resposta em `Integracao.amostras_v3` (campo "Última
resposta da V3New" na tela). Um endpoint fora da assinatura não esconde o
outro: o erro fica no resumo dele (`v3new.py`).

| Para                    | Endpoint                         | Observação                              |
| ----------------------- | -------------------------------- | --------------------------------------- |
| Entrar                  | `POST /auth/token`               | formulário `username` + `password` → `[{"jwt": "..."}]` |
| Enviar produtos         | `POST /products`                 | **no máximo 20 por chamada**            |
| Enviar grupos           | `POST /productgroups`            | "adiciona/atualiza"                     |
| Ler vendas              | `GET /sales?datetimeini=&datetimeend=` | data no formato `2026-12-05T10:00:00` |
| Tabelas de códigos      | `/statustypes`, `/producttypes`, `/unittypes`, `/paymenttypes` | variam por cliente |

Toda chamada leva **dois** cabeçalhos:

- `Ocp-Apim-Subscription-Key`: a chave da assinatura do portal de API;
- `Authorization: Bearer <jwt>`: o token da **loja**, que diz de qual loja são os dados.

**A POS Controle não documenta webhook.** Ela não tem endpoint para cadastrar
uma URL nossa. Por isso a integração recebe vendas de dois jeitos, e os dois
caem no mesmo importador:

- **Webhook** (`POST /api/v1/integrations/poscontrole/webhook/<token>/`): é o
  endereço que passamos à POS Controle para ela nos chamar. Combine com o
  suporte dela. O formato aceito é o mesmo do `GET /sales`.
- **Busca a cada 2 minutos** (`GET /sales`): funciona sem combinar nada com a
  POS. Ela relê sempre os últimos 15 minutos, e a venda já importada é
  reconhecida pelo `SaleID` e não entra de novo.

**`SaleStatus`:** o schema diz "1 - Venda; 2 - ; 3 - ; 4 - ;". Só o 1 entra
como pago; outro código fica com erro e o motivo, porque pode ser venda
cancelada (`venda_pedido.py`). Sem o campo, a venda entra (o webhook é nosso e
não o exige).

Exemplo do que o webhook aceita (uma venda, ou uma lista delas):

```json
[{"Sale": {
  "SaleID": "V123", "DatetimeSale": "2026-12-05T12:00:00",
  "accesskey": "3526...1234",
  "SaleItems": [{"ProductID": "88", "InternalCode": "XB1", "Quantity": "1", "PriceAmount": "25.00"}],
  "SalePaymentType": [{"PaymentTypeID": "1", "Name": "Dinheiro", "PaidAmount": "25.00"}]
}}]
```

A resposta é 200 com o resultado de cada venda:
`{"vendas": [{"SaleID": "V123", "situacao": "importada", "erro": "", "pedido": "<uuid>"}]}`.
Token errado ou integração desligada recebem 404. Venda sem `SaleID` ou corpo
malformado recebe 400, e nesse caso **nada** do lote é gravado.

---

## 2. Como configurar (passo a passo)

Menu **Gestão → POS Controle** (só o administrador da conta vê). O botão
**Como configurar**, na lista e no formulário, mostra este passo a passo na
própria tela (`frontend/src/config/posControleAjuda.js`).

1. **Novo**: escolha o restaurante e preencha o usuário, a senha e a chave da
   assinatura. Salve, ainda sem ativar.
2. No menu "…" da linha, clique em **Testar conexão**. O aviso mostra os
   códigos da sua loja, por exemplo `Status: 1=Ativo, 2=Inativo · Unidades: 1=UN, 2=KG · Formas de pagamento: 1=Dinheiro, 3=Cartão`.
3. Volte ao cadastro e preencha:
   - `StatusID` ativo e inativo, e `ProductTypeID`;
   - **Unidades**: `{"UN": "1", "KG": "2"}`;
   - **Formas de pagamento**: o código da POS apontando para a forma do
     StarChef **pelo nome**, por exemplo `{"1": "Dinheiro", "3": {"forma": "Cartao de credito", "cartao": "credit"}}`.
     Grava-se o id (o nome pode mudar), mas o campo mostra e aceita o nome
     (`formas_mapa.py`); nome que não existe, ou que aparece em duas formas do
     restaurante, é recusado com a lista das formas existentes.
     Para cartão, `"cartao"` é `credit` ou `debit`. Sem ele, o nome da forma
     decide: se tiver "déb", é débito; senão, crédito.
4. Marque **Integração ativa** e salve.
5. Clique no botão **Sincronizar produtos** (ícone de setas, na própria linha
   da integração; ele só aparece com usuário, senha e chave preenchidos).
   Depois disso o envio é automático a cada 15 minutos, e só vai o que mudou.
6. Se a POS Controle for chamar o webhook, passe a ela o **Endereço do
   webhook** que aparece na lista.

As vendas aparecem em **Gestão → Vendas da POS Controle**.

---

## 3. Regras que importam (e o porquê)

**Roda na nuvem.** A nuvem tem endereço público para o webhook. Os três
modelos (`Integracao`, `Vinculo`, `VendaRecebida`) estão em
`synchronization/decisions.py` e **não sincronizam**: configurar a mesma
integração também na loja faria buscar e importar as vendas duas vezes. O
pedido gerado sincroniza normalmente para a loja.

**Uma venda dá sempre o mesmo pedido.** Os UUIDs do pedido, dos itens e dos
recebimentos são calculados a partir de `restaurante + SaleID`
(`venda_pedido.py`). Além disso, a linha única `(integração, SaleID)` em
`VendaRecebida` trava o webhook e a busca quando chegam juntos.

**Sem gaveta.** O dinheiro foi recebido na maquininha da POS, não numa gaveta
do StarChef. O recebimento entra com `sem_gaveta=True`
(`payments/services.py::register_payment`), e isso tem dois efeitos:

- ele não soma ao caixa aberto de ninguém;
- ele não é recusado por "é necessário ter um caixa aberto".

**Sem segunda nota.** A POS Controle já emitiu a NFC-e. O pedido nasce com
`nota_no_terminal` (`fiscal_by_terminal=True`), e a chave de acesso dela fica
em `metafields.nfce_chave`.

**O dinheiro é o que a POS diz.** A soma dos `PaidAmount` vai como
`expected_total`. Se o StarChef calcular outro total para os mesmos itens, a
diferença entra no pedido, e fica em `VendaRecebida.ajuste` (coluna Ajuste):

- **cobrou menos** → desconto. Ex.: X-Burger de R$ 25,00 aqui, R$ 22,50 na POS
  → desconto de R$ 2,50 (ajuste `-2.50`);
- **cobrou mais** → taxa de serviço fixa. Ex.: R$ 27,50 na POS (os 10% do
  garçom) → taxa de R$ 2,50 (ajuste `2.50`).

Antes a venda parava com erro, e nenhum "Reprocessar" resolvia: o preço que
subiu aqui depois da venda, ou o desconto dado lá, davam o mesmo total errado a
cada tentativa. O desconto não pede aprovação aqui: foi dado e liberado na
POS, e entra em nome do operador da integração. A taxa vai sempre explícita
(desligada no desconto, valor fixo no acréscimo), senão o fechamento aplicaria
a taxa padrão do restaurante e o total voltaria a não bater (`venda_recebida.py`).

**Venda que não entra não some.** Ela fica em "Vendas da POS Controle" com o
motivo. Os motivos possíveis são produto sem correspondência, forma de
pagamento fora do mapa ou falta de operador. Corrija o
cadastro e clique em **Reprocessar**.

**Venda cancelada na POS** (`GET /canceledSales`, lido na mesma busca): se já
foi importada, o pedido é cancelado e os recebimentos estornados pelo mesmo
`cancel_order` do painel (sem gaveta: o estorno só marca o recebimento). Se
ainda não foi, fica registrada como "Cancelada na POS" e nunca mais é
importada, nem pelo webhook nem pelo Reprocessar. A busca lê as canceladas
**antes** das vendas: a mesma rodada pode trazer a venda nas duas listas, e ela
não pode nascer paga (baixando estoque) para morrer em seguida
(`venda_cancelada.py`).

**Venda sem `SaleID` na busca** é pulada e contada em "com erro", com o motivo
em "Último erro" da integração. Antes ela derrubava a rodada inteira, o cursor
não andava e a busca ficava presa nela para sempre. (No webhook ela continua
recusando o lote com 400: ali quem enviou recebe a resposta e pode corrigir.)

**Como o produto é reconhecido na venda:**

1. primeiro pelo id que a POS deu quando nós o enviamos (`Vinculo`);
2. senão, pelo `InternalCode` igual ao código interno do produto no restaurante.

**Envio de produtos:** o grupo vai antes do produto, porque o produto aponta
para o id do grupo. Só vai o que é vendável; insumo, equipamento e embalagem
ficam de fora. O preço enviado é o `current_price`, ou seja, o que o cliente
paga, com a promoção vigente incluída (`docs/PROMOCOES_E_CUPONS.md`). Um
produto apagado aqui vai uma última vez, com o status inativo. Cada registro
guarda o hash do último corpo enviado: produto que não mudou não vai de novo.

**Sincronizar não duplica o que já existe na POS.** A POS decide entre criar e
atualizar pelo `ProductID`. Antes de enviar, o botão lê `GET /products` e
`GET /productgroups` e liga ao StarChef o que já está lá: produto pelo código
interno e, se não achar, pelo código de barras; grupo pelo nome
(`catalogo_casar.py`). Exemplo: o "Refrigerante" código `REF1` foi cadastrado à
mão na POS com o id `999`; o botão guarda `999` e o envia atualizado, em vez de
criar outro. Depois disso manda tudo, mudado ou não. Duas travas:

* um produto da POS só se liga a UM do StarChef: dois apontando para o mesmo id
  se sobrescreveriam na POS a cada envio;
* um id já guardado nunca é trocado nem apagado: se a listagem da POS vier
  incompleta, apagar ids faria a sincronização duplicar o catálogo inteiro.

---

## 4. O que ainda falta

- **Cancelamento pelo webhook:** o cancelamento chega só pela busca
  (`/canceledSales`). O webhook recebe vendas; se a POS for avisar
  cancelamentos na hora, o formato precisa ser combinado.
- **`SaleStatus` 2, 3 e 4:** sem descrição no schema. Hoje não entram como
  pagas. Se algum deles for venda de verdade, inclua em `SITUACAO_DE_VENDA`.
- **Webhook:** o formato e a autenticação precisam ser combinados com a POS
  Controle. O que está aqui é o contrato que nós oferecemos.
- **Códigos das tabelas:** os padrões (`StatusID` 1/2, `ProductTypeID` 1) são
  palpites. Confira com o "Testar conexão" de cada loja.
- **Imagem do produto:** não é enviada (`ImageBase64` vai vazio).
- **Envio para a V3New** (`/pedidos/newItem`, `/pedidos/newPrint`,
  `/poscardapio/updPedidos`, `/prtcontrol/updPedidoST`): falta o formato. Dois
  caminhos para obtê-lo, nesta ordem:
  1. rodar **Testar V3New** numa loja real com pedidos: a resposta guardada
     mostra os campos de um pedido como a POS os nomeia — ponto de partida,
     não prova de que o `newItem`/`newPrint` recebe o mesmo formato;
  2. pedir ao suporte da POS Controle, com estas perguntas: qual o corpo de
     `POST /pedidos/newPrint` e de `POST /pedidos/newItem` (campos e exemplo);
     o que o `newPrint` imprime e em qual impressora (por terminal? por setor?);
     qual o identificador do pedido devolvido; o que `prtcontrol/updPedidoST`
     recebe e quais status existem; e se a assinatura do portal inclui a V3New.

  O ponto de encaixe é `v3new.py`: o envio entra ao lado de `ler_amostras`,
  usando `Cliente(integracao, versao="v3New")`.

  **Imprimir na maquininha já funciona pelo Smart TEF** (§6), que tem o
  formato documentado. O `newPrint` da V3New só faz falta se a loja não tiver
  Smart TEF.
- **Smart TEF:** ver §6.4.

---

## 5. Onde está cada coisa

| Arquivo (`backend/apps/poscontrole/`) | Assunto                                   |
| ------------------------------------- | ----------------------------------------- |
| `models.py`                           | `Integracao`, `Vinculo`, `VendaRecebida`  |
| `cliente.py`                          | HTTP, token, chave da assinatura          |
| `catalogo_corpo.py` / `catalogo.py`   | produto → formato da POS; envio em lotes  |
| `catalogo_casar.py`                   | "Sincronizar": casa com o que já há na POS |
| `formas_mapa.py`                      | formas de pagamento pelo nome ↔ id        |
| `venda_cancelada.py`                  | cancelamento vindo de `/canceledSales`    |
| `v3new.py`                            | V3New: leitura de pedidos e impressão     |
| `venda_formato.py`                    | leitura do formato da venda               |
| `venda_pedido.py`                     | venda → corpo da venda inteira, UUIDs     |
| `venda_recebida.py`                   | importar, registrar erro, reprocessar     |
| `busca.py` / `tasks.py`               | busca periódica e agendamentos            |
| `views.py`                            | cadastro, vendas, webhook                 |
| `models_smarttef.py`                  | `CardSmartTef` (cobrança ou impressão)    |
| `smarttef_cliente.py`                 | HTTP do Smart TEF, envelope de erro       |
| `smarttef_cobranca.py`                | cobrar, cancelar, estornar, imprimir      |
| `smarttef_status.py`                  | estado da maquininha → recebimento        |
| `smarttef_formas.py`                  | `payment_type` → forma do StarChef        |
| `smarttef_imagem.py`                  | cupom em texto → PNG para a maquininha    |
| `smarttef_views.py` / `smarttef_acoes.py` | botões do pedido, webhook, cadastro   |

Frontend: `frontend/src/config/posControleResource.js` (os dois cadastros),
`posControleSmartTef.js` (seção, botões e lista do Smart TEF),
`components/smarttef/SmartTefActions.vue` (os botões no pedido),
`posControleAjuda.js` (o texto do botão **Como configurar**) e
`components/help/AjudaDoCadastro.vue` (o botão, genérico: qualquer recurso pode
declarar `pro.ajuda`, que aparece na lista e no formulário).

---

## 6. Smart TEF: cobrar e imprimir na maquininha

Documentação deles: <https://docs.smarttef.com.br> (texto inteiro em
`/llms-full.txt`). API em `https://api.smarttef.mobi`, outra credencial:

- `Authorization: Bearer <token da loja>`;
- `ocp-apim-subscription-key: <Gateway Token>`.

O Smart TEF trabalha com **cards**: um card de pagamento (cobrança) ou de
impressão vai para a maquininha, e ela muda o estado dele.

### 6.1 Como funciona, com exemplo

1. Pedido #42, R$ 25,00. O caixa clica **Cobrar na maquininha**, escolhe
   Crédito 2x e deixa o valor em branco (= o que falta pagar).
2. O StarChef cria o card (`POST /commands/order/create`, `charge_id` = id do
   nosso `CardSmartTef`). Estado `PDT`: aguardando.
3. O cliente passa o cartão. O Smart TEF chama o **nosso webhook** com o card
   em `CNC` (concluído).
4. O StarChef **consulta** o card (`POST /pooling/order/get`) e só então lança o
   recebimento: forma "Cartao de credito", subtipo crédito, NSU, autorização,
   bandeira e adquirente em `metadata`. O pedido fica pago.

Estorno: **Pedir estorno** (gerente) manda `estornar` → `SOL_EST`. Quem estorna
é a maquininha; quando o webhook traz `EST`, o recebimento é cancelado
(`cancel_payment`) e o pedido volta a aberto. PIX o Smart TEF não estorna
(`PIX_REFUND_NOT_SUPPORTED`): a tela mostra o motivo.

### 6.2 Regras (e o porquê)

- **O corpo do webhook não lança dinheiro.** Lança a CONSULTA feita por nós.
  Um aviso forjado ou velho (fora de ordem) não paga pedido. O webhook ainda
  exige o segredo no endereço E no `Authorization` (`authorization_token`
  configurado pelo botão).
- **Um recebimento por card.** O `Payment` nasce com UUID fixo
  (`uuid5("smarttef:<identificador>")`): webhook repetido, consulta agendada e
  botão Consultar chegam ao mesmo recebimento.
- **Uma cobrança aguardando por pedido.** Trava do pedido + índice único
  condicional (`smarttef_uma_cobranca_aguardando_por_pedido`). A segunda é 409.
- **Operação do ERP não dispara webhook** (documentação deles): cancelar e
  pedir estorno mudam o estado aqui mesmo.
- **Caixa:** com o caixa de quem cobrou aberto, o recebimento entra nele (o
  fechamento lista todas as formas). Sem caixa aberto, entra sem gaveta —
  cartão não passa pela gaveta, e recusar seria perder um dinheiro já cobrado.
- **Cobrou, mas não entrou** (pedido já pago por outro meio, forma sem
  correspondência): o card fica `CNC` sem recebimento e com o motivo. Estorne
  na maquininha ou lance à mão.
- **Webhook que não chegou:** a tarefa `poscontrole.smarttef_consultar` (2 min)
  consulta os cards em andamento de até 24h.
- **Valor:** `Decimal` até a fronteira do JSON; o Smart TEF pede número com 2
  casas, e o `float` só nasce em `em_reais`, já arredondado.
- **Impressão:** o cupom do pedido (`_customer_receipt_text`, 42 colunas) vira
  PNG 1 bit de 450px; acima de 2000px de altura vai em partes. A fonte é a
  DejaVu Sans Mono (`fonts-dejavu-core` no Dockerfile do backend).

### 6.3 Configurar

1. Edite a integração do restaurante e preencha a seção Smart TEF: token da
   loja, Gateway Token e, opcional, o serial da maquininha padrão.
2. **Formas do Smart TEF** (opcional), pelo nome:
   `{"CREDIT": "Cartao de credito", "DEBIT": "Cartao de debito", "PIX": "PIX"}`.
   Sem o mapa vale a única forma do tipo certo; com duas formas de cartão (o
   padrão da loja nova), o mapa é necessário para crédito e débito.
3. Menu "…": **Testar Smart TEF** e **Configurar webhook do Smart TEF**. O
   endereço vai para o Smart TEF junto com o Bearer; não precisa copiar.
4. Acompanhe em **Gestão → Maquininha (Smart TEF)**.

Quem usa: cobrar e imprimir, caixa para cima; pedir estorno, gerente para
cima; configurar, administrador.

Os dois endereços de API só aceitam HTTPS e o domínio oficial
(`poscontrole.com.br` e `smarttef.mobi`, em `enderecos.py`): quem chama é o
servidor, e um endereço livre deixaria um cadastro alcançar a rede interna. Se
o fornecedor mudar de domínio, é lá que se acrescenta.

### 6.4 O que ainda falta (Smart TEF)

- **Homologar com uma loja real.** Testado com um Smart TEF falso que segue a
  documentação (servidor HTTP de verdade, webhook disparado). Falta conferir
  com eles: se o `payment_value` vem em reais (assumido) e o formato exato do
  corpo do webhook de impressão.
- **`PARTIAL_PAG` / `PARTIAL_EST`:** a documentação não explica. Hoje
  `PARTIAL_PAG` fica em andamento e não lança nada; `PARTIAL_EST` só atualiza o
  card.
- **Reenvio do webhook** (`/commands/webhook/send`): não usado — a consulta
  agendada já cobre o aviso perdido.
