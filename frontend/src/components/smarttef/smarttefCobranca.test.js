import { describe, expect, it } from "vitest";

import { corpoDaCobranca, desfecho, emAndamento, podeCobrar } from "./smarttefCobranca";

describe("cobrança na maquininha", () => {
  it("só oferece cobrar pedido em aberto", () => {
    expect(podeCobrar({ id: "1", status: "open", payment_status: "pending" })).toBe(true);
    expect(podeCobrar({ id: "1", status: "closed", payment_status: "paid" })).toBe(false);
    expect(podeCobrar({ id: "1", status: "cancelled", payment_status: "pending" })).toBe(false);
  });

  it("valor em branco vai sem valor (o backend cobra o que falta) e parcela só no crédito", () => {
    expect(corpoDaCobranca({ id: "p" }, { forma: "DEBIT", valor: "", parcelas: 3 })).toEqual({ pedido: "p", forma: "DEBIT" });
    expect(corpoDaCobranca({ id: "p" }, { forma: "CREDIT", valor: 12.3, parcelas: 3, serial_pos: "PB1" }))
      .toEqual({ pedido: "p", forma: "CREDIT", valor: "12.3", parcelas: 3, serial_pos: "PB1" });
  });

  it("continua perguntando enquanto a maquininha não respondeu", () => {
    expect(emAndamento({ status: "PDT" })).toBe(true);
    expect(emAndamento({ status: "CNC" })).toBe(false);
  });

  it("cobrou sem lançar o recebimento é aviso com o motivo, não sucesso", () => {
    expect(desfecho({ status: "CNC", pagamento: "x" }).severity).toBe("success");
    const aviso = desfecho({ status: "CNC", pagamento: null, motivo: "O pedido já foi pago." });
    expect(aviso.severity).toBe("warn");
    expect(aviso.detail).toContain("já foi pago");
  });
});
