/**
 * O próximo passo para obter o XML de uma nota de entrada.
 *
 * Ciência vencida não é beco sem saída: a Confirmação (se a mercadoria chegou)
 * e a importação do arquivo continuam valendo.
 */
export const XML_ACTIONS = {
  science: { label: "Dar Ciência", icon: "pi pi-bolt", title: "Informar à SEFAZ que a loja soube da nota (210210) e baixar o XML" },
  confirm: { label: "Confirmar e baixar XML", icon: "pi pi-verified", title: "O prazo da ciência terminou. Se recebeu a mercadoria, confirme a operação (210200)" },
  fetch: { label: "Baixar XML", icon: "pi pi-cloud-download", title: "Buscar o XML completo na SEFAZ" },
  import: { label: "Importar XML", icon: "pi pi-upload", title: "A SEFAZ não entrega mais este XML: use o arquivo do fornecedor" },
};

const COM_XML_LIBERADO = ["science_registered", "confirmed", "final_manifestation_exists"];

export function isCancelled(row) {
  return row?.fiscal_status === "CANCELLED" || row?.status === "cancelled";
}

export function hasFullXml(row) {
  return row?.xml_status === "full_xml_available" || Boolean(row?.items_count);
}

/** A chave de `XML_ACTIONS`, ou `null` quando não há o que buscar. */
export function xmlActionOf(row) {
  if (!row || isCancelled(row) || hasFullXml(row)) return null;
  if (row.xml_status === "distribution_expired") return "import";
  if (COM_XML_LIBERADO.includes(row.manifestation_situation)) return "fetch";
  if (row.manifestation_situation && row.manifestation_situation !== "pending") return "import";
  return row.science_status === "deadline_expired" ? "confirm" : "science";
}

export const MANIFESTATION_LABELS = {
  pending: "Aguardando manifestação",
  science_registered: "Ciência registrada",
  confirmed: "Operação confirmada",
  unknown_operation: "Operação desconhecida",
  operation_not_performed: "Operação não realizada",
  final_manifestation_exists: "Já manifestada em outro sistema",
  confirmed_by_deadline: "Confirmação presumida pelo prazo",
};

export const XML_LABELS = {
  summary_only: "Somente resumo",
  full_xml_pending: "Aguardando a SEFAZ liberar",
  full_xml_available: "XML completo disponível",
  full_xml_error: "Falha no download",
  distribution_expired: "Prazo de download encerrado",
};

/** "vence em 4 dias (24/12/2026)" · "terminou em 24/12/2026". */
export function deadlineText(window, formatDate, estimated = false) {
  if (!window) return "—";
  const data = formatDate(window.deadline);
  const texto = window.expired
    ? `terminou em ${data}`
    : window.days_left === 0
      ? `vence hoje (${data})`
      : `vence em ${window.days_left} dia${window.days_left === 1 ? "" : "s"} (${data})`;
  return estimated ? `${texto} — estimado pela emissão` : texto;
}
