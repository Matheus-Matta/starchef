/**
 * Modelos de etiqueta de produto — os tamanhos que se acham pronto no mercado.
 *
 * Duas famílias:
 * - **Rolo térmico** (Zebra, Argox, Elgin, Gainscha...): a "página" é a
 *   própria etiqueta (ou a fileira, no rolo de 3 colunas). O driver da
 *   impressora precisa estar com o mesmo tamanho de papel.
 * - **Folha** (A4/Carta adesiva, impressora comum): várias por folha, nas
 *   medidas das cartelas Pimaco/Avery mais vendidas.
 *
 * Tudo em milímetros. `porte` decide o que cabe: a etiqueta pequena perde o
 * código interno e encolhe o nome para uma linha.
 */

import { ROLOS_TERMICOS } from "./rolos";

export const MODELOS_DE_ETIQUETA = [
  ...ROLOS_TERMICOS,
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

export const MODELO_PADRAO = "termica-40x25";
export const PERSONALIZADO = "personalizado";

/** Valores iniciais do modelo personalizado: uma etiqueta 40 × 25 por fileira. */
export const PERSONALIZADO_PADRAO = { largura: 40, altura: 25, colunas: 1, espacoColunas: 2, margemLateral: 0 };

/**
 * Rolo com qualquer medida — para a etiqueta que não está na lista. A página é
 * a fileira: margem + colunas × largura + espaços entre elas + margem.
 */
export function modeloPersonalizado(cfg = {}) {
  const num = (valor, padrao, min) => Math.max(min, Number(valor) || padrao);
  const largura = num(cfg.largura, 40, 10);
  const altura = num(cfg.altura, 25, 10);
  const colunas = Math.min(6, Math.floor(num(cfg.colunas, 1, 1)));
  const espaco = colunas > 1 ? Math.max(0, Number(cfg.espacoColunas) || 0) : 0;
  const margem = Math.max(0, Number(cfg.margemLateral) || 0);
  return {
    id: PERSONALIZADO,
    nome: `Personalizado ${largura} × ${altura} mm${colunas > 1 ? ` (${colunas} colunas)` : ""}`,
    tipo: "termica",
    descricao: "Informe as medidas da sua etiqueta (estão na caixa do rolo).",
    pagina: { w: 2 * margem + colunas * largura + (colunas - 1) * espaco, h: altura },
    etiqueta: { w: largura, h: altura },
    colunas,
    linhas: 1,
    margem: { top: 0, left: margem },
    gap: { x: espaco, y: 0 },
  };
}

export function modeloPorId(id, personalizado) {
  if (id === PERSONALIZADO) return modeloPersonalizado(personalizado);
  return MODELOS_DE_ETIQUETA.find((modelo) => modelo.id === id) || modeloPorId(MODELO_PADRAO);
}

/** Etiquetas por página — usado para a "posição inicial" na folha já usada. */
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
 * mais comum — Elgin L42, Argox OS-214, Zebra GC420) ou 300 dpi. Folha:
 * laser/jato a 600 dpi, onde o ponto é tão fino que qualquer medida serve.
 */
export function pontoDaImpressora(modelo, dpi) {
  return 25.4 / (modelo.tipo === "folha" ? 600 : Number(dpi) || 203);
}

export function etiquetasPorPagina(modelo) {
  return modelo.colunas * modelo.linhas;
}

/** "p" (até 22 mm de altura), "m" (até 34 mm) ou "g". */
export function porteDaEtiqueta(modelo) {
  if (modelo.etiqueta.h <= 22) return "p";
  if (modelo.etiqueta.h <= 34) return "m";
  return "g";
}
