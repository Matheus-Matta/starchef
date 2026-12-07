/**
 * Smart TEF (maquininha): a seção do cadastro da integração, os botões dela e
 * a lista de cards. Ver docs/INTEGRACAO_POSCONTROLE.md §6.
 */

export const SECAO_SMARTTEF = "Smart TEF: cobrar e imprimir na maquininha";

export const smartTefConfigurado = (row) => Boolean(row?.smarttef_configurado);

export const smartTefCampos = [
  { name: "smarttef_token", label: "Token da loja no Smart TEF", type: "password", configuredField: "smarttef_configurado", full: true, section: SECAO_SMARTTEF, hint: "O Bearer da loja, fornecido pelo Smart TEF. Digite apenas para trocar." },
  { name: "smarttef_chave", label: "Gateway Token (ocp-apim-subscription-key)", type: "password", configuredField: "smarttef_configurado", full: true, section: SECAO_SMARTTEF },
  { name: "smarttef_serial_pos", label: "Maquininha padrão (serial do POS)", type: "text", maxlength: 40, section: SECAO_SMARTTEF, hint: "Em branco: a cobrança aparece em qualquer maquininha da loja." },
  { name: "smarttef_url", label: "Endereço da API do Smart TEF", type: "text", default: "https://api.smarttef.mobi", section: SECAO_SMARTTEF },
  { name: "smarttef_formas", label: "Formas do Smart TEF (tipo → forma do StarChef)", type: "json", default: {}, full: true, rows: 4, section: SECAO_SMARTTEF, hint: "Opcional. Ex.: {\"CREDIT\": \"Cartao de credito\", \"DEBIT\": \"Cartao de debito\", \"PIX\": \"PIX\"}. Sem o mapa vale a única forma do tipo certo." },
  { name: "url_do_webhook_smarttef", label: "Endereço do webhook do Smart TEF", type: "text", readonly: true, full: true, section: SECAO_SMARTTEF, hint: "Não precisa copiar: o botão Configurar webhook do Smart TEF manda este endereço para eles." },
];

export const smartTefAcoes = [
  {
    key: "configurar-smarttef",
    label: "Configurar webhook do Smart TEF",
    icon: "pi pi-link",
    type: "post-detail",
    action: "configurar-smarttef",
    visible: smartTefConfigurado,
    confirmMessage: "Mandar ao Smart TEF o endereço para onde a maquininha avisa os pagamentos e impressões?",
    confirmAcceptLabel: "Configurar",
    successSummary: () => "Webhook do Smart TEF configurado",
    successDetail: (data) => data.url,
    errorSummary: "O Smart TEF recusou a configuração",
  },
  {
    key: "testar-smarttef",
    label: "Testar Smart TEF",
    icon: "pi pi-credit-card",
    type: "post-detail",
    action: "testar-smarttef",
    visible: smartTefConfigurado,
    confirmMessage: "Entrar no Smart TEF com estas credenciais? Só lista as cobranças das últimas 24h; nada é cobrado.",
    confirmAcceptLabel: "Testar",
    successSummary: () => "Smart TEF OK",
    successDetail: (data) => `${data.cobrancas_24h} cobrança(s) nas últimas 24h.`,
    errorSummary: "O Smart TEF recusou a conexão",
  },
];

const STATUS = { PDT: "Aguardando", CNC: "Pago / concluído", REJ_PAG: "Recusado", CAN_ERP: "Cancelado aqui", SOL_EST: "Estorno pedido", EST: "Estornado", IMP: "Impresso" };

export const smartTefCards = {
  name: "maquininha-smarttef",
  title: "Maquininha (Smart TEF)",
  endpoint: "/integrations/poscontrole/smarttef/cards/",
  pro: {
    defaultOrdering: "-created_at",
    filterFields: [
      { name: "tipo", label: "Tipo", compact: true, options: [{ value: "PAYMENT", label: "Cobrança" }, { value: "PRINT", label: "Impressão" }] },
      { name: "status", label: "Situação", compact: true, options: Object.entries(STATUS).map(([value, label]) => ({ value, label })) },
    ],
    rowActions: [
      { key: "consultar", label: "Consultar na maquininha", icon: "pi pi-refresh", type: "post-detail", action: "consultar", successSummary: (data) => data.status_label, successDetail: (data) => data.motivo || "" },
      { key: "cancelar", label: "Cancelar cobrança", icon: "pi pi-times", type: "post-detail", action: "cancelar", visible: (row) => row.tipo === "PAYMENT" && row.status === "PDT", confirmMessage: "Tirar esta cobrança da maquininha?", confirmAcceptLabel: "Cancelar cobrança", successSummary: () => "Cobrança cancelada" },
      { key: "estornar", label: "Pedir estorno", icon: "pi pi-undo", type: "post-detail", action: "estornar", visible: (row) => row.tipo === "PAYMENT" && row.status === "CNC", confirmMessage: "Pedir o estorno desta cobrança? Quem estorna é a maquininha: o recebimento é cancelado aqui quando ela confirmar. PIX não estorna pelo Smart TEF.", confirmAcceptLabel: "Pedir estorno", successSummary: () => "Estorno pedido à maquininha" },
    ],
  },
  columns: [
    { key: "tipo_label", label: "Tipo" },
    { key: "pedido_numero", label: "Pedido" },
    { key: "valor", label: "Valor", type: "money", align: "right" },
    { key: "status_label", label: "Situação" },
    { key: "motivo", label: "Motivo" },
    { key: "serial_pos", label: "Maquininha" },
    { key: "identificador", label: "Identificador" },
    { key: "created_at", label: "Enviado em", type: "date" },
  ],
};
