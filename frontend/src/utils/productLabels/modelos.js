/**
 * Formatos de etiqueta de produto, pelo PADRÃO da etiqueta:
 *
 * - **Rolo** (impressora térmica de qualquer marca): quantas lado a lado e a
 *   medida de cada uma — ver `rolo.js`;
 * - **Folha** (A4/Carta adesiva, impressora comum): várias por folha, nas
 *   medidas das cartelas Pimaco/Avery mais vendidas.
 *
 * Tudo em milímetros. `porte` decide o que cabe: a etiqueta pequena perde o
 * código interno e encolhe o nome para uma linha.
 */
import { modeloDoRolo } from "./rolo";

export const FOLHAS = [
  {
    id: "a4-65",
    nome: "Folha A4 — 65 etiquetas 38,1 × 21,2 mm",
    tipo: "folha",
    descricao: "5 × 13. Cartela tipo Pimaco A4251 / Avery L7651.",
    pagina: { w: 210, h: 297 },
    etiqueta: { w: 38.1, h: 21.2 },
    colunas: 5,
    linhas: 13,
    margem: { top: 10.7, left: 4.75 },
    gap: { x: 2.5, y: 0 },
  },
  {
    id: "a4-24",
    nome: "Folha A4 — 24 etiquetas 63,5 × 33,9 mm",
    tipo: "folha",
    descricao: "3 × 8. Cartela tipo Pimaco A4256 / Avery L7159.",
    pagina: { w: 210, h: 297 },
    etiqueta: { w: 63.5, h: 33.9 },
    colunas: 3,
    linhas: 8,
    margem: { top: 12.9, left: 7.25 },
    gap: { x: 2.5, y: 0 },
  },
  {
    id: "a4-21",
    nome: "Folha A4 — 21 etiquetas 63,5 × 38,1 mm",
    tipo: "folha",
    descricao: "3 × 7. Cartela tipo Pimaco A4360 / Avery L7160.",
    pagina: { w: 210, h: 297 },
    etiqueta: { w: 63.5, h: 38.1 },
    colunas: 3,
    linhas: 7,
    margem: { top: 15.15, left: 7.25 },
    gap: { x: 2.5, y: 0 },
  },
  {
    id: "carta-30",
    nome: "Folha Carta — 30 etiquetas 66,7 × 25,4 mm",
    tipo: "folha",
    descricao: "3 × 10. Cartela tipo Pimaco 6180 / Avery 5160.",
    pagina: { w: 215.9, h: 279.4 },
    etiqueta: { w: 66.7, h: 25.4 },
    colunas: 3,
    linhas: 10,
    margem: { top: 12.7, left: 4.8 },
    gap: { x: 3.1, y: 0 },
  },
];

export const FOLHA_PADRAO = "a4-65";

export function folhaPorId(id) {
  return FOLHAS.find((folha) => folha.id === id) || FOLHAS[0];
}

/** O modelo (página e posição de cada etiqueta) que a configuração descreve. */
export function modeloDaConfig(config = {}) {
  return config.papel === "folha" ? folhaPorId(config.folhaId) : modeloDoRolo(config.rolo);
}

/**
 * Giro da impressão. A impressora que puxa o rolo ao contrário imprime de
 * cabeça para baixo (180°); o driver em retrato quando o rolo é paisagem pede
 * 90°/270°, que troca largura e altura do papel.
 */
export function papelGirado(modelo, rotacao) {
  const { w, h } = modelo.pagina;
  return rotacao === 90 || rotacao === 270 ? { w: h, h: w } : { w, h };
}

/**
 * Tamanho do ponto da impressora, em mm. Térmica: 203 dpi (8 pontos/mm, a
 * resolução da maioria) ou 300 dpi. Folha:
 * laser/jato a 600 dpi, onde o ponto é tão fino que qualquer medida serve.
 */
export function pontoDaImpressora(modelo, dpi) {
  return 25.4 / (modelo.tipo === "folha" ? 600 : Number(dpi) || 203);
}

/** Etiquetas por página — usado para a "posição inicial" na folha já usada. */
export function etiquetasPorPagina(modelo) {
  return modelo.colunas * modelo.linhas;
}

/** "p" (até 22 mm de altura), "m" (até 34 mm) ou "g". */
export function porteDaEtiqueta(modelo) {
  if (modelo.etiqueta.h <= 22) return "p";
  if (modelo.etiqueta.h <= 34) return "m";
  return "g";
}
