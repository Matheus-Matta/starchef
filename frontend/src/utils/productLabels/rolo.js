/**
 * Etiqueta em rolo, pelo PADRÃO da etiqueta e não pela marca da impressora.
 *
 * O formato é "quantas lado a lado" (única, dupla, tripla) × "a medida de cada
 * uma", que vem escrita na caixa do rolo. Vale para qualquer térmica: o que
 * muda de uma impressora para outra é só o papel configurado no driver, e a
 * tela informa qual é (a fileira inteira, já com o giro).
 */

export const LADO_A_LADO = [
  { label: "Única", value: 1 },
  { label: "Dupla", value: 2 },
  { label: "Tripla", value: 3 },
];

/** As medidas mais vendidas: largura × altura em mm, como na caixa do rolo. */
export const TAMANHOS_COMUNS = [
  [30, 20], [33, 22], [35, 50], [40, 25], [40, 30], [40, 40], [50, 25],
  [50, 30], [50, 50], [60, 40], [80, 30], [100, 30], [100, 50],
];

// Margem e espaço só existem com mais de uma etiqueta na fileira: no rolo de
// uma só, a página É a etiqueta. 1,5 + 40 + 2 + 40 + 1,5 = o rolo de 85 mm.
export const ROLO_PADRAO = { largura: 40, altura: 25, colunas: 1, espacoColunas: 2, margemLateral: 1.5 };

const NOMES = { 1: "etiqueta única", 2: "etiqueta dupla", 3: "etiqueta tripla" };

const medida = (valor) => String(valor).replace(".", ",");

function numero(valor, padrao, minimo) {
  const n = Number(valor);
  return Number.isFinite(n) && valor !== null && valor !== "" ? Math.max(minimo, n) : padrao;
}

/** O modelo (página, posição de cada etiqueta) de um rolo com esse formato. */
export function modeloDoRolo(cfg = {}) {
  const largura = Math.max(10, numero(cfg.largura, ROLO_PADRAO.largura, 10));
  const altura = Math.max(10, numero(cfg.altura, ROLO_PADRAO.altura, 10));
  const colunas = Math.min(6, Math.floor(numero(cfg.colunas, 1, 1)));
  const espaco = colunas > 1 ? numero(cfg.espacoColunas, ROLO_PADRAO.espacoColunas, 0) : 0;
  const margem = colunas > 1 ? numero(cfg.margemLateral, ROLO_PADRAO.margemLateral, 0) : 0;
  const larguraTotal = +(2 * margem + colunas * largura + (colunas - 1) * espaco).toFixed(2);
  const formato = NOMES[colunas] || `${colunas} etiquetas por fileira`;
  return {
    id: `rolo-${colunas}-${largura}x${altura}`,
    nome: `Rolo — ${formato} ${medida(largura)} × ${medida(altura)} mm`,
    tipo: "termica",
    descricao:
      colunas > 1
        ? `${colunas} etiquetas lado a lado: a impressora recebe a fileira inteira, ${medida(larguraTotal)} mm de largura.`
        : "Uma etiqueta por vez: a impressora recebe uma página do tamanho da etiqueta.",
    pagina: { w: larguraTotal, h: altura },
    etiqueta: { w: largura, h: altura },
    colunas,
    linhas: 1,
    margem: { top: 0, left: margem },
    gap: { x: espaco, y: 0 },
  };
}
