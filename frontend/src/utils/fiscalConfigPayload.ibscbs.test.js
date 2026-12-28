import { expect, it } from "vitest";

import { buildFiscalConfigPayload } from "./fiscalConfigPayload";

it("as opções de IBS/CBS seguem inteiras quando o certificado vai junto", () => {
  const payload = buildFiscalConfigPayload({
    form: { series: 1, uf: "rj", ibs_cbs_opcoes: { cobranca_desde: "2027-06-01" } },
    editableFields: ["ibs_cbs_opcoes"], secretFields: [], certificateFile: new Blob(["x"]),
  });
  expect(payload.get("ibs_cbs_opcoes")).toBe('{"cobranca_desde":"2027-06-01"}');
});
