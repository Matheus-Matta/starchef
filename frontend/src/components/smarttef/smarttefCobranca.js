/**
 * Regras da tela de cobrança na maquininha (Smart TEF), fora do componente
 * para serem testadas. O backend é quem decide; aqui só o que a tela mostra.
 */

export const FORMAS = [
  { value: "OTHERS", label: "O cliente escolhe na maquininha" },
  { value: "CREDIT", label: "Crédito" },
  { value: "DEBIT", label: "Débito" },
  { value: "PIX", label: "PIX" },
  { value: "VOUCHER", label: "Voucher (vale-refeição)" },
];

// Enquanto o card está num destes, a tela continua perguntando.
const EM_ANDAMENTO = ["PDT", "PROC_PAG", "PARTIAL_PAG", "SOL_EST", "PROC_EST", "PROC"];

export function emAndamento(card) {
  return Boolean(card) && EM_ANDAMENTO.includes(card.status);
}

/** Pedido que ainda aceita cobrança: nem pago, nem cancelado/estornado. */
export function podeCobrar(pedido) {
  if (!pedido?.id) return false;
  return !["cancelled", "refunded"].includes(pedido.status) && pedido.payment_status !== "paid";
}

/** O corpo do POST `cobrar`: valor em branco = o que falta pagar. */
export function corpoDaCobranca(pedido, form) {
  const corpo = { pedido: pedido.id, forma: form.forma || "OTHERS" };
  if (form.valor !== null && form.valor !== undefined && form.valor !== "") corpo.valor = String(form.valor);
  if (corpo.forma === "CREDIT" && Number(form.parcelas) > 1) corpo.parcelas = Number(form.parcelas);
  if (form.serial_pos) corpo.serial_pos = form.serial_pos;
  return corpo;
}

/** A mensagem de quando a cobrança terminou (ou parou). */
export function desfecho(card) {
  if (card.status === "CNC" && card.pagamento) {
    return { severity: "success", summary: "Pagamento recebido", detail: "A maquininha aprovou e o recebimento entrou no pedido." };
  }
  if (card.status === "CNC") {
    return { severity: "warn", summary: "A maquininha cobrou, mas o recebimento não entrou", detail: card.motivo };
  }
  if (card.status === "REJ_PAG") return { severity: "error", summary: "Pagamento recusado na maquininha", detail: card.motivo };
  if (card.status === "CAN_ERP") return { severity: "info", summary: "Cobrança cancelada", detail: "" };
  return { severity: "info", summary: card.status_label || card.status, detail: card.motivo };
}
