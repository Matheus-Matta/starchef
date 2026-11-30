/**
 * Desenha o código de barras em SVG (vetor): sai nítido em impressora térmica,
 * laser e no PDF, em qualquer zoom. Uma unidade do viewBox = um módulo.
 */
import { encodeCode128 } from "./code128";
import { encodeEan } from "./ean";

const GUARDA = 5; // quanto as guardas descem abaixo das barras no EAN
const TEXTO = 9;
const ALTURA_MINIMA = 12; // abaixo disso o leitor erra a mira

// O Code 128 aceita `<`, `&` e aspas: sem escapar, o código interno quebraria o SVG.
function escapeAttr(text) {
  return String(text).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
}

/** Altura das barras (em módulos) para o código caber em `ratio` = altura/largura do espaço. */
function alturaDasBarras(largura, ratio, temTexto) {
  if (!ratio) return 50;
  return Math.max(ALTURA_MINIMA, Math.round(largura * ratio - (temTexto ? TEXTO : 0)));
}

/**
 * Escolhe o símbolo do produto, na ordem em que o PDV procura:
 * EAN válido → EAN-13/EAN-8; código livre no campo EAN → Code 128 dele;
 * sem EAN → Code 128 do código interno.
 */
export function encodeProductBarcode(product) {
  const ean = String(product?.ean || "").trim();
  return encodeEan(ean) || encodeCode128(ean) || encodeCode128(product?.internal_code);
}

/**
 * SVG em string (vai para a janela de impressão). Sem dimensão fixa: o CSS dá a
 * largura e o `ratio` (altura/largura do espaço na etiqueta) dá a altura das
 * barras — assim os dígitos nunca saem esticados.
 */
export function barcodeSvg(encoded, { ratio } = {}) {
  if (!encoded) return "";
  const { modules, guard, digits, quietLeft, quietRight } = encoded;
  const temTexto = digits.length > 0;
  const largura = quietLeft + modules.length + quietRight;
  const barra = alturaDasBarras(largura, ratio, temTexto);
  const altura = temTexto ? barra + TEXTO : barra;
  const barras = [];
  let i = 0;
  while (i < modules.length) {
    if (modules[i] !== "1") {
      i += 1;
      continue;
    }
    let fim = i;
    // Junta barras vizinhas da mesma altura num retângulo só.
    while (fim < modules.length && modules[fim] === "1" && guard[fim] === guard[i]) fim += 1;
    const h = temTexto && guard[i] ? barra + GUARDA : barra;
    barras.push(`<rect x="${quietLeft + i}" y="0" width="${fim - i}" height="${h}"/>`);
    i = fim;
  }
  const texto = digits
    .map((d) => `<text x="${d.x}" y="${altura - 1}" text-anchor="middle">${d.ch}</text>`)
    .join("");
  return (
    `<svg class="bc" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${largura} ${altura}" ` +
    `shape-rendering="crispEdges" role="img" aria-label="${escapeAttr(encoded.text)}">` +
    `<g fill="#000">${barras.join("")}</g>` +
    (temTexto ? `<g font-family="'OCR-B','Consolas',monospace" font-size="9" fill="#000">${texto}</g>` : "") +
    `</svg>`
  );
}
