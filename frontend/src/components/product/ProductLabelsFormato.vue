<template>
  <div class="lfmt">
    <div class="lfmt__campo">
      <span class="lfmt__rotulo">Tipo de papel</span>
      <SelectButton v-model="config.papel" :options="PAPEIS" option-label="label" option-value="value" :allow-empty="false" />
    </div>

    <label v-if="config.papel === 'folha'" class="lfmt__campo">
      <span class="lfmt__rotulo">Cartela</span>
      <Dropdown v-model="config.folhaId" :options="FOLHAS" option-label="nome" option-value="id" class="w-full" />
    </label>

    <template v-else>
      <div class="lfmt__campo">
        <span class="lfmt__rotulo">Etiquetas lado a lado no rolo</span>
        <SelectButton v-model="config.rolo.colunas" :options="LADO_A_LADO" option-label="label" option-value="value" :allow-empty="false" />
      </div>
      <div class="lfmt__campo">
        <span class="lfmt__rotulo">Medida de cada etiqueta — largura × altura (está na caixa do rolo)</span>
        <div class="lfmt__tamanhos">
          <button
            v-for="[w, h] in TAMANHOS_COMUNS" :key="`${w}x${h}`" type="button" class="lfmt__tamanho"
            :class="{ 'lfmt__tamanho--ativo': w === config.rolo.largura && h === config.rolo.altura }"
            @click="escolher(w, h)"
          >
            {{ w }} × {{ h }}
          </button>
        </div>
        <div class="lfmt__grade">
          <label><span class="lfmt__rotulo">Largura (mm)</span><InputNumber v-model="config.rolo.largura" :min="10" :max="200" :max-fraction-digits="1" /></label>
          <label><span class="lfmt__rotulo">Altura (mm)</span><InputNumber v-model="config.rolo.altura" :min="10" :max="200" :max-fraction-digits="1" /></label>
          <template v-if="config.rolo.colunas > 1">
            <label><span class="lfmt__rotulo">Espaço entre etiquetas (mm)</span><InputNumber v-model="config.rolo.espacoColunas" :min="0" :max="20" :max-fraction-digits="1" /></label>
            <label><span class="lfmt__rotulo">Margem nas bordas do rolo (mm)</span><InputNumber v-model="config.rolo.margemLateral" :min="0" :max="20" :max-fraction-digits="1" /></label>
          </template>
        </div>
      </div>
    </template>
    <small class="lfmt__dica">{{ modelo.descricao }}</small>
  </div>
</template>

<script setup>
// O formato da etiqueta pelo PADRÃO dela (papel, quantas lado a lado, medida),
// não pela marca da impressora: a mesma conta vale para qualquer térmica.
import Dropdown from "primevue/dropdown";
import InputNumber from "primevue/inputnumber";
import SelectButton from "primevue/selectbutton";
import { FOLHAS } from "../../utils/productLabels/modelos";
import { LADO_A_LADO, TAMANHOS_COMUNS } from "../../utils/productLabels/rolo";

const config = defineModel("config", { type: Object, required: true });
defineProps({ modelo: { type: Object, required: true } });

const PAPEIS = [
  { label: "Rolo (impressora de etiqueta)", value: "rolo" },
  { label: "Folha adesiva (A4/Carta)", value: "folha" },
];

function escolher(largura, altura) {
  config.value.rolo.largura = largura;
  config.value.rolo.altura = altura;
}
</script>

<style scoped>
.lfmt { display: flex; flex-direction: column; gap: 0.9rem; }
.lfmt__campo, .lfmt__grade label { display: flex; flex-direction: column; gap: 0.3rem; }
.lfmt__rotulo { font-size: 0.78rem; font-weight: 600; color: var(--text-color-secondary, #64748b); }
.lfmt__dica { color: var(--text-color-secondary, #64748b); font-size: 0.72rem; margin-top: -0.5rem; }
.lfmt__tamanhos { display: flex; flex-wrap: wrap; gap: 0.35rem; }
.lfmt__tamanho { padding: 0.25rem 0.55rem; border: 1px solid var(--surface-border, #cbd5e1); border-radius: 6px; background: var(--surface-card, #fff); color: inherit; font-size: 0.78rem; cursor: pointer; }
.lfmt__tamanho--ativo { border-color: var(--primary-color, #2563eb); background: var(--primary-color, #2563eb); color: var(--primary-color-text, #fff); }
.lfmt__grade { display: grid; grid-template-columns: repeat(auto-fill, minmax(130px, 1fr)); gap: 0.6rem; margin-top: 0.3rem; }
.lfmt__grade :deep(.p-inputnumber-input) { width: 100%; }
</style>
