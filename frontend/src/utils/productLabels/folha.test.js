import { describe, expect, it } from "vitest";
import { distribuirEtiquetas, documentoDeEtiquetas, paginar } from "./folha";
import { FOLHAS, folhaPorId } from "./modelos";
import { TAMANHOS_COMUNS, modeloDoRolo } from "./rolo";

const rolo = (largura, altura, colunas = 1) => modeloDoRolo({ largura, altura, colunas });

const produto = { id: "1", name: "Refrigerante <Lata>", ean: "7891000100103", internal_code: "PRD-1", current_price: "6.50", compare_at_price: "7.90", pricing_unit: "unit" };

describe("etiquetas de produto", () => {
  it("repete pelas cópias e deixa posições vazias para a folha já usada", () => {
    const lista = distribuirEtiquetas([{ product: produto, copias: 3 }], { inicio: 4 });
    expect(lista).toHaveLength(6);
    expect(lista.slice(0, 3)).toEqual([null, null, null]);
    expect(lista[3].preco).toBe(6.5);
    expect(lista[3].precoDe).toBe(7.9);
  });

  it("quebra em páginas pelo tamanho da cartela", () => {
    const lista = distribuirEtiquetas([{ product: produto, copias: 70 }]);
    expect(paginar(lista, folhaPorId("a4-65")).map((p) => p.length)).toEqual([65, 5]);
    expect(paginar(lista, rolo(40, 25))).toHaveLength(70);
  });

  it("cada cartela cabe dentro da página (nenhuma etiqueta sai cortada)", () => {
    // Defeito que impede: medida digitada errada empurrando a última coluna/linha para fora do papel.
    const rolos = TAMANHOS_COMUNS.flatMap(([w, h]) => [1, 2, 3].map((c) => rolo(w, h, c)));
    for (const m of [...FOLHAS, ...rolos]) {
      const margem = m.margem || { top: 0, left: 0 };
      const gap = m.gap || { x: 0, y: 0 };
      const largura = margem.left + m.colunas * m.etiqueta.w + (m.colunas - 1) * gap.x;
      const altura = margem.top + m.linhas * m.etiqueta.h + (m.linhas - 1) * gap.y;
      expect(largura, m.id).toBeLessThanOrEqual(m.pagina.w + 0.01);
      expect(altura, m.id).toBeLessThanOrEqual(m.pagina.h + 0.01);
    }
  });

  it("gera a página no tamanho físico do modelo e escapa o nome", () => {
    const html = documentoDeEtiquetas(distribuirEtiquetas([{ product: produto, copias: 1 }]), rolo(40, 25), { mostrarPreco: true });
    expect(html).toContain("@page{size:40mm 25mm;margin:0}");
    expect(html).toContain("Refrigerante &lt;Lata&gt;");
    expect(html).toContain("R$");
    expect(html).not.toContain("<Lata>");
  });

  it("esconde o preço quando pedido", () => {
    const html = documentoDeEtiquetas(distribuirEtiquetas([{ product: produto, copias: 1 }]), rolo(50, 30), { mostrarPreco: false });
    expect(html).not.toContain(`class="etq-preco"`);
  });
});

