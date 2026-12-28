import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { api } from "../../services/api";
import InboundManifestDialog from "./InboundManifestDialog.vue";

vi.mock("../../services/api", () => ({ api: { post: vi.fn() } }));
vi.mock("primevue/usetoast", () => ({ useToast: () => ({ add: vi.fn() }) }));

const invoice = { id: "n1", number: "137015", supplier_name: "Frigorífico", xml_status: "summary_only", science_status: "pending" };
const montar = (props) => mount(InboundManifestDialog, {
  props: { visible: true, invoice, ...props },
  global: { stubs: { Textarea: true, Dialog: { props: ["header"], template: "<div><h1>{{ header }}</h1><slot /><slot name='footer' /></div>" } } },
});

describe("manifestação da nota de entrada", () => {
  beforeEach(() => vi.clearAllMocks());

  it("só confirma depois de o usuário dizer que recebeu a mercadoria", async () => {
    api.post.mockResolvedValue({ data: { message: "ok", invoice } });
    const tela = montar({ mode: "confirm" });
    const enviar = tela.get('[data-test="send"]');
    expect(enviar.attributes("disabled")).toBeDefined();

    await tela.get('input[type="checkbox"]').setValue(true);
    await enviar.trigger("click");
    await flushPromises();
    expect(api.post).toHaveBeenCalledWith("/inbound-nfe/n1/manifest/", { event: "confirm", reason: "", goods_received: true });
    expect(tela.emitted("done")).toBeTruthy();
  });

  it("ciência vencida na SEFAZ vira a oferta de confirmar ou importar, sem confirmar sozinha", async () => {
    api.post.mockRejectedValue({
      response: { status: 409, data: { success: false, status_code: 409, error: { code: "science_deadline_expired", message: "venceu" } } },
    });
    const tela = montar({ mode: "science" });
    await tela.get('[data-test="send"]').trigger("click");
    await flushPromises();
    expect(tela.get("h1").text()).toBe("Confirmar a operação?");
    expect(tela.text()).toContain("Importar XML");
    expect(tela.text()).toContain("O prazo de 10 dias");
    expect(api.post).toHaveBeenCalledTimes(1);
  });
});
