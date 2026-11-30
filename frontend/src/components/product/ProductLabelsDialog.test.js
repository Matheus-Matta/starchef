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
});
