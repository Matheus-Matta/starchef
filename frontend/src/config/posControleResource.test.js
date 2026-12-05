import { describe, expect, it } from "vitest";

import { resources } from "./resources";
import { resumirTabela, resumirTabelas } from "./posControleResource";

describe("integração POS Controle", () => {
  it("resume a tabela de códigos da POS no formato id=nome", () => {
    // O formato vem da documentação da POS: cada linha embrulhada numa chave.
    const formas = [
      { ProductType: { PaymentTypesID: "1", StatusID: "1", Name: "Dinheiro" } },
      { ProductType: { PaymentTypesID: "3", StatusID: "1", Name: "Cartão" } },
    ];
    expect(resumirTabela(formas)).toBe("1=Dinheiro, 3=Cartão");
  });

  it("mostra traço para a tabela que não veio, sem quebrar o aviso", () => {
    expect(resumirTabelas({ status: [{ Product: { StatusID: "1", Name: "Ativo" } }] }))
      .toBe("Status: 1=Ativo · Tipos de produto: - · Unidades: - · Formas de pagamento: -");
  });

  it("os dois cadastros estão registrados, e só o com erro reprocessa", () => {
    const vendas = resources.find((r) => r.name === "vendas-poscontrole");
    expect(resources.some((r) => r.name === "integracao-poscontrole")).toBe(true);
    const reprocessar = vendas.pro.rowActions.find((a) => a.key === "reprocessar");
    expect(reprocessar.visible({ situacao: "erro" })).toBe(true);
    expect(reprocessar.visible({ situacao: "importada" })).toBe(false);
  });
});
