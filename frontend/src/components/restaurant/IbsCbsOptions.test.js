import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";

import IbsCbsOptions from "./IbsCbsOptions.vue";

const padrao = {
  aliquotas: { 2027: { cbs: "10.40", ibs_uf: "0.05", ibs_mun: "0.05" } },
  cobranca_desde: "2027-03-01", apos_cobranca: "recusar", codigo_padrao: "integral",
  enviar_no_simples: false, base_sem_tributos: true, taxa_servico_na_base: true,
};
const montar = (mudancas = {}) => mount(IbsCbsOptions, { props: { value: { ...padrao, ...mudancas, padrao } } });
const enviado = (tela) => tela.emitted("update")[0][0];

describe("regras de IBS/CBS da loja", () => {
  it("vem preenchida com o padrão", () => {
    const tela = montar();
    expect(tela.get('[data-test="cbs-2027"]').element.value).toBe("10,40");
    expect(tela.text()).toContain("No padrão do sistema");
    expect(tela.find('[data-test="voltar-padrao"]').exists()).toBe(false);
  });

  it("aceita vírgula na alíquota e manda ponto para o servidor", async () => {
    const tela = montar();
    await tela.get('[data-test="cbs-2027"]').setValue("9,5");
    expect(enviado(tela).aliquotas[2027].cbs).toBe("9.5");
    expect(padrao.aliquotas[2027].cbs).toBe("10.40");
  });

  it("cadastra o ano seguinte a partir do anterior", async () => {
    const tela = montar();
    await tela.get('[data-test="novo-ano"]').trigger("click");
    expect(enviado(tela).aliquotas[2028]).toEqual(padrao.aliquotas[2027]);
  });

  it("volta ao padrão quando a loja mudou alguma coisa", async () => {
    const tela = montar({ taxa_servico_na_base: false });
    expect(tela.text()).toContain("Alteradas por esta loja");
    await tela.get('[data-test="voltar-padrao"]').trigger("click");
    expect(enviado(tela)).toEqual({ ...padrao, padrao });
  });
});
