/**
 * A integração com a POS Controle: o cadastro (um por restaurante) e as
 * vendas que chegaram dela. Ver docs/INTEGRACAO_POSCONTROLE.md.
 */

import { posControleAjuda } from "./posControleAjuda";
import { smartTefAcoes, smartTefCampos } from "./posControleSmartTef";
import {
  integracaoConfigurada,
  resumirSincronizacao,
  resumirTabelas,
  resumirV3New,
} from "./posControleResumos";

export {
  integracaoConfigurada,
  resumirSincronizacao,
  resumirTabela,
  resumirTabelas,
  resumirV3New,
} from "./posControleResumos";
export { smartTefCards } from "./posControleSmartTef";

const SITUACAO_LABELS = { importada: "Importada", erro: "Com erro", cancelada: "Cancelada na POS" };
const SECAO_ACESSO = "Acesso à POS Controle";
const SECAO_ENVIO = "Produtos enviados";
const SECAO_VENDAS = "Vendas recebidas";
const SECAO_V3 = "V3New: pedidos e impressão";

export const posControleIntegracao = {
  name: "integracao-poscontrole",
  title: "Integração POS Controle",
  endpoint: "/integrations/poscontrole/",
  globalScope: true,
  pro: {
    ajuda: posControleAjuda,
    rowActions: [
      {
        key: "sincronizar-produtos",
        label: "Sincronizar produtos",
        icon: "pi pi-sync",
        // Botão na própria linha, não escondido no menu "...".
        inline: true,
        type: "post-detail",
        action: "sincronizar-produtos",
        visible: integracaoConfigurada,
        confirmMessage:
          "Enviar todos os produtos deste restaurante à POS Controle? O que já existe lá (mesmo código interno ou código de barras) é atualizado; o que não existe é criado.",
        confirmAcceptLabel: "Sincronizar",
        successSummary: () => "Produtos sincronizados",
        successDetail: resumirSincronizacao,
        errorSummary: "Não foi possível sincronizar os produtos",
      },
      {
        key: "testar",
        label: "Testar conexão",
        icon: "pi pi-bolt",
        type: "post-detail",
        action: "testar",
        confirmMessage: "Entrar na POS Controle com estas credenciais e trazer os códigos da loja?",
        confirmAcceptLabel: "Testar",
        successSummary: () => "Conexão OK",
        successDetail: (data) => resumirTabelas(data.tabelas),
        errorSummary: "A POS Controle recusou a conexão",
      },
      {
        key: "enviar-catalogo",
        label: "Enviar produtos agora",
        icon: "pi pi-upload",
        type: "post-detail",
        action: "enviar-catalogo",
        confirmMessage: "Enviar à POS Controle os produtos deste restaurante que mudaram desde o último envio?",
        confirmAcceptLabel: "Enviar",
        successSummary: () => "Produtos enviados",
        successDetail: (data) =>
          `${data.produtos} produto(s) e ${data.grupos} grupo(s) enviados; ${data.sem_mudanca} sem mudança.`,
        errorSummary: "Não foi possível enviar os produtos",
      },
      {
        key: "testar-v3new",
        label: "Testar V3New (pedidos e impressão)",
        icon: "pi pi-print",
        type: "post-detail",
        action: "testar-v3new",
        visible: integracaoConfigurada,
        confirmMessage:
          "Ler na V3New os pedidos do cardápio e a fila de impressão desta loja? Só lê: nada é criado nem alterado na POS. A resposta fica guardada na integração.",
        confirmAcceptLabel: "Testar",
        successSummary: () => "Resposta da V3New guardada",
        successDetail: resumirV3New,
        errorSummary: "Não foi possível ler a V3New",
      },
      {
        key: "buscar-vendas",
        label: "Buscar vendas agora",
        icon: "pi pi-download",
        type: "post-detail",
        action: "buscar-vendas",
        confirmMessage: "Consultar agora as vendas novas da POS Controle?",
        confirmAcceptLabel: "Buscar",
        successSummary: () => "Busca concluída",
        successDetail: (data) =>
          `${data.importadas} venda(s) importada(s), ${data.com_erro} com erro, ${data.canceladas ?? 0} cancelada(s) na POS.`,
        successSeverity: (data) => (data.com_erro ? "warn" : "success"),
        errorSummary: "Não foi possível buscar as vendas",
      },
      {
        key: "novo-token",
        label: "Gerar novo endereço do webhook",
        icon: "pi pi-refresh",
        type: "post-detail",
        action: "novo-token",
        confirmMessage:
          "O endereço atual do webhook para de funcionar na hora. Use se ele vazou, e passe o novo à POS Controle.",
        confirmAcceptLabel: "Gerar",
        successSummary: () => "Novo endereço gerado",
        successDetail: (data) => data.url_do_webhook,
      },
      ...smartTefAcoes,
    ],
  },
  columns: [
    { key: "restaurant_name", label: "Restaurante" },
    { key: "usuario", label: "Usuário POS" },
    { key: "ativa", label: "Ativa", type: "boolean" },
    { key: "url_do_webhook", label: "Endereço do webhook" },
    { key: "vendas_buscadas_ate", label: "Vendas lidas até", type: "date" },
    { key: "ultimo_envio_em", label: "Último envio de produtos", type: "date" },
    { key: "ultimo_erro", label: "Último erro" },
  ],
  formFields: [
    { name: "restaurant", label: "Restaurante", type: "remote-dropdown", endpoint: "/restaurants/", optionLabel: "trade_name", optionValue: "id", required: true, globalScope: true, section: SECAO_ACESSO, hint: "Cada loja da POS Controle tem o próprio login: uma integração por restaurante." },
    { name: "usuario", label: "Usuário da API", type: "text", maxlength: 120, section: SECAO_ACESSO },
    { name: "senha", label: "Senha da API", type: "password", configuredField: "senha_configurada", section: SECAO_ACESSO, hint: "Digite apenas para trocar." },
    { name: "chave_da_assinatura", label: "Chave da assinatura (Ocp-Apim-Subscription-Key)", type: "password", configuredField: "chave_configurada", full: true, section: SECAO_ACESSO, hint: "Fica no perfil do portal de API da POS Controle." },
    { name: "url_base", label: "Endereço da API (produtos e vendas)", type: "text", default: "https://api.poscontrole.com.br/v2New", full: true, section: SECAO_ACESSO, hint: "V2New é a versão mais nova de produtos e vendas. A V3New (pedidos e impressão) usa o mesmo endereço trocando só o final." },
    { name: "operador", label: "Operador dos pedidos importados", type: "remote-dropdown", endpoint: "/users/", optionLabel: "username", optionValue: "id", globalScope: true, section: SECAO_ACESSO, hint: "Quem assina os pedidos que vierem da POS. Em branco: quem salvou." },
    { name: "ativa", label: "Integração ativa", type: "boolean", default: false, section: SECAO_ACESSO },
    { name: "status_ativo", label: "StatusID de produto ativo", type: "text", default: "1", section: SECAO_ENVIO, hint: "Use \"Testar conexão\" para ver os códigos da sua loja." },
    { name: "status_inativo", label: "StatusID de produto inativo", type: "text", default: "2", section: SECAO_ENVIO },
    { name: "tipo_de_produto", label: "ProductTypeID", type: "text", default: "1", section: SECAO_ENVIO },
    { name: "unidades", label: "Unidades (StarChef → UnitTypeID)", type: "json", default: { UN: "1", KG: "2" }, full: true, rows: 3, section: SECAO_ENVIO, hint: "UN para produto por unidade, KG para produto vendido por quilo." },
    { name: "buscar_vendas", label: "Buscar vendas a cada 2 minutos", type: "boolean", default: true, section: SECAO_VENDAS, hint: "Rede de segurança do webhook: a venda já importada não entra de novo." },
    { name: "enviar_para_cozinha", label: "Mandar os pedidos para a cozinha", type: "boolean", default: true, section: SECAO_VENDAS },
    { name: "formas_de_pagamento", label: "Formas de pagamento (PaymentTypeID → forma do StarChef)", type: "json", default: {}, full: true, rows: 5, section: SECAO_VENDAS, hint: "Pelo NOME da forma. Ex.: {\"1\": \"Dinheiro\", \"3\": {\"forma\": \"Cartao de credito\", \"cartao\": \"credit\"}}. Venda com forma fora deste mapa fica com erro até você incluir." },
    { name: "amostras_v3", label: "Última resposta da V3New", type: "json", readonly: true, full: true, rows: 6, section: SECAO_V3, hint: "Preenchido pelo \"Testar V3New\". A documentação da V3New não mostra o formato dos pedidos: esta resposta da sua loja é o que permite montar o envio para impressão." },
    ...smartTefCampos,
  ],
};

