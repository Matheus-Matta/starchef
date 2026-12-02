import { flushPromises, mount } from "@vue/test-utils";
import PrimeVue from "primevue/config";
import ToastService from "primevue/toastservice";
import { describe, expect, it, vi } from "vitest";

const impressoes = [];
vi.mock("../../utils/productLabels/folha", async (original) => ({
  ...(await original()),
  imprimirEtiquetas: (lista, modelo, opcoes) => (impressoes.push({ lista, modelo, opcoes }), true),
}));

const { default: ProductLabelsDialog } = await import("./ProductLabelsDialog.vue");

const produtos = [
  { id: "p1", name: "Arroz 5kg", ean: "7891000100103", internal_code: "A1", current_price: "29.90" },
  { id: "p2", name: "Feijão 1kg", ean: "", internal_code: "F1", current_price: "8.50" },
];

function montar() {
  return mount(ProductLabelsDialog, {
    props: { visible: true, products: produtos },
    global: {
      plugins: [PrimeVue, ToastService],
      stubs: { Dialog: { template: "<div><slot /><slot name=\"footer\" /></div>" } },
    },
  });
}

const botao = (tela, texto) => tela.findAll("button").find((b) => b.text().includes(texto));

describe("etiquetas de produto em lote", () => {
  it("a quantidade 'para todos' vale para cada produto e tudo sai num documento só", async () => {
    // Defeito que impede: uma janela de impressão por produto (o operador
    // teria de imprimir N vezes) ou a quantidade geral sendo ignorada.
    const tela = montar();
    tela.vm.$.setupState.paraTodos = 3;
    await botao(tela, "Aplicar").trigger("click");
    await botao(tela, "Imprimir / Gerar PDF").trigger("click");
    await flushPromises();

    expect(impressoes).toHaveLength(1);
    const nomes = impressoes[0].lista.map((d) => d.nome);
    expect(nomes).toEqual(["Arroz 5kg", "Arroz 5kg", "Arroz 5kg", "Feijão 1kg", "Feijão 1kg", "Feijão 1kg"]);
    expect(tela.emitted("update:visible").at(-1)).toEqual([false]);
  });

  it("mostra qual código de barras cada produto vai receber", () => {
    const texto = montar().text();
    expect(texto).toContain("EAN-13: 7891000100103");
    expect(texto).toContain("Code 128: F1");
  });

  it("diz qual papel configurar no driver, já com o giro", async () => {
    // Defeito que impede: driver com papel diferente da página e o navegador
    // "ajustando" a etiqueta — ela sai ampliada, espalhada por duas.
    const tela = montar();
    tela.vm.$.setupState.config.papel = "rolo";
    tela.vm.$.setupState.config.rolo = { largura: 35, altura: 50, colunas: 1 };
    tela.vm.$.setupState.config.rotacao = 90;
    await flushPromises();
    expect(tela.text()).toContain("Papel no driver da impressora: 50 × 35 mm");
    expect(tela.text()).toContain("Escala 100%");
  });

  it("na folha A4 o giro não vale: a prévia e o papel são os da folha", async () => {
    // Defeito que impede: giro salvo do rolo deitando a folha A4 na impressão
    // enquanto a prévia (sem giro) mostrava a folha em pé.
    const tela = montar();
    tela.vm.$.setupState.config.papel = "folha";
    tela.vm.$.setupState.config.folhaId = "a4-65";
    tela.vm.$.setupState.config.rotacao = 90;
    await flushPromises();
    expect(tela.text()).toContain("Papel no driver da impressora: 210 × 297 mm");
    expect(tela.vm.$.setupState.opcoes.rotacao).toBe(0);
  });

  it("avisa o produto cujo código não cabe na medida escolhida", async () => {
    // Defeito que impede: descobrir só no caixa que o código saiu cortado.
    const tela = mount(ProductLabelsDialog, {
      props: { visible: true, products: [{ id: "p3", name: "Pão", ean: "", internal_code: "PADARIA-PAO-FRANCES-0001", current_price: "19.90" }] },
      global: { plugins: [PrimeVue, ToastService], stubs: { Dialog: { template: "<div><slot /><slot name=\"footer\" /></div>" } } },
    });
    tela.vm.$.setupState.config.papel = "rolo";
    tela.vm.$.setupState.config.rolo = { largura: 30, altura: 20, colunas: 1 };
    await flushPromises();
    expect(tela.text()).toContain("não cabe nesta medida");
    tela.vm.$.setupState.config.rolo = { largura: 100, altura: 30, colunas: 1 };
    await flushPromises();
    expect(tela.text()).not.toContain("não cabe nesta medida");
  });
});
