import { describe, expect, it } from "vitest";
import { encodeCode128 } from "../barcode/code128";
import { barcodeSvg, moduloDoCodigo } from "../barcode/svg";
import { dadosDaEtiqueta, etiquetaHtml, larguraDoCodigo } from "./etiqueta";
import { modeloDoRolo } from "./rolo";

const PONTO = 25.4 / 203;
const rolo = (largura, altura) => modeloDoRolo({ largura, altura, colunas: 1 });
const promocao = { name: "Refrigerante Cola Zero Açúcar Lata 350ml Pack Promocional", ean: "7891000100103", current_price: "1234.56", compare_at_price: "1500.00", pricing_unit: "kg" };
const opcoes = { mostrarPreco: true, mostrarCodigo: true, pontoMm: PONTO };

describe("etiqueta vertical cabe na própria medida", () => {
  it("nome comprido com preço 'De' cai para uma linha na etiqueta baixa", () => {
    // Defeito que impede: nome em 2 linhas + "De" + preço + código passando
    // da altura de 25 mm — o preço saía por cima das barras.
    const baixa = etiquetaHtml(dadosDaEtiqueta(promocao), rolo(40, 25), opcoes);
    expect(baixa).toContain("-webkit-line-clamp:1");
    const semDe = etiquetaHtml(dadosDaEtiqueta({ ...promocao, compare_at_price: null }), rolo(40, 25), opcoes);
    expect(semDe).toContain("-webkit-line-clamp:2");
  });

  it("o preço encolhe para caber na largura da etiqueta estreita", () => {
    // Defeito que impede: "R$ 1.234,56/kg" vazando da borda da etiqueta de 35 mm.
    const html = etiquetaHtml(dadosDaEtiqueta(promocao), rolo(35, 50), opcoes);
    const fonte = Number(/class="etq-por" style="font-size:([\d.]+)pt"/.exec(html)[1]);
    expect(fonte).toBeLessThan(17);
    const largura = (35 - 2 * 2.2) / 0.3528; // em pt
    expect(fonte * (8 * 0.6 + 1.2 + 1.3)).toBeLessThanOrEqual(largura);
  });

  it("o código de barras usa a margem da etiqueta como zona de silêncio", () => {
    // Defeito que impede: EAN-13 de 1 ponto na etiqueta de 30 mm, quando a
    // margem em branco já serve de zona de silêncio e cabem 2 pontos.
    expect(larguraDoCodigo(rolo(30, 20), opcoes)).toBe(29);
  });
});

describe("código de barras que não cabe", () => {
  const longo = encodeCode128("PADARIA-PAO-FRANCES-0001");

  it("avisa quando nem com barras de 1 ponto o código cabe", () => {
    expect(moduloDoCodigo(longo, 29, PONTO).cabe).toBe(false);
    expect(moduloDoCodigo(longo, 60, PONTO).cabe).toBe(true);
  });

  it("não sai com medida fixa maior que o espaço (seria cortado na borda)", () => {
    // Defeito que impede: SVG de 38 mm num espaço de 29 mm — cortava a zona
    // de silêncio e o fim das barras, e o leitor não lia nada.
    const svg = barcodeSvg(longo, { larguraMm: 29, alturaMm: 9, pontoMm: PONTO, ratio: 9 / 29 });
    expect(svg).not.toMatch(/width="[\d.]+mm"/);
  });
});
