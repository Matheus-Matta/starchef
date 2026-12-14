import { nextTick, reactive, ref } from "vue";
import { describe, expect, it } from "vitest";

import { useCamposTravados, valorTravado } from "./useCamposTravados";

const pergunta = { name: "ask_print_danfe", travadoPor: { campo: "nfce_emission_mode", valores: ["on_print"], valor: true } };

describe("useCamposTravados", () => {
  it("campo sem trava ou com a trava fora de vigor fica livre", () => {
    expect(valorTravado({ name: "x" }, {})).toBeUndefined();
    expect(valorTravado(pergunta, { nfce_emission_mode: "always" })).toBeUndefined();
  });

  it("escolher emitir ao confirmar a impressão liga a pergunta do DANFE", async () => {
    // Sem a pergunta, o modo "ao imprimir" nunca emitiria nota nenhuma.
    const formData = reactive({ nfce_emission_mode: "always", ask_print_danfe: false });
    useCamposTravados(ref([pergunta]), formData);

    formData.nfce_emission_mode = "on_print";
    await nextTick();

    expect(formData.ask_print_danfe).toBe(true);
  });
});
