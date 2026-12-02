/**
 * O conteúdo de UMA etiqueta de produto, no padrão de gôndola do varejo.
 *
 * Duas disposições:
 * - **vertical**: nome, preço e o código de barras embaixo — etiqueta quase
 *   quadrada (40×25, 50×30), a que vai colada no produto;
 * - **gôndola**: nome em cima e, abaixo, código de barras à esquerda e o
 *   preço grande à direita — a tira da prateleira (100×30, 80×30).
 */
import { barcodeSvg, encodeProductBarcode } from "../barcode/svg";
import { porteDaEtiqueta } from "./modelos";
import { medidasDaGondola, valorSemMoeda } from "./gondola";

export function escapeHtml(text) {
  return String(text ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
}

// Medidas da disposição vertical por porte: mm, e as fontes em pt (as mesmas
// do `estilo.js`). O código de barras tem altura fixa: é a parte que precisa
// ser lida; nome e preço dividem o resto.
const MEDIDAS = {
  p: { pad: 1.2, barras: 9, textoCodigo: 1.9, nome: 5.5, preco: 9, de: 4.5 },
  m: { pad: 1.8, barras: 11.5, textoCodigo: 2.2, nome: 6.5, preco: 12, de: 5.5 },
  g: { pad: 2.2, barras: 15, textoCodigo: 2.4, nome: 8.5, preco: 17, de: 7 },
};
const PT = 0.3528; // mm
const ALTURA_DA_LINHA = 1.2; // a do `.etq-nome`: com menos, o acento da linha cortada aparece

/**
 * Transforma o produto da API nos dados que a etiqueta imprime.
 *
 * O preço é o `current_price`: o que o caixa vai cobrar AGORA, já com a
 * promoção que venceu a disputa (docs/PROMOCOES_E_CUPONS.md). O `compare_at_price`
 * é o "de" riscado, que só existe quando há promoção.
 */
export function dadosDaEtiqueta(product) {
  const preco = product.current_price ?? product.sale_price;
  const precoDe = product.compare_at_price;
  return {
    nome: product.name || "",
    preco: preco == null || preco === "" ? null : Number(preco),
    precoDe: precoDe == null || precoDe === "" || Number(precoDe) <= Number(preco) ? null : Number(precoDe),
    porKg: product.pricing_unit === "kg",
    codigoInterno: product.internal_code || "",
    encoded: encodeProductBarcode(product),
  };
}

/** "auto" escolhe gôndola quando a etiqueta é larga (tira de prateleira). */
export function disposicaoEfetiva(modelo, disposicao = "auto") {
  if (disposicao === "vertical" || disposicao === "gondola") return disposicao;
  return modelo.etiqueta.w / modelo.etiqueta.h >= 2.2 ? "gondola" : "vertical";
}

// "R$" pequeno e o valor grande, como no cartaz de mercado: é o número que o
// cliente procura de longe.
function precoHtml(dados, fontePt) {
  if (dados.preco == null) return "";
  const estilo = fontePt ? ` style="font-size:${fontePt}pt"` : "";
  const de = dados.precoDe != null ? `<span class="etq-de">De R$ ${valorSemMoeda(dados.precoDe)}</span>` : "";
  const unidade = dados.porKg ? `<span class="etq-un">/kg</span>` : "";
  return (
    `<div class="etq-preco">${de}` +
    `<span class="etq-por"${estilo}><span class="etq-rs">R$</span>${valorSemMoeda(dados.preco)}${unidade}</span></div>`
  );
}

function barrasHtml(dados, larguraMm, alturaMm, textoCodigoMm, pontoMm) {
  if (!dados.encoded) return `<div class="etq-barras etq-sem">sem código de barras</div>`;
  const ehCode128 = dados.encoded.digits.length === 0;
  const alturaSvg = ehCode128 ? alturaMm - textoCodigoMm : alturaMm;
  const svg = barcodeSvg(dados.encoded, { ratio: alturaSvg / larguraMm, larguraMm, alturaMm: alturaSvg, pontoMm });
  const texto = ehCode128 ? `<div class="etq-bc-txt">${escapeHtml(dados.encoded.text)}</div>` : "";
  return `<div class="etq-barras">${svg}${texto}</div>`;
}

function codigoHtml(dados, opcoes) {
  // Quando o próprio código de barras já é o código interno, ele está escrito
  // logo abaixo das barras: repetir só tiraria espaço do preço.
  const repetido = dados.encoded && dados.encoded.digits.length === 0 && dados.encoded.text === dados.codigoInterno;
  if (!opcoes.mostrarCodigo || !dados.codigoInterno || repetido) return "";
  return `<span class="etq-cod">Cód. ${escapeHtml(dados.codigoInterno)}</span>`;
}

/**
 * Largura que o código de barras pode ocupar. Na vertical ele avança sobre a
 * margem da etiqueta (fica 0,5 mm da borda): a zona de silêncio já está dentro
 * do desenho e a margem também é branco — na de 30 mm, é o que faz caber o
 * EAN-13 com barra de 2 pontos em vez de 1.
 */
export function larguraDoCodigo(modelo, opcoes = {}, dados = { nome: "", preco: 0 }) {
  if (disposicaoEfetiva(modelo, opcoes.disposicao) === "gondola") return medidasDaGondola(modelo, dados, opcoes).barrasW;
  return modelo.etiqueta.w - 1;
}

// O maior preço que cabe na largura: 0,6 em por algarismo, 1,2 do "R$"
// pequeno na frente e 1,3 do "/kg". Sem isso "R$ 1.234,56/kg" vazava da
// etiqueta estreita, que tem a fonte grande por ser alta.
function fonteDoPreco(dados, m, larguraUtil) {
  if (dados.preco == null) return m.preco;
  const ems = valorSemMoeda(dados.preco).length * 0.6 + 1.2 + (dados.porKg ? 1.3 : 0);
  return Math.min(m.preco, Math.floor((larguraUtil / PT / ems) * 10) / 10);
}

// Duas linhas de nome só quando cabem junto com o preço ("De" incluído) e o
// código: na de 25 mm, o nome em 2 linhas empurrava o preço para cima das barras.
function linhasDoNome(dados, m, porte, alturaUtil, fontePreco, comPreco) {
  if (porte === "p") return 1;
  const preco = comPreco && dados.preco != null ? fontePreco * PT + (dados.precoDe != null ? m.de * PT : 0) : 0;
  const linha = m.nome * PT * ALTURA_DA_LINHA;
  return alturaUtil - m.barras - preco >= 2 * linha ? 2 : 1;
}

function verticalHtml(dados, modelo, opcoes) {
  const porte = porteDaEtiqueta(modelo);
  const m = MEDIDAS[porte];
  const comPreco = opcoes.mostrarPreco !== false;
  const fontePreco = fonteDoPreco(dados, m, modelo.etiqueta.w - 2 * m.pad);
  const linhas = linhasDoNome(dados, m, porte, modelo.etiqueta.h - 2 * m.pad, fontePreco, comPreco);
  const barras = barrasHtml(dados, larguraDoCodigo(modelo, opcoes), m.barras, m.textoCodigo, opcoes.pontoMm)
    .replace('class="etq-barras', `style="margin:0 -${(m.pad - 0.5).toFixed(2)}mm" class="etq-barras`);
  const codigo = porte !== "p" ? codigoHtml(dados, opcoes) : "";
  const preco = comPreco ? precoHtml(dados, fontePreco) : "";
  return (
    `<div class="etq-corpo etq-${porte}">` +
    `<div class="etq-nome" style="-webkit-line-clamp:${linhas}">${escapeHtml(dados.nome)}</div>` +
    `<div class="etq-meio">${preco}${codigo}</div>` +
    barras +
    `</div>`
  );
}

function gondolaHtml(dados, modelo, opcoes) {
  const g = medidasDaGondola(modelo, dados, opcoes);
  const barras = barrasHtml(dados, g.barrasW, g.barrasH, g.textoCodigo, opcoes.pontoMm);
  return (
    `<div class="etq-corpo etq-gond" style="${g.estilo}">` +
    `<div class="etq-nome">${escapeHtml(dados.nome)}</div>` +
    `<div class="etq-linha"><div class="etq-esq">${barras}${codigoHtml(dados, opcoes)}</div>` +
    `${opcoes.mostrarPreco !== false ? precoHtml(dados) : ""}</div>` +
    `</div>`
  );
}

/** HTML de uma etiqueta, na disposição pedida (`opcoes.disposicao`). */
export function etiquetaHtml(dados, modelo, opcoes = {}) {
  return disposicaoEfetiva(modelo, opcoes.disposicao) === "gondola"
    ? gondolaHtml(dados, modelo, opcoes)
    : verticalHtml(dados, modelo, opcoes);
}