export const posControleVendas = {
  name: "vendas-poscontrole",
  title: "Vendas da POS Controle",
  endpoint: "/integrations/poscontrole/vendas/",
  pro: {
    ajuda: posControleAjuda,
    defaultOrdering: "-created_at",
    filterFields: [
      { name: "situacao", label: "Situação", compact: true, options: Object.entries(SITUACAO_LABELS).map(([value, label]) => ({ value, label })) },
    ],
    rowActions: [
      {
        key: "reprocessar",
        label: "Reprocessar",
        icon: "pi pi-replay",
        type: "post-detail",
        action: "reprocessar",
        confirmMessage: "Tentar importar esta venda de novo (depois de corrigir o cadastro)?",
        confirmAcceptLabel: "Reprocessar",
        successSummary: (data) => (data.situacao === "importada" ? "Venda importada" : "A venda continua com erro"),
        successDetail: (data) => data.erro || `Pedido #${data.pedido_numero}.`,
        successSeverity: (data) => (data.situacao === "importada" ? "success" : "warn"),
        visible: (row) => row.situacao === "erro",
      },
    ],
  },
  columns: [
    { key: "venda_id", label: "Venda (SaleID)" },
    { key: "situacao_label", label: "Situação" },
    { key: "pedido_numero", label: "Pedido" },
    { key: "total", label: "Total", type: "money", align: "right" },
    // Negativo entrou como desconto, positivo como taxa de serviço.
    { key: "ajuste", label: "Ajuste", type: "money", align: "right" },
    { key: "erro", label: "Motivo" },
    { key: "origem_label", label: "Chegou por" },
    { key: "tentativas", label: "Tentativas", align: "right" },
    { key: "created_at", label: "Recebida em", type: "date" },
  ],
};
