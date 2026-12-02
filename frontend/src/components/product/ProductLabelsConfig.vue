<template>
  <div class="lcfg">
    <ProductLabelsFormato v-model:config="config" :modelo="modelo" />

    <div class="lcfg__field">
      <span class="lcfg__label">Disposição</span>
      <SelectButton v-model="config.disposicao" :options="DISPOSICOES" option-label="label" option-value="value" :allow-empty="false" />
      <small class="lcfg__hint">"Gôndola" põe o código de barras à esquerda e o preço grande à direita.</small>
    </div>

    <div v-if="modelo.tipo === 'termica'" class="lcfg__field">
      <span class="lcfg__label">Resolução da impressora</span>
      <SelectButton v-model="config.dpi" :options="RESOLUCOES" option-label="label" option-value="value" :allow-empty="false" />
      <small class="lcfg__hint">Está na etiqueta embaixo da impressora ou no manual. Na dúvida, 203 dpi: é a da maioria.</small>
      <small v-if="avisoDoCodigo" class="lcfg__aviso">{{ avisoDoCodigo }}</small>
    </div>

    <div v-if="modelo.tipo === 'termica'" class="lcfg__field">
      <span class="lcfg__label">Girar impressão</span>
      <SelectButton v-model="config.rotacao" :options="GIROS" option-label="label" option-value="value" :allow-empty="false" />
      <small class="lcfg__hint">Saiu de cabeça para baixo? Use 180°. Saiu deitada (o texto correndo no sentido em que o papel sai)? Use 90° ou 270°.</small>
    </div>

    <div v-if="modelo.tipo === 'folha'" class="lcfg__field">
      <span class="lcfg__label">Começar na posição</span>
      <InputNumber v-model="inicio" :min="1" :max="porPagina" class="lcfg__curto" />
      <small class="lcfg__hint">Para reaproveitar folha já usada: 1 = canto superior esquerdo, contando da esquerda para a direita.</small>
    </div>

    <div class="lcfg__checks">
      <label><Checkbox v-model="config.mostrarPreco" binary /> Mostrar preço</label>
      <label><Checkbox v-model="config.mostrarCodigo" binary /> Mostrar código interno</label>
      <label><Checkbox v-model="config.contorno" binary /> Contorno para conferir alinhamento</label>
    </div>

    <details class="lcfg__ajuste">
      <summary>Ajuste fino da impressora</summary>
      <small class="lcfg__hint">Se a impressão sai deslocada, corrija aqui. Positivo = para a direita / para baixo.</small>
      <div class="lcfg__grid">
        <label><span class="lcfg__label">Horizontal (mm)</span><InputNumber v-model="config.ajusteX" :min="-10" :max="10" :max-fraction-digits="1" show-buttons :step="0.5" /></label>
        <label><span class="lcfg__label">Vertical (mm)</span><InputNumber v-model="config.ajusteY" :min="-10" :max="10" :max-fraction-digits="1" show-buttons :step="0.5" /></label>
      </div>
    </details>
  </div>
</template>

<script setup>
// Painel de configuração da impressão. Só edita o objeto `config` (lembrado
// pelo `useLabelConfig`) e a `inicio`; quem gera é o ProductLabelsDialog.
import { computed } from "vue";
import Checkbox from "primevue/checkbox";
import InputNumber from "primevue/inputnumber";
import SelectButton from "primevue/selectbutton";
import { encodeEan } from "../../utils/barcode/ean";
import { moduloDoCodigo } from "../../utils/barcode/svg";
import { larguraDoCodigo } from "../../utils/productLabels/etiqueta";
import { etiquetasPorPagina, pontoDaImpressora } from "../../utils/productLabels/modelos";
import ProductLabelsFormato from "./ProductLabelsFormato.vue";

const config = defineModel("config", { type: Object, required: true });
const inicio = defineModel("inicio", { type: Number, default: 1 });
const props = defineProps({ modelo: { type: Object, required: true } });

const porPagina = computed(() => etiquetasPorPagina(props.modelo));

const DISPOSICOES = [
  { label: "Automática", value: "auto" },
  { label: "Vertical", value: "vertical" },
  { label: "Gôndola", value: "gondola" },
];

const RESOLUCOES = [
  { label: "203 dpi", value: 203 },
  { label: "300 dpi", value: 300 },
];

// A barra do EAN numa etiqueta estreita fica abaixo do mínimo GS1 (0,264 mm):
// a maioria dos leitores de caixa lê, mas é bom o operador saber por quê.
const avisoDoCodigo = computed(() => {
  const ean = encodeEan("7891000100103");
  const largura = larguraDoCodigo(props.modelo, config.value);
  const m = moduloDoCodigo(ean, largura, pontoDaImpressora(props.modelo, config.value.dpi));
  if (m.gs1) return "";
  return `EAN-13 sai com barra de ${m.mm.toFixed(2).replace(".", ",")} mm (${m.pontos} pontos), abaixo do mínimo GS1 de 0,264 mm. Lê na maioria dos leitores; para o padrão completo, use uma etiqueta mais larga.`;
});

const GIROS = [0, 90, 180, 270].map((value) => ({ label: `${value}°`, value }));
</script>

<style scoped>
.lcfg { display: flex; flex-direction: column; gap: 0.9rem; }
.lcfg__field, .lcfg__grid label { display: flex; flex-direction: column; gap: 0.3rem; }
.lcfg__label { font-size: 0.78rem; font-weight: 600; color: var(--text-color-secondary, #64748b); }
.lcfg__hint { color: var(--text-color-secondary, #64748b); font-size: 0.72rem; }
.lcfg__grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(140px, 1fr)); gap: 0.6rem; }
.lcfg__grid :deep(.p-inputnumber-input) { width: 100%; }
.lcfg__aviso { color: #b45309; font-size: 0.72rem; }
.lcfg__curto { width: 8rem; }
.lcfg__checks { display: flex; flex-direction: column; gap: 0.45rem; }
.lcfg__checks label { display: flex; align-items: center; gap: 0.5rem; cursor: pointer; }
.lcfg__ajuste summary { cursor: pointer; font-size: 0.85rem; font-weight: 600; margin-bottom: 0.4rem; }
</style>
