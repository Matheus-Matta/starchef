/**
 * Monta o documento de impressão: as etiquetas posicionadas em milímetros na
 * página do modelo, prontas para a impressora ou para "Salvar como PDF".
 *
 * Posição absoluta por etiqueta (e não grade CSS) porque a folha adesiva não
 * perdoa: meio milímetro acumulado em 13 linhas tira a última do lugar.
 */
import { dadosDaEtiqueta, escapeHtml, etiquetaHtml } from "./etiqueta";
import { etiquetasPorPagina } from "./modelos";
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

// `ajusteX`/`ajusteY` (mm) é a calibração da impressora: cada uma puxa a
// impressão uns milímetros para um lado, e o ajuste corrige sem trocar o modelo.
function posicao(modelo, indice, opcoes = {}) {
  const margem = modelo.margem || { top: 0, left: 0 };
  const gap = modelo.gap || { x: 0, y: 0 };
  const col = indice % modelo.colunas;
  const lin = Math.floor(indice / modelo.colunas);
  return {
    left: margem.left + col * (modelo.etiqueta.w + gap.x) + (Number(opcoes.ajusteX) || 0),
    top: margem.top + lin * (modelo.etiqueta.h + gap.y) + (Number(opcoes.ajusteY) || 0),
  };
}

/** O HTML completo da janela de impressão. */
export function documentoDeEtiquetas(lista, modelo, opcoes = {}) {
  const { w, h } = modelo.pagina;
  const paginas = paginar(lista, modelo)
    .map((pagina) => {
      const celulas = pagina
        .map((dados, indice) => {
          if (!dados) return "";
          const { left, top } = posicao(modelo, indice, opcoes);
          return `<div class="etq${opcoes.contorno ? " etq--contorno" : ""}" style="left:${left}mm;top:${top}mm">${etiquetaHtml(dados, modelo, opcoes)}</div>`;
        })
        .join("");
      return `<section class="pagina">${celulas}</section>`;
    })
    .join("");
  const total = lista.filter(Boolean).length;
  // Prévia (dentro do diálogo): só as etiquetas, sem a barra e sem disparar a impressão.
  const barra = opcoes.previa ? "" : barraDaTela(total, modelo);
  const script = opcoes.previa
    ? ""
    : `<script>window.onload=function(){window.focus();setTimeout(function(){window.print();},250);}\x3C/script>`;
  return `<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<title>Etiquetas de produto — ${escapeHtml(modelo.nome)}</title>
<style>
@page{size:${w}mm ${h}mm;margin:0}
:root{--pw:${w}mm;--ph:${h}mm;--ew:${modelo.etiqueta.w}mm;--eh:${modelo.etiqueta.h}mm}
${ESTILO_DA_ETIQUETA}
${opcoes.previa ? "html,body{background:transparent!important}.pagina{margin:6px auto!important}" : ""}
</style></head><body>
${barra}
${paginas}
${script}
</body></html>`;
}

function barraDaTela(total, modelo) {
  const { w, h } = modelo.pagina;
  return `<div class="barra-tela">
  <div><strong>${total} etiqueta(s)</strong> · ${escapeHtml(modelo.nome)}<br>
  <small>Na janela de impressão: escala <b>100%</b> (ou "Tamanho real"), margens <b>Nenhuma</b> e papel de <b>${w} × ${h} mm</b>.
  Para PDF, escolha o destino "Salvar como PDF".</small></div>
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
