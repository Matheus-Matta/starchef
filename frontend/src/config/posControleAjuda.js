/**
 * O "Como configurar" da integração POS Controle (botão na lista e no
 * formulário). Os nomes de botões e campos aqui são os da tela: mudou um
 * rótulo em `posControleResource.js`, revise o texto que o cita.
 */
export const posControleAjuda = {
  botao: "Como configurar",
  titulo: "Integração POS Controle: como configurar e como funciona",
  resumo:
    "A integração manda os seus produtos para as maquininhas da POS Controle e traz de volta, como pedidos pagos, as vendas feitas nelas.",
  secoes: [
    {
      titulo: "O que ela faz sozinha",
      itens: [
        "Produtos: a cada 15 minutos envia o que mudou (nome, preço, código, código de barras e dados fiscais). Produto inativo ou apagado aqui fica inativo na POS.",
        "Vendas: a cada 2 minutos busca as vendas novas. Cada uma vira um pedido pago: baixa o estoque, vai para a cozinha e entra nos relatórios.",
        "A venda da POS não entra na gaveta de nenhum caixa e não gera outra NFC-e — quem cobrou e emitiu a nota foi a POS.",
        "Venda cancelada na POS é cancelada e estornada aqui também.",
      ],
    },
    {
      titulo: "Antes de começar, tenha em mãos",
      itens: [
        "O usuário e a senha da API da sua loja (quem fornece é a POS Controle).",
        "A chave da assinatura (Ocp-Apim-Subscription-Key): fica no seu perfil do portal de API da POS Controle.",
        "Os produtos com código interno preenchido: é por ele que a POS e o StarChef reconhecem o mesmo produto.",
      ],
    },
    {
      titulo: "Passo a passo",
      passos: [
        "Clique em Novo, escolha o restaurante e preencha usuário, senha e chave da assinatura. Salve. (É uma integração por restaurante: cada loja da POS tem o próprio login.)",
        "Na lista, abra o menu \"…\" da linha e clique em Testar conexão. Aparecem os códigos da sua loja, por exemplo: \"Formas de pagamento: 1=Dinheiro, 3=Crédito\".",
        "Edite a integração e preencha Formas de pagamento, ligando cada código da POS a uma forma do StarChef pelo NOME (veja o exemplo abaixo).",
        "Escolha o Operador dos pedidos importados (quem assina esses pedidos, por exemplo o gerente), marque Integração ativa e salve.",
        "Clique no botão Sincronizar produtos (ícone de setas, na própria linha). O produto que já existe na POS com o mesmo código interno ou código de barras é atualizado; o que não existe é criado.",
        "Pronto. Acompanhe as vendas em Gestão → Vendas da POS Controle.",
      ],
    },
    {
      titulo: "Exemplo do campo Formas de pagamento",
      texto:
        "O código 1 da POS vira \"Dinheiro\" e o 3 vira \"Cartao de credito\". Para cartão, \"cartao\" diz se é credit (crédito) ou debit (débito). Os nomes são os das formas cadastradas no restaurante.",
      exemplo: '{\n  "1": "Dinheiro",\n  "3": { "forma": "Cartao de credito", "cartao": "credit" }\n}',
    },
    {
      titulo: "Quando a POS cobrou diferente do StarChef",
      itens: [
        "Cobrou MENOS: o pedido entra com desconto da diferença. Ex.: o X-Burger custa R$ 25,00 aqui e a POS cobrou R$ 22,50 → desconto de R$ 2,50.",
        "Cobrou MAIS: o pedido entra com taxa de serviço da diferença. Ex.: R$ 25,00 aqui e R$ 27,50 na POS (os 10% do garçom) → taxa de R$ 2,50.",
        "Nos dois casos a diferença aparece na coluna Ajuste, em Vendas da POS Controle.",
      ],
    },
    {
      titulo: "Venda com erro",
      itens: [
        "Produto sem correspondência: a POS vendeu um código interno que não existe aqui. Cadastre ou corrija o código e clique em Reprocessar na venda.",
        "Forma de pagamento sem correspondência: inclua o código dela em Formas de pagamento e clique em Reprocessar.",
        "A venda com erro não some: fica na lista com o motivo até ser reprocessada.",
      ],
    },
    {
      titulo: "Webhook (opcional)",
      texto:
        "A API pública da POS Controle não tem webhook; por isso a busca a cada 2 minutos já traz tudo sozinha. Se o suporte deles combinar com você de avisar cada venda na hora, passe a eles o Endereço do webhook que aparece na lista. Se esse endereço vazar, use Gerar novo endereço do webhook no menu \"…\".",
    },
    {
      titulo: "Versões da API: V2New e V3New",
      itens: [
        "Produtos e vendas usam a V2New (a mais nova para isso). O endereço padrão já vem certo: https://api.poscontrole.com.br/v2New.",
        "A V3New é outra parte da POS: pedidos, cardápio e impressão. Ela não tem produtos nem vendas.",
        "A documentação da V3New não mostra o formato dos pedidos. Clique em Testar V3New (pedidos e impressão), no menu \"…\": ele só LÊ a sua loja e guarda a resposta em \"Última resposta da V3New\". É com ela que o envio para impressão pode ser montado.",
      ],
    },
    {
      titulo: "Maquininha (Smart TEF): cobrar e imprimir pelo StarChef",
      passos: [
        "Peça ao Smart TEF o token da loja e o Gateway Token. Edite a integração e preencha a seção Smart TEF (o serial da maquininha é opcional). Salve.",
        "No menu \"…\", clique em Testar Smart TEF e depois em Configurar webhook do Smart TEF: é assim que a maquininha passa a avisar o StarChef.",
        "No pedido (Gestão → Pedidos → abrir), use Cobrar na maquininha. O cartão é passado lá; quando ela aprova, o recebimento entra sozinho no pedido. Ex.: pedido de R$ 25,00, valor em branco → a maquininha cobra R$ 25,00.",
        "Imprimir na maquininha manda o cupom do pedido para a impressora dela.",
        "Acompanhe tudo em Gestão → Maquininha (Smart TEF): cobrança recusada, cancelada ou estornada aparece lá com o motivo.",
      ],
    },
    {
      titulo: "Importante",
      itens: [
        "Configure só no painel da nuvem (o online). Ligada também no servidor da loja, cada venda seria buscada duas vezes.",
        "Se algo der errado com a POS (senha trocada, POS fora do ar), o motivo aparece na coluna Último erro da lista.",
        "Só entra como paga a venda com SaleStatus 1 (\"Venda\", o único código que a POS documenta). Outro código fica em Vendas da POS Controle, com erro e o motivo.",
      ],
    },
  ],
};
