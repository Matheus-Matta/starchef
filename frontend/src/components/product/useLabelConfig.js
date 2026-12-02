/**
 * Configuração de impressão das etiquetas, lembrada no navegador.
 *
 * A loja imprime sempre na mesma impressora e no mesmo rolo: pedir formato,
 * medidas e calibração toda vez seria trabalho jogado fora. A "posição
 * inicial" NÃO é lembrada — ela vale só para a folha que está na bandeja agora.
 */
import { ref, watch } from "vue";
import { getBrowserValue, setBrowserValue } from "../../services/browserPersistence";
import { FOLHAS, FOLHA_PADRAO } from "../../utils/productLabels/modelos";
import { ROLO_PADRAO } from "../../utils/productLabels/rolo";

const CHAVE = "starchef.etiquetaProduto.config";

export const CONFIG_PADRAO = {
  papel: "rolo",
  rolo: { ...ROLO_PADRAO },
  folhaId: FOLHA_PADRAO,
  disposicao: "auto",
  mostrarPreco: true,
  mostrarCodigo: true,
  contorno: false,
  rotacao: 0,
  dpi: 203,
  ajusteX: 0,
  ajusteY: 0,
};

/**
 * A versão anterior guardava um `modeloId` de uma lista de modelos prontos
 * ("termica-2col-40x25"). Hoje o rolo é descrito pelo formato; aqui o modelo
 * antigo vira o formato equivalente, para ninguém perder a calibração.
 */
export function configDaVersaoAntiga(salvo = {}) {
  const id = salvo.modeloId;
  if (!id) return {};
  if (FOLHAS.some((folha) => folha.id === id)) return { papel: "folha", folhaId: id };
  if (id === "personalizado") return { papel: "rolo", rolo: { ...(salvo.personalizado || {}) } };
  const m = /^termica-(?:(\d)col-)?([\d.]+)x([\d.]+)$/.exec(id);
  if (!m) return {};
  return { papel: "rolo", rolo: { largura: Number(m[2]), altura: Number(m[3]), colunas: Number(m[1] || 1) } };
}

function lerSalvo() {
  try {
    const { modeloId, personalizado, ...salvo } = JSON.parse(getBrowserValue(CHAVE) || "{}");
    const antigo = configDaVersaoAntiga({ modeloId, personalizado });
    const rolo = { ...ROLO_PADRAO, ...(salvo.rolo || {}), ...(antigo.rolo || {}) };
    return { ...CONFIG_PADRAO, ...salvo, ...antigo, rolo };
  } catch {
    // JSON corrompido ou armazenamento bloqueado: começa do padrão.
    return { ...CONFIG_PADRAO, rolo: { ...ROLO_PADRAO } };
  }
}

export function useLabelConfig() {
  const config = ref(lerSalvo());
  watch(config, (valor) => setBrowserValue(CHAVE, JSON.stringify(valor)), { deep: true });
  return config;
}
