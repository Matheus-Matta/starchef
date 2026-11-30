/**
 * Configuração de impressão das etiquetas, lembrada no navegador.
 *
 * A loja imprime sempre na mesma impressora e no mesmo rolo: pedir modelo,
 * medidas e calibração toda vez seria trabalho jogado fora. A "posição
 * inicial" NÃO é lembrada — ela vale só para a folha que está na bandeja agora.
 */
import { ref, watch } from "vue";
import { getBrowserValue, setBrowserValue } from "../../services/browserPersistence";
import { MODELO_PADRAO, PERSONALIZADO_PADRAO } from "../../utils/productLabels/modelos";

const CHAVE = "starchef.etiquetaProduto.config";

export const CONFIG_PADRAO = {
  modeloId: MODELO_PADRAO,
  personalizado: { ...PERSONALIZADO_PADRAO },
  disposicao: "auto",
  mostrarPreco: true,
  mostrarCodigo: true,
  contorno: false,
  rotacao: 0,
  dpi: 203,
  ajusteX: 0,
  ajusteY: 0,
};

function lerSalvo() {
  try {
    const salvo = JSON.parse(getBrowserValue(CHAVE) || "{}");
    return {
      ...CONFIG_PADRAO,
      ...salvo,
      personalizado: { ...PERSONALIZADO_PADRAO, ...(salvo.personalizado || {}) },
    };
  } catch {
    // JSON corrompido ou armazenamento bloqueado: começa do padrão.
    return { ...CONFIG_PADRAO, personalizado: { ...PERSONALIZADO_PADRAO } };
  }
}

export function useLabelConfig() {
  const config = ref(lerSalvo());
  watch(config, (valor) => setBrowserValue(CHAVE, JSON.stringify(valor)), { deep: true });
  return config;
}
