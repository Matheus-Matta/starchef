/**
 * CSS da janela de impressão das etiquetas. Fica num arquivo próprio porque é
 * só aparência: quem ajusta fonte ou espaçamento não precisa abrir a paginação.
 *
 * Medidas em mm/pt (não em px): a impressora e o PDF trabalham em unidade
 * física, e px muda com o zoom e o DPI da tela.
 */
export const ESTILO_DA_ETIQUETA = `
*{box-sizing:border-box;margin:0;padding:0}
html,body{background:#fff;color:#000}
body{font-family:Arial,"Helvetica Neue",Helvetica,sans-serif;-webkit-print-color-adjust:exact;print-color-adjust:exact}
.folha{position:relative;width:var(--fw);height:var(--fh);overflow:hidden;page-break-after:always;break-after:page}
.folha:last-of-type{page-break-after:auto;break-after:auto}
.pagina{position:absolute;left:0;top:0;width:var(--pw);height:var(--ph);transform-origin:0 0}
.etq{position:absolute;width:var(--ew);height:var(--eh);overflow:hidden}
.etq--contorno{outline:0.2mm dashed #888;outline-offset:-0.1mm}
.etq-corpo{display:flex;flex-direction:column;width:100%;height:100%}
.etq-nome{font-weight:700;text-transform:uppercase;line-height:1.2;overflow:hidden;display:-webkit-box;-webkit-box-orient:vertical;word-break:break-word}
.etq-meio{flex:1;display:flex;align-items:center;justify-content:space-between;gap:1mm;min-height:0}
.etq-preco{display:flex;flex-direction:column;line-height:1;flex:none}
.etq-de{text-decoration:line-through;color:#333}
.etq-por{font-weight:800;white-space:nowrap;letter-spacing:-0.02em}
.etq-un{font-weight:600}
.etq-rs{font-size:0.42em;font-weight:800;margin-right:0.25em}
.etq-cod{font-family:Consolas,"Courier New",monospace;color:#222;white-space:nowrap;align-self:flex-end;min-width:0;overflow:hidden;text-overflow:ellipsis}
.etq-barras{display:flex;flex-direction:column;align-items:center;justify-content:flex-end}
.etq-barras .bc{display:block;width:100%;height:auto}
.etq-barras .bc[width]{width:auto;max-width:none;flex:none}
/* A cabeça térmica só imprime preto ou nada: cinza vira pontilhado. */
.termica .etq,.termica .etq *{color:#000!important}
.etq-bc-txt{font-family:Consolas,"Courier New",monospace;line-height:1;letter-spacing:0.05em;max-width:100%;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.etq-sem{color:#666;font-style:italic;border:0.2mm dashed #999;align-items:center;justify-content:center}

/* Porte P — até 22 mm de altura: nome numa linha, sem código interno. */
.etq-p{padding:1.2mm}
.etq-p .etq-nome{font-size:5.5pt;-webkit-line-clamp:1}
.etq-p .etq-por{font-size:9pt}
.etq-p .etq-de{font-size:4.5pt}
.etq-p .etq-un{font-size:5pt}
.etq-p .etq-barras{height:9mm}
.etq-p .etq-bc-txt{font-size:5pt}

/* Porte M — até 34 mm. */
.etq-m{padding:1.8mm}
.etq-m .etq-nome{font-size:6.5pt;-webkit-line-clamp:2}
.etq-m .etq-por{font-size:12pt}
.etq-m .etq-de{font-size:5.5pt}
.etq-m .etq-un{font-size:6.5pt}
.etq-m .etq-cod{font-size:5pt}
.etq-m .etq-barras{height:11.5mm}
.etq-m .etq-bc-txt{font-size:5.5pt}

/* Porte G — gôndola. */
.etq-g{padding:2.2mm}
.etq-g .etq-nome{font-size:8.5pt;-webkit-line-clamp:2}
.etq-g .etq-por{font-size:17pt}
.etq-g .etq-de{font-size:7pt}
.etq-g .etq-un{font-size:8pt}
.etq-g .etq-cod{font-size:6pt}
.etq-g .etq-barras{height:15mm}
.etq-g .etq-bc-txt{font-size:6.5pt}

/* Gôndola — nome em cima; código à esquerda, preço à direita. As medidas
   vêm em variáveis calculadas por etiqueta (gondola.js). */
.etq-gond{padding:var(--pad)}
.etq-gond .etq-nome{font-size:var(--fn);-webkit-line-clamp:var(--ln);text-align:center;margin-bottom:0.6mm}
.etq-gond .etq-linha{flex:1;display:flex;align-items:flex-end;justify-content:space-between;gap:1.5mm;min-height:0}
.etq-gond .etq-esq{width:var(--bw);flex:none;display:flex;flex-direction:column;align-items:flex-start}
.etq-gond .etq-barras{width:100%}
.etq-gond .etq-bc-txt{font-size:var(--fc)}
.etq-gond .etq-cod{font-size:var(--fs);align-self:flex-start}
.etq-gond .etq-preco{align-items:flex-end;justify-content:flex-end}
.etq-gond .etq-por{font-size:var(--fp);line-height:1;letter-spacing:-0.03em}
.etq-gond .etq-de{font-size:var(--fs)}
.etq-gond .etq-un{font-size:0.3em}

/* Só na tela: a barra de instrução e um fundo para ver a página. */
.barra-tela{position:sticky;top:0;z-index:2;display:flex;gap:16px;align-items:center;justify-content:space-between;
  padding:10px 16px;background:#0f172a;color:#f8fafc;font-size:13px;line-height:1.4}
.barra-tela small{color:#cbd5e1}
.barra-tela button{flex:none;padding:8px 14px;border:0;border-radius:6px;background:#22c55e;color:#04210f;font-weight:700;cursor:pointer}
@media screen{
  html,body{background:#e2e8f0}
  .folha{margin:16px auto;background:#fff;box-shadow:0 1px 4px rgba(0,0,0,.25)}
}
@media print{.barra-tela{display:none}}
`;
