/**
 * EAN-13 / EAN-8 (GS1) — o código de varejo que todo leitor de caixa entende.
 *
 * Feito à mão em vez de biblioteca porque são 95 barras de regra fixa: uma
 * dependência nova para isso pesaria mais que o próprio código. A saída é a
 * sequência de módulos ("1" = barra, "0" = espaço), que o desenho em SVG
 * transforma em barras nítidas na impressão (vetor, não imagem).
 */

// Conjunto L (ímpar). O R é o complemento do L e o G é o R ao contrário.
const L = ["0001101", "0011001", "0010011", "0111101", "0100011", "0110001", "0101111", "0111011", "0110111", "0001011"];
const R = L.map((code) => [...code].map((bit) => (bit === "1" ? "0" : "1")).join(""));
const G = R.map((code) => [...code].reverse().join(""));

// No EAN-13 o primeiro dígito não vira barra: ele escolhe a paridade (L/G)
// dos seis da esquerda. É assim que 13 dígitos cabem em 12 grupos.
const PARIDADE = ["LLLLLL", "LLGLGG", "LLGGLG", "LLGGGL", "LGLLGG", "LGGLLG", "LGGGLG", "LGLGLG", "LGLGGL", "LGGLGL"];

const BORDA = "101";
const CENTRO = "01010";

/** Dígito verificador GS1 (módulo 10) do corpo — a mesma conta do backend (`menu/barcodes.py`). */
export function gtinCheckDigit(body) {
  let total = 0;
  [...body].reverse().forEach((char, pos) => {
    total += Number(char) * (pos % 2 === 0 ? 3 : 1);
  });
  return String((10 - (total % 10)) % 10);
}

/** `true` quando `digits` é um GTIN com o dígito verificador certo. */
export function isValidGtin(digits) {
  if (!/^\d+$/.test(digits || "")) return false;
  return gtinCheckDigit(digits.slice(0, -1)) === digits.slice(-1);
}

function guardas(bits) {
  return [...bits].map(() => true);
}

function grupo(codes, digits, parity) {
  return [...digits].map((d, i) => (parity ? (parity[i] === "G" ? G : L) : codes)[Number(d)]).join("");
}

/**
 * Monta o EAN para desenho. UPC-A (12 dígitos) vira EAN-13 com zero na frente,
 * que é como o próprio GS1 os trata — o leitor devolve os mesmos 12 dígitos.
 *
 * @returns {{ type, text, modules, guard: boolean[], digits: {x:number, ch:string}[], quietLeft, quietRight } | null}
 */
export function encodeEan(raw) {
  let code = String(raw || "").replace(/\D/g, "");
  if (code.length === 12) code = `0${code}`;
  if (![8, 13].includes(code.length) || !isValidGtin(code)) return null;
  return code.length === 13 ? ean13(code) : ean8(code);
}

function ean13(code) {
  const esquerda = grupo(null, code.slice(1, 7), PARIDADE[Number(code[0])]);
  const direita = grupo(R, code.slice(7));
  const modules = BORDA + esquerda + CENTRO + direita + BORDA;
  const guard = [...guardas(BORDA), ...[...esquerda].map(() => false), ...guardas(CENTRO), ...[...direita].map(() => false), ...guardas(BORDA)];
  // 11 módulos de margem à esquerda: é onde o primeiro dígito é impresso.
  const quietLeft = 11;
  const digits = [{ x: quietLeft - 6, ch: code[0] }];
  for (let i = 0; i < 6; i += 1) digits.push({ x: quietLeft + 3 + 7 * i + 3.5, ch: code[1 + i] });
  for (let i = 0; i < 6; i += 1) digits.push({ x: quietLeft + 50 + 7 * i + 3.5, ch: code[7 + i] });
  return { type: "EAN-13", text: code, modules, guard, digits, quietLeft, quietRight: 7 };
}

function ean8(code) {
  const esquerda = grupo(L, code.slice(0, 4));
  const direita = grupo(R, code.slice(4));
  const modules = BORDA + esquerda + CENTRO + direita + BORDA;
  const guard = [...guardas(BORDA), ...[...esquerda].map(() => false), ...guardas(CENTRO), ...[...direita].map(() => false), ...guardas(BORDA)];
  const quietLeft = 7;
  const digits = [];
  for (let i = 0; i < 4; i += 1) digits.push({ x: quietLeft + 3 + 7 * i + 3.5, ch: code[i] });
  for (let i = 0; i < 4; i += 1) digits.push({ x: quietLeft + 36 + 7 * i + 3.5, ch: code[4 + i] });
  return { type: "EAN-8", text: code, modules, guard, digits, quietLeft, quietRight: 7 };
}
