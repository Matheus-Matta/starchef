/**
 * Monta o documento de impressão: as etiquetas posicionadas em milímetros na
 * página do modelo, prontas para a impressora ou para "Salvar como PDF".
 *
 * Posição absoluta por etiqueta (e não grade CSS) porque a folha adesiva não
 * perdoa: meio milímetro acumulado em 13 linhas tira a última do lugar.
 */
import { dadosDaEtiqueta, escapeHtml, etiquetaHtml } from "./etiqueta";
import { etiquetasPorPagina, papelGirado, pontoDaImpressora } from "./modelos";
import { ESTILO_DA_ETIQUETA } from "./estilo";

/**
 * Lista final de etiquetas: cada produto repetido pelas cópias pedidas, com
 * `inicio - 1` posições vazias na frente para aproveitar folha já usada.
 * `null` é posição vazia.
 */
export function distribuirEtiquetas(itens, { inicio = 1 } = {}) {
  const vazias = Math.max(0, Math.floor(Number(inicio) || 1) - 1);
  const lista = Array.from({ length: vazias }, () => null);
  for (const { product, copias } of itens) {
    const dados = dadosDaEtiqueta(product);
    const n = Math.max(0, Math.floor(Number(copias) || 0));
    for (let i = 0; i < n; i += 1) lista.push(dados);
  }
  return lista;
}

/** Quebra a lista em páginas do modelo. */
export function paginar(lista, modelo) {
  const porPagina = etiquetasPorPagina(modelo);
  const paginas = [];
  for (let i = 0; i < lista.length; i += porPagina) paginas.push(lista.slice(i, i + porPagina));
  return paginas;
}

function posicao(modelo, indice) {
  const margem = modelo.margem || { top: 0, left: 0 };
  const gap = modelo.gap || { x: 0, y: 0 };
  const col = indice % modelo.colunas;
  const lin = Math.floor(indice / modelo.colunas);
  return {
    left: margem.left + col * (modelo.etiqueta.w + gap.x),
    top: margem.top + lin * (modelo.etiqueta.h + gap.y),
  };
}

const GIROS = {
  90: ({ h }) => `translate(${h}mm,0mm) rotate(90deg)`,
  180: ({ w, h }) => `translate(${w}mm,${h}mm) rotate(180deg)`,
  270: ({ w }) => `translate(0mm,${w}mm) rotate(270deg)`,
};

// O ajuste fino vem por fora do giro: "+X = para a direita" vale no papel como
// ele sai da impressora, qualquer que seja o giro. É a calibração da
// impressora — cada uma puxa a impressão uns milímetros para um lado.
function transformacao(modelo, opcoes) {
  const partes = [];
  const x = Number(opcoes.ajusteX) || 0;
  const y = Number(opcoes.ajusteY) || 0;
  if (x || y) partes.push(`translate(${x}mm,${y}mm)`);
  const giro = GIROS[Number(opcoes.rotacao)];
  if (giro) partes.push(giro(modelo.pagina));
  return partes.length ? ` style="transform:${partes.join(" ")}"` : "";
}

/** O HTML completo da janela de impressão. */
export function documentoDeEtiquetas(lista, modelo, opcoesDaTela = {}) {
  const opcoes = { ...opcoesDaTela, pontoMm: pontoDaImpressora(modelo, opcoesDaTela.dpi) };
  const { w, h } = papelGirado(modelo, Number(opcoes.rotacao));
  const giro = transformacao(modelo, opcoes);
  const paginas = paginar(lista, modelo)
    .map((pagina) => {
      const celulas = pagina
        .map((dados, indice) => {
          if (!dados) return "";
          const { left, top } = posicao(modelo, indice);
          return `<div class="etq${opcoes.contorno ? " etq--contorno" : ""}" style="left:${left}mm;top:${top}mm">${etiquetaHtml(dados, modelo, opcoes)}</div>`;
        })
        .join("");
      return `<section class="folha"><div class="pagina"${giro}>${celulas}</div></section>`;
    })
    .join("");
  const total = lista.filter(Boolean).length;
  // Prévia (dentro do diálogo): só as etiquetas, sem a barra e sem disparar a impressão.
  const barra = opcoes.previa ? "" : barraDaTela(total, modelo, { w, h });
  const script = opcoes.previa
    ? ""
    : `<script>window.onload=function(){window.focus();setTimeout(function(){window.print();},250);}\x3C/script>`;
  return `<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<title>Etiquetas de produto — ${escapeHtml(modelo.nome)}</title>
<style>
@page{size:${w}mm ${h}mm;margin:0}
:root{--fw:${w}mm;--fh:${h}mm;--pw:${modelo.pagina.w}mm;--ph:${modelo.pagina.h}mm;--ew:${modelo.etiqueta.w}mm;--eh:${modelo.etiqueta.h}mm}
${ESTILO_DA_ETIQUETA}
${opcoes.previa ? "html,body{background:transparent!important}.folha{margin:6px auto!important}" : ""}
</style></head><body class="${modelo.tipo === "folha" ? "folha-comum" : "termica"}">
${barra}
${paginas}
${script}
</body></html>`;
}

// O passo a passo que faz o PDF sair igual na impressora: o driver define o
// papel e, se ele estiver diferente da página, a etiqueta sai encolhida,
// cortada ou espalhada por duas.
function barraDaTela(total, modelo, { w, h }) {
  const papel = `<b>${w} × ${h} mm</b>`;
  const dicas =
    modelo.tipo === "folha"
      ? `Escala <b>100%</b> (ou "Tamanho real"), margens <b>Nenhuma</b>, papel ${papel}.`
      : `No driver da impressora (Preferências de impressão): papel ${papel}, mídia <b>com intervalo (gap)</b>, não contínua.
  Aqui: escala <b>100%</b>, margens <b>Nenhuma</b>. Sem o tamanho na lista? <b>Ctrl+Shift+P</b> abre o diálogo do sistema.`;
  return `<div class="barra-tela">
  <div><strong>${total} etiqueta(s)</strong> · ${escapeHtml(modelo.nome)} · cada página = ${modelo.tipo === "folha" ? "uma folha" : modelo.colunas > 1 ? "uma fileira do rolo" : "uma etiqueta"}<br>
  <small>${dicas} Para PDF, destino "Salvar como PDF".</small></div>
  <button type="button" onclick="window.print()">Imprimir / Salvar PDF</button>
</div>`;
}

/** Abre a janela de impressão. Devolve `false` quando o navegador bloqueou o pop-up. */
export function imprimirEtiquetas(lista, modelo, opcoes = {}) {
  const win = window.open("", "_blank", "width=900,height=900");
  if (!win) return false;
  win.document.open();
  win.document.write(documentoDeEtiquetas(lista, modelo, opcoes));
  win.document.close();
  return true;
}
