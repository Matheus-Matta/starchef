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

// GS1: o módulo do EAN vai de 0,264 mm (80%) a 0,660 mm (200%), nominal 0,330.
const GS1_MINIMO_MM = 0.264;
const MODULO_MAXIMO_MM = 0.5;

/**
 * Largura do módulo (a barra mais fina) em PONTOS INTEIROS da impressora.
 *
 * A cabeça térmica de 203 dpi tem pontos de 0,125 mm. Um módulo de 0,31 mm
 * (2,5 pontos) sai com barras arredondadas ora para 2, ora para 3 pontos: as
 * larguras ficam desiguais e o leitor do caixa recusa. Com número inteiro de
 * pontos, todas as bordas caem no mesmo lugar da grade e a proporção fica exata.
 * Fica com o maior que couber em `larguraMm` (margens de silêncio incluídas).
 */
export function moduloDoCodigo(encoded, larguraMm, pontoMm) {
  const modulos = encoded.quietLeft + encoded.modules.length + encoded.quietRight;
  const maximo = Math.max(1, Math.floor(MODULO_MAXIMO_MM / pontoMm + 1e-9));
  const cabe = Math.floor(larguraMm / (modulos * pontoMm) + 1e-9);
  const pontos = Math.max(1, Math.min(maximo, cabe));
  const mm = pontos * pontoMm;
  // `cabe: false` = nem com barras de 1 ponto: quem desenha não pode fixar a
  // medida (cortaria a zona de silêncio na borda) e a tela precisa avisar.
  return { pontos, mm, cabe: cabe >= 1, gs1: !encoded.type.startsWith("EAN") || mm >= GS1_MINIMO_MM - 1e-9 };
}

/**
 * SVG em string (vai para a janela de impressão). Com `pontoMm` (tamanho do
 * ponto da impressora), sai com largura e altura fixas em mm e o módulo em
 * pontos inteiros — ver `moduloDoCodigo`. Sem ele, sem dimensão fixa: o CSS dá a
 * largura e o `ratio` (altura/largura do espaço na etiqueta) dá a altura das
 * barras — assim os dígitos nunca saem esticados.
 */
export function barcodeSvg(encoded, { ratio, larguraMm, alturaMm, pontoMm } = {}) {
  if (!encoded) return "";
  const { modules, guard, digits, quietLeft, quietRight } = encoded;
  const temTexto = digits.length > 0;
  const largura = quietLeft + modules.length + quietRight;
  const modulo = pontoMm && larguraMm && alturaMm ? moduloDoCodigo(encoded, larguraMm, pontoMm) : null;
  const fixo = modulo?.cabe ? modulo.mm : 0;
  // Com medida fixa, a altura do viewBox é a altura pedida em módulos (pode
  // ser fracionária): a escala vertical é a mesma da horizontal, nada estica.
  const barra = fixo
    ? Math.max(ALTURA_MINIMA, alturaMm / fixo - (temTexto ? TEXTO : 0))
    : alturaDasBarras(largura, ratio, temTexto);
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
    barras.push(`<rect x="${quietLeft + i}" y="0" width="${fim - i}" height="${+h.toFixed(4)}"/>`);
    i = fim;
  }
  const texto = digits
    .map((d) => `<text x="${d.x}" y="${+(altura - 1).toFixed(4)}" text-anchor="middle">${d.ch}</text>`)
    .join("");
  const tamanho = fixo ? `width="${(largura * fixo).toFixed(4)}mm" height="${(altura * fixo).toFixed(4)}mm" ` : "";
  return (
    `<svg class="bc" xmlns="http://www.w3.org/2000/svg" ${tamanho}viewBox="0 0 ${largura} ${+altura.toFixed(4)}" ` +
    `shape-rendering="crispEdges" role="img" aria-label="${escapeAttr(encoded.text)}">` +
    `<g fill="#000">${barras.join("")}</g>` +
    (temTexto ? `<g font-family="'OCR-B','Consolas',monospace" font-size="9" fill="#000">${texto}</g>` : "") +
    `</svg>`
  );
}
