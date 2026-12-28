import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { api } from "../../services/api";
import SmartTefActions from "./SmartTefActions.vue";

const avisos = vi.fn();
vi.mock("../../services/api", () => ({ api: { get: vi.fn(), post: vi.fn() } }));
vi.mock("primevue/usetoast", () => ({ useToast: () => ({ add: avisos }) }));

const Button = { props: ["label"], template: "<button type='button'>{{ label }}</button>" };
const Dialog = { props: ["visible"], template: "<div v-if='visible'><slot /></div>" };
const PENDENTE = { id: "c1", status: "PDT", status_label: "Na maquininha", valor: "25.00" };
const PAGA = { ...PENDENTE, status: "CNC", status_label: "Concluída", pagamento: "p1" };

async function cobrando() {
  api.get.mockResolvedValue({ data: { disponivel: true, serial_pos: "" } });
  api.post.mockResolvedValueOnce({ data: PENDENTE });
  const tela = mount(SmartTefActions, {
    props: { order: { id: "o1", restaurant: "r1", status: "open", payment_status: "pending" } },
    global: { stubs: { Button, Dialog, Dropdown: true, InputNumber: true, InputText: true } },
  });
  await flushPromises();
  await clicar(tela, "Cobrar na maquininha");
  await tela.get("form").trigger("submit");
  await flushPromises();
  return tela;
}
async function clicar(tela, texto) {
  await tela.findAll("button").find((b) => b.text() === texto).trigger("click");
  await flushPromises();
}
function adiada() {
  let resolver;
  const promessa = new Promise((ok) => { resolver = ok; });
  return { promessa, resolver };
}

describe("cobrança na maquininha", () => {
  beforeEach(() => { vi.resetAllMocks(); vi.useFakeTimers(); });
  afterEach(() => vi.useRealTimers());

  it("com o Smart TEF lento, faz uma consulta por vez e avisa uma vez só", async () => {
    const tela = await cobrando();
    const lenta = adiada();
    api.post.mockReturnValue(lenta.promessa);
    await vi.advanceTimersByTimeAsync(20_000);
    expect(api.post).toHaveBeenCalledTimes(2); // cobrar + UMA consulta
    lenta.resolver({ data: PAGA });
    await flushPromises();
    expect(avisos).toHaveBeenCalledTimes(1);
    expect(tela.emitted("changed")).toHaveLength(1);
  });

  it("a consulta que volta depois do cancelamento não prende a tela em espera", async () => {
    const tela = await cobrando();
    const velha = adiada();
    api.post.mockReturnValueOnce(velha.promessa);
    await vi.advanceTimersByTimeAsync(4000);
    api.post.mockResolvedValueOnce({ data: { ...PENDENTE, status: "CAN_ERP", status_label: "Cancelada" } });
    await clicar(tela, "Cancelar cobrança");
    velha.resolver({ data: PENDENTE });
    await flushPromises();
    expect(tela.text()).toContain("Cancelada");
  });

  it("dá para sair da espera sem perder a cobrança", async () => {
    const tela = await cobrando();
    await clicar(tela, "Acompanhar depois");
    expect(tela.find(".smarttef-espera").exists()).toBe(false);
    await vi.advanceTimersByTimeAsync(20_000);
    expect(api.post).toHaveBeenCalledTimes(1);
  });
});
