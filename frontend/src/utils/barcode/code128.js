/**
 * Code 128 — para o produto que não tem EAN válido.
 *
 * O scanner do PDV procura o lido em `ean` e depois em `internal_code`
 * (`pdv_desktop/lib/core/input/code_lookup_service.dart`), então imprimir o
 * código interno em Code 128 faz a etiqueta funcionar no caixa mesmo sem GTIN.
 * Code 128 e não Code 39 porque aceita minúsculas e, com o conjunto C, aperta
 * os números em pares: cabe numa etiqueta de 40 mm.
 */

// Larguras barra/espaço de cada símbolo, 0..106 (106 = parada, 13 módulos).
const PADROES = (
  "212222 222122 222221 121223 121322 131222 122213 122312 132212 221213 " +
  "221312 231212 112232 122132 122231 113222 123122 123221 223211 221132 " +
  "221231 213212 223112 312131 311222 321122 321221 312212 322112 322211 " +
  "212123 212321 232121 111323 131123 131321 112313 132113 132311 211313 " +
  "231113 231311 112133 112331 132131 113123 113321 133121 313121 211331 " +
  "231131 213113 213311 213131 311123 311321 331121 312113 312311 332111 " +
  "314111 221411 431111 111224 111422 121124 121421 141122 141221 112214 " +
  "112412 122114 122411 142112 142211 241211 221114 413111 241112 134111 " +
  "111242 121142 121241 114212 124112 124211 411212 421112 421211 212141 " +
  "214121 412121 111143 111341 131141 114113 114311 411113 411311 113141 " +
  "114131 311141 411131 211412 211214 211232 2331112"
).split(" ");

export const CODE128_PATTERNS = PADROES;

const START_B = 104;
const START_C = 105;
const PARA_B = 100;
const PARA_C = 99;
const STOP = 106;

function digitosAFrente(text, from) {
  let n = 0;
  while (from + n < text.length && /\d/.test(text[from + n])) n += 1;
  return n;
}

/** Valores (0..106) do símbolo, já com início, verificador e parada. */
export function code128Values(text) {
  const values = [];
  const inicioC = digitosAFrente(text, 0) >= 4;
  let set = inicioC ? "C" : "B";
  values.push(inicioC ? START_C : START_B);
  let i = 0;
  while (i < text.length) {
    const run = digitosAFrente(text, i);
    if (set === "C") {
      if (run >= 2) {
        values.push(Number(text.slice(i, i + 2)));
        i += 2;
        continue;
      }
      values.push(PARA_B);
      set = "B";
    }
    // Trocar para C só compensa com 4+ dígitos no meio ou no fim (a troca
    // custa um símbolo). Com quantidade ímpar, o primeiro sai ainda em B.
    if (run >= 6 || (run >= 4 && i + run === text.length)) {
      if (run % 2 === 1) {
        values.push(text.charCodeAt(i) - 32);
        i += 1;
      }
      values.push(PARA_C);
      set = "C";
      continue;
    }
    const code = text.charCodeAt(i);
    if (code < 32 || code > 126) return null;
    values.push(code - 32);
    i += 1;
  }
  const soma = values.reduce((acc, value, pos) => acc + value * (pos === 0 ? 1 : pos), 0);
  values.push(soma % 103, STOP);
  return values;
}

/**
 * Monta o Code 128 para desenho, no mesmo formato do EAN (`ean.js`).
 * `null` quando o texto tem caractere fora do ASCII (acento, "ç").
 */
export function encodeCode128(raw) {
  const text = String(raw || "").trim();
  if (!text) return null;
  const values = code128Values(text);
  if (!values) return null;
  let modules = "";
  for (const value of values) {
    [...PADROES[value]].forEach((width, pos) => {
      modules += (pos % 2 === 0 ? "1" : "0").repeat(Number(width));
    });
  }
  return { type: "Code 128", text, modules, guard: [...modules].map(() => false), digits: [], quietLeft: 10, quietRight: 10 };
}
