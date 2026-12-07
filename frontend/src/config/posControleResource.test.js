import { describe, expect, it } from "vitest";

import { resources } from "./resources";
import {
  integracaoConfigurada,
  posControleIntegracao,
  posControleVendas,
  resumirSincronizacao,
  resumirTabela,
  resumirTabelas,
  resumirV3New,
} from "./posControleResource";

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

describe("botão Sincronizar produtos", () => {
  const botao = posControleIntegracao.pro.rowActions.find((acao) => acao.key === "sincronizar-produtos");

  it("fica na linha e chama a ação do backend", () => {
    expect(botao.inline).toBe(true);
    expect(botao.action).toBe("sincronizar-produtos");
  });

  it("só aparece com usuário, senha e chave preenchidos", () => {
    const completa = { usuario: "loja1", senha_configurada: true, chave_configurada: true };
    expect(integracaoConfigurada(completa)).toBe(true);
    expect(integracaoConfigurada({ ...completa, senha_configurada: false })).toBe(false);
    expect(integracaoConfigurada({ ...completa, usuario: "" })).toBe(false);
    expect(botao.visible).toBe(integracaoConfigurada);
  });

  it("conta o que foi atualizado por já existir na POS", () => {
    expect(resumirSincronizacao({ produtos: 3, grupos: 1, ja_existiam: 2 })).toContain("2 já existia");
    expect(resumirSincronizacao({ produtos: 3, grupos: 1, ja_existiam: 0 })).not.toContain("já existia");
  });
});

describe("vendas da POS Controle", () => {
  it("mostram o ajuste e filtram as canceladas na POS", () => {
    expect(posControleVendas.columns.map((c) => c.key)).toContain("ajuste");
    const situacao = posControleVendas.pro.filterFields.find((f) => f.name === "situacao");
    expect(situacao.options).toContainEqual({ value: "cancelada", label: "Cancelada na POS" });
  });
});

describe("V2New e V3New", () => {
  it("produtos e vendas saem da V2New por padrão", () => {
    const campo = posControleIntegracao.formFields.find((f) => f.name === "url_base");
    expect(campo.default).toBe("https://api.poscontrole.com.br/v2New");
  });

  it("o botão Testar V3New só lê e mostra um resumo por endpoint", () => {
    const botao = posControleIntegracao.pro.rowActions.find((a) => a.key === "testar-v3new");
    expect(botao.action).toBe("testar-v3new");
    expect(botao.visible).toBe(integracaoConfigurada);
    expect(resumirV3New({ "/poscardapio/lstPedidos": "2 registro(s)", "/prtcontrol/listPedidos": "HTTP 401" }))
      .toBe("/poscardapio/lstPedidos: 2 registro(s) · /prtcontrol/listPedidos: HTTP 401");
  });

  it("a resposta guardada aparece só para leitura", () => {
    const campo = posControleIntegracao.formFields.find((f) => f.name === "amostras_v3");
    expect(campo).toMatchObject({ type: "json", readonly: true });
  });
});
