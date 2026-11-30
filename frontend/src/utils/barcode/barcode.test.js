import { describe, expect, it } from "vitest";
import { CODE128_PATTERNS, code128Values, encodeCode128 } from "./code128";
import { encodeEan, gtinCheckDigit, isValidGtin } from "./ean";
import { barcodeSvg, encodeProductBarcode } from "./svg";

describe("EAN", () => {
  it("calcula o dígito verificador GS1 igual ao backend", () => {
    // Defeito que impede: etiqueta com dígito errado, que o leitor recusa no caixa.
    expect(gtinCheckDigit("789100010010")).toBe("3");
    expect(gtinCheckDigit("9638507")).toBe("4");
    expect(isValidGtin("7891000100103")).toBe(true);
    expect(isValidGtin("7891000100104")).toBe(false);
  });

  it("monta o EAN-13 com guardas e paridade do primeiro dígito", () => {
    const ean = encodeEan("7891000100103");
    expect(ean.type).toBe("EAN-13");
    expect(ean.modules).toHaveLength(95);
    expect(ean.modules.slice(0, 3)).toBe("101");
    expect(ean.modules.slice(45, 50)).toBe("01010");
    expect(ean.modules.slice(-3)).toBe("101");
    // 1º dígito 7 => paridade LGLGLG: o "8" sai em L, o "9" sai em G.
    expect(ean.modules.slice(3, 10)).toBe("0110111");
    expect(ean.modules.slice(10, 17)).toBe("0010111");
    // Lado direito em R: o 1º da direita é "1" = 1100110.
    expect(ean.modules.slice(50, 57)).toBe("1100110");
    expect(ean.digits.map((d) => d.ch).join("")).toBe("7891000100103");
  });

  it("aceita EAN-8 e UPC-A e recusa código com verificador errado", () => {
    expect(encodeEan("96385074").modules).toHaveLength(67);
    expect(encodeEan("036000291452").text).toBe("0036000291452");
    expect(encodeEan("7891000100104")).toBeNull();
    expect(encodeEan("ABC")).toBeNull();
  });
});

describe("Code 128", () => {
  it("toda largura da tabela soma 11 módulos (parada soma 13)", () => {
    // Um dígito trocado na tabela gera código que nenhum leitor lê.
    CODE128_PATTERNS.forEach((p, i) => {
      const soma = [...p].reduce((a, c) => a + Number(c), 0);
      expect(soma, `símbolo ${i}`).toBe(i === 106 ? 13 : 11);
    });
    expect(CODE128_PATTERNS).toHaveLength(107);
  });

  it("usa o conjunto C para números e B para texto, com verificador módulo 103", () => {
    expect(code128Values("123456")).toEqual([105, 12, 34, 56, (105 + 12 + 34 * 2 + 56 * 3) % 103, 106]);
    const b = code128Values("PRD-A1");
    expect(b[0]).toBe(104);
    expect(b.slice(1, -2)).toEqual([..."PRD-A1"].map((c) => c.charCodeAt(0) - 32));
  });

  it("troca para C no meio quando há uma sequência longa de dígitos ímpar", () => {
    const v = code128Values("AB12345");
    // A, B, "1" ainda em B, troca para C, pares 23 e 45.
    expect(v.slice(0, 7)).toEqual([104, 33, 34, 17, 99, 23, 45]);
  });

  it("recusa caractere fora do ASCII em vez de imprimir código ilegível", () => {
    expect(encodeCode128("AÇÚCAR")).toBeNull();
  });
});

describe("escolha do código do produto", () => {
  it("segue a ordem em que o PDV procura: EAN válido, EAN livre, código interno", () => {
    expect(encodeProductBarcode({ ean: "7891000100103", internal_code: "X" }).type).toBe("EAN-13");
    expect(encodeProductBarcode({ ean: "BAL123", internal_code: "X" }).text).toBe("BAL123");
    expect(encodeProductBarcode({ ean: "", internal_code: "PRD-9F2A1C" }).text).toBe("PRD-9F2A1C");
    expect(encodeProductBarcode({ ean: "", internal_code: "" })).toBeNull();
  });

  it("escapa o texto do código no SVG", () => {
    expect(barcodeSvg(encodeCode128('A"<B'))).toContain('aria-label="A&quot;&lt;B"');
  });
});
