import { describe, expect, it } from "vitest";

import { deadlineText, xmlActionOf } from "./inboundSituation";

const resumo = { status: "summary", xml_status: "summary_only", science_status: "pending", manifestation_situation: "pending" };

describe("próximo passo para obter o XML da nota de entrada", () => {
  it.each([
    ["dentro do prazo, ciência", {}, "science"],
    ["ciência vencida, confirmação", { science_status: "deadline_expired" }, "confirm"],
    ["ciência aceita, só baixar", { science_status: "registered", manifestation_situation: "science_registered" }, "fetch"],
    ["passados os 90 dias, só importando", { science_status: "deadline_expired", manifestation_situation: "confirmed_by_deadline" }, "import"],
    ["a SEFAZ não distribui mais", { manifestation_situation: "confirmed", xml_status: "distribution_expired" }, "import"],
    ["XML já disponível", { xml_status: "full_xml_available" }, null],
    ["nota cancelada", { fiscal_status: "CANCELLED" }, null],
  ])("%s", (_nome, campos, esperado) => {
    expect(xmlActionOf({ ...resumo, ...campos })).toBe(esperado);
  });

  it("diz quando o prazo é só uma estimativa", () => {
    const data = () => "24/12/2026";
    expect(deadlineText({ days_left: 1 }, data)).toBe("vence em 1 dia (24/12/2026)");
    expect(deadlineText({ expired: true, days_left: 0 }, data, true)).toBe("terminou em 24/12/2026 — estimado pela emissão");
  });
});