describe("gôndola e configuração de impressão", () => {
  it("escolhe a gôndola sozinha na etiqueta larga e a vertical na quadrada", async () => {
    const { disposicaoEfetiva } = await import("./etiqueta");
    expect(disposicaoEfetiva(rolo(100, 30))).toBe("gondola");
    expect(disposicaoEfetiva(rolo(40, 25))).toBe("vertical");
    expect(disposicaoEfetiva(rolo(40, 25), "gondola")).toBe("gondola");
  });

  it("imprime 'R$' separado do valor, como no cartaz de mercado", () => {
    const html = documentoDeEtiquetas(distribuirEtiquetas([{ product: produto, copias: 1 }]), rolo(100, 30), {});
    expect(html).toContain(`<span class="etq-rs">R$</span>6,50`);
    expect(html).toContain("etq-gond");
  });

  it("o preço da gôndola nunca é mais largo que o espaço à direita do código", async () => {
    // Defeito que impede: preço de 4 dígitos (R$ 1.234,56) vazando da borda da tira.
    const { medidasDaGondola } = await import("./gondola");
    const modelo = rolo(80, 30);
    const g = medidasDaGondola(modelo, { preco: 1234.56, porKg: true, codigoInterno: "" }, {});
    const fonte = Number(/--fp:([\d.]+)mm/.exec(g.estilo)[1]);
    const larguraPreco = (8 + 2.2) * 0.6 * fonte + fonte;
    expect(g.barrasW + larguraPreco).toBeLessThanOrEqual(modelo.etiqueta.w);
  });

  it("monta o rolo a partir do formato: quantas lado a lado e a medida de cada", () => {
    const m = modeloDoRolo({ largura: 30, altura: 20, colunas: 3, espacoColunas: 2, margemLateral: 1.5 });
    expect(m.pagina).toEqual({ w: 1.5 * 2 + 30 * 3 + 2 * 2, h: 20 });
    expect(m.colunas).toBe(3);
  });

  it("o ajuste fino desloca todas as etiquetas", () => {
    const html = documentoDeEtiquetas(distribuirEtiquetas([{ product: produto, copias: 1 }]), rolo(40, 25), { ajusteX: 1.5, ajusteY: -0.5 });
    expect(html).toContain("translate(1.5mm,-0.5mm)");
  });

  it("gira a impressão 180° sem mudar o papel", () => {
    // Defeito que impede: impressora que puxa o rolo ao contrário imprimindo
    // a etiqueta de cabeça para baixo, sem jeito de corrigir pelo sistema.
    const html = documentoDeEtiquetas(distribuirEtiquetas([{ product: produto, copias: 1 }]), rolo(40, 25, 2), { rotacao: 180 });
    expect(html).toContain("@page{size:85mm 25mm;margin:0}");
    expect(html).toContain("translate(85mm,25mm) rotate(180deg)");
  });

  it("gira 90° trocando largura e altura do papel", () => {
    const html = documentoDeEtiquetas(distribuirEtiquetas([{ product: produto, copias: 1 }]), rolo(40, 25), { rotacao: 90, ajusteX: 1 });
    expect(html).toContain("@page{size:25mm 40mm;margin:0}");
    expect(html).toContain("translate(1mm,0mm) translate(25mm,0mm) rotate(90deg)");
  });

  it("o rolo de 2 colunas põe uma etiqueta em cada coluna", () => {
    // Defeito que impede: modelo de 1 coluna num rolo de 2 espalhando uma etiqueta pelas duas.
    const lista = distribuirEtiquetas([{ product: produto, copias: 2 }]);
    const modelo = rolo(40, 25, 2);
    expect(paginar(lista, modelo)).toHaveLength(1);
    const html = documentoDeEtiquetas(lista, modelo, {});
    expect(html).toContain("left:1.5mm;top:0mm");
    expect(html).toContain("left:43.5mm;top:0mm");
  });

  it("a prévia não abre a impressão sozinha", () => {
    const html = documentoDeEtiquetas(distribuirEtiquetas([{ product: produto, copias: 1 }]), rolo(40, 25), { previa: true });
    expect(html).not.toContain("window.print");
  });

  it("na térmica tudo sai em preto puro", () => {
    // Defeito que impede: cinza (#333 do preço riscado) virando pontilhado na
    // cabeça térmica, que só imprime preto ou nada.
    const html = documentoDeEtiquetas(distribuirEtiquetas([{ product: produto, copias: 1 }]), rolo(40, 25), {});
    expect(html).toContain(`<body class="termica">`);
  });

  it("o formato vale para qualquer impressora: única é a etiqueta, dupla é a fileira", () => {
    // Defeito que impede: depender de um modelo pronto com nome de marca —
    // rolo fora da lista (ou de outra marca) ficava sem como imprimir certo.
    const unica = rolo(35, 50);
    expect(unica.pagina).toEqual({ w: 35, h: 50 });
    expect(unica.nome).toBe("Rolo — etiqueta única 35 × 50 mm");
    const dupla = rolo(40, 25, 2);
    expect(dupla.pagina).toEqual({ w: 85, h: 25 });
    expect(dupla.nome).toBe("Rolo — etiqueta dupla 40 × 25 mm");
  });
});
