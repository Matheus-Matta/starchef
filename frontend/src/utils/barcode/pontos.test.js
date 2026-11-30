import { describe, expect, it } from "vitest";
import { encodeCode128 } from "./code128";
import { encodeEan } from "./ean";
import { barcodeSvg, moduloDoCodigo } from "./svg";

const PONTO_203 = 25.4 / 203;
const ean = encodeEan("7891000100103");

describe("código de barras no ponto da impressora térmica", () => {
  it("cada barra tem um número inteiro de pontos da cabeça térmica", () => {
    // Defeito que impede: barra de 2,6 pontos que a impressora arredonda ora
    // para 2, ora para 3 — barras de larguras desiguais, que o leitor recusa.
    const m = moduloDoCodigo(ean, 37.6, PONTO_203);
    expect(m.pontos).toBe(2);
    expect(m.mm).toBeCloseTo(2 * PONTO_203, 6);
  });

  it("usa 3 pontos (padrão GS1) quando a etiqueta tem largura para isso", () => {
    const m = moduloDoCodigo(ean, 46.4, PONTO_203);
    expect(m.pontos).toBe(3);
    expect(m.gs1).toBe(true);
    expect(moduloDoCodigo(ean, 37.6, PONTO_203).gs1).toBe(false);
  });

  it("o SVG sai com a largura exata em mm, sem esticar", () => {
    const svg = barcodeSvg(ean, { larguraMm: 37.6, alturaMm: 9, pontoMm: PONTO_203 });
    const largura = (11 + 95 + 7) * 2 * PONTO_203;
    expect(svg).toContain(`width="${largura.toFixed(4)}mm"`);
    expect(svg).toContain(`height="9.0000mm"`);
  });

  it("o Code 128 também é medido em pontos", () => {
    const code = encodeCode128("F1");
    const m = moduloDoCodigo(code, 37.6, PONTO_203);
    expect(Number.isInteger(m.pontos)).toBe(true);
    expect(m.mm).toBeLessThanOrEqual(0.5);
  });
});
