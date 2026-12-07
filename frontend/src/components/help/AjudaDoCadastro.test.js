import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";

import { posControleAjuda } from "../../config/posControleAjuda";
import { posControleIntegracao, posControleVendas } from "../../config/posControleResource";
import AjudaDoCadastro from "./AjudaDoCadastro.vue";

const DialogFalso = { template: '<div v-if="visible" role="dialog"><slot /></div>', props: ["visible", "header"] };

function montar(ajuda) {
  return mount(AjudaDoCadastro, { props: { ajuda }, global: { stubs: { Dialog: DialogFalso } } });
}

describe("botão Como configurar", () => {
  it("só mostra o passo a passo quando a pessoa clica", async () => {
    const wrapper = montar(posControleAjuda);
    expect(wrapper.get("button").text()).toContain("Como configurar");
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false);

    await wrapper.get("button").trigger("click");
    const texto = wrapper.get('[role="dialog"]').text();
    expect(texto).toContain("Passo a passo");
    expect(texto).toContain("Testar conexão");
    expect(texto).toContain("Sincronizar produtos");
  });

  it("numera os passos e mostra o exemplo do mapa de formas", async () => {
    const wrapper = montar(posControleAjuda);
    await wrapper.get("button").trigger("click");
    // POS Controle e Smart TEF: cada seção numera os próprios passos.
    const passos = posControleAjuda.secoes.flatMap((s) => s.passos || []);
    expect(wrapper.findAll("ol")).toHaveLength(2);
    expect(wrapper.findAll("ol li")).toHaveLength(passos.length);
    expect(wrapper.get("pre").text()).toContain('"1": "Dinheiro"');
  });

  it("aparece na integração e na lista de vendas", () => {
    expect(posControleIntegracao.pro.ajuda).toBe(posControleAjuda);
    expect(posControleVendas.pro.ajuda).toBe(posControleAjuda);
  });

  it("o texto cita os botões pelo nome que eles têm na tela", () => {
    // Renomear um botão sem revisar a ajuda deixaria o passo a passo mentindo.
    const rotulos = posControleIntegracao.pro.rowActions.map((acao) => acao.label);
    const texto = JSON.stringify(posControleAjuda);
    for (const rotulo of ["Testar conexão", "Sincronizar produtos", "Gerar novo endereço do webhook", "Testar V3New (pedidos e impressão)", "Testar Smart TEF", "Configurar webhook do Smart TEF"]) {
      expect(rotulos).toContain(rotulo);
      expect(texto).toContain(rotulo);
    }
    const campos = posControleIntegracao.formFields.map((campo) => campo.label);
    expect(campos).toContain("Integração ativa");
    expect(texto).toContain("Integração ativa");
    expect(campos).toContain("Última resposta da V3New");
    expect(texto).toContain("Última resposta da V3New");
  });
});
