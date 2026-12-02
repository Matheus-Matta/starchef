import { describe, expect, it } from "vitest";
import { configDaVersaoAntiga } from "./useLabelConfig";

describe("configuração salva antes do formato por padrão", () => {
  it("o modelo antigo de rolo vira o formato equivalente", () => {
    // Defeito que impede: quem já tinha calibrado a impressora perder a
    // escolha ao atualizar o painel.
    expect(configDaVersaoAntiga({ modeloId: "termica-2col-40x25" })).toEqual({ papel: "rolo", rolo: { largura: 40, altura: 25, colunas: 2 } });
    expect(configDaVersaoAntiga({ modeloId: "termica-100x30" })).toEqual({ papel: "rolo", rolo: { largura: 100, altura: 30, colunas: 1 } });
    expect(configDaVersaoAntiga({ modeloId: "termica-3col-33x22" }).rolo.colunas).toBe(3);
  });

  it("a folha e o personalizado antigos continuam valendo", () => {
    expect(configDaVersaoAntiga({ modeloId: "a4-24" })).toEqual({ papel: "folha", folhaId: "a4-24" });
    const personalizado = { largura: 35, altura: 50, colunas: 1, espacoColunas: 2, margemLateral: 0 };
    expect(configDaVersaoAntiga({ modeloId: "personalizado", personalizado })).toEqual({ papel: "rolo", rolo: personalizado });
  });

  it("configuração já no formato novo passa sem mudança", () => {
    expect(configDaVersaoAntiga({ papel: "rolo", rolo: { largura: 50, altura: 30, colunas: 1 } })).toEqual({});
  });
});
