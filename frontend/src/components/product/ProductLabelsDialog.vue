<template>
  <Dialog :visible="visible" modal header="Imprimir etiquetas de produto" :style="{ width: '960px' }" :breakpoints="{ '1000px': '96vw' }" @update:visible="emit('update:visible', $event)">
    <div class="plabels">
      <section class="plabels__col">
        <h4 class="plabels__titulo">Configuração de impressão</h4>
        <ProductLabelsConfig v-model:config="config" v-model:inicio="inicio" :modelo="modelo" />
      </section>

      <section class="plabels__col">
        <h4 class="plabels__titulo">Prévia</h4>
        <iframe class="plabels__previa" :srcdoc="previa" title="Prévia da etiqueta" :style="{ height: `${alturaDaPrevia}px` }" />
        <p class="plabels__papel">
          <i class="pi pi-info-circle" />
          <span>Papel no driver da impressora: <strong>{{ papel.w }} × {{ papel.h }} mm</strong> · Escala 100% (não "Ajustar").
            Papel diferente faz a etiqueta sair ampliada ou espalhada por duas.</span>
        </p>

        <div class="plabels__titulo-linha">
          <h4 class="plabels__titulo">Quantidade por produto ({{ itens.length }})</h4>
          <div class="plabels__todos">
            <span>Todos:</span>
            <InputNumber v-model="paraTodos" :min="0" :max="999" :input-style="{ width: '3.5rem', textAlign: 'center' }" />
            <Button label="Aplicar" size="small" severity="secondary" outlined @click="aplicarParaTodos" />
          </div>
        </div>
        <div class="plabels__lista">
          <div v-for="item in itens" :key="item.product.id" class="plabels__item">
            <div class="plabels__item-info">
              <strong>{{ item.product.name }}</strong>
              <small :class="{ 'plabels__aviso': !item.codigo }">{{ item.codigo || "Sem EAN nem código interno: sai sem código de barras" }}</small>
              <small v-if="avisoDoCodigo(item)" class="plabels__aviso">{{ avisoDoCodigo(item) }}</small>
            </div>
            <InputNumber v-model="item.copias" :min="0" :max="999" show-buttons button-layout="horizontal" :input-style="{ width: '3.2rem', textAlign: 'center' }" increment-button-icon="pi pi-plus" decrement-button-icon="pi pi-minus" />
          </div>
        </div>
      </section>
    </div>
    <template #footer>
      <span class="plabels__total">{{ totalDeEtiquetas }} etiqueta(s) de {{ itens.length }} produto(s) — sai tudo de uma vez</span>
      <Button label="Cancelar" severity="secondary" text @click="emit('update:visible', false)" />
      <Button label="Imprimir / Gerar PDF" icon="pi pi-print" :disabled="!totalDeEtiquetas" @click="gerar" />
    </template>
  </Dialog>
</template>

<script setup>
// Etiqueta de produto (gôndola/prateleira) para imprimir pelo navegador ou
// salvar em PDF. Recebe os produtos já carregados (linha da tabela, seleção
// ou o registro aberto) — não busca nada no servidor. Todas as etiquetas, de
// todos os produtos, saem num documento só.
import { computed, ref, watch } from "vue";
import Button from "primevue/button";
import Dialog from "primevue/dialog";
import InputNumber from "primevue/inputnumber";
import { useToast } from "primevue/usetoast";
import ProductLabelsConfig from "./ProductLabelsConfig.vue";
import { useLabelConfig } from "./useLabelConfig";
import { encodeProductBarcode, moduloDoCodigo } from "../../utils/barcode/svg";
import { dadosDaEtiqueta, larguraDoCodigo } from "../../utils/productLabels/etiqueta";
import { distribuirEtiquetas, documentoDeEtiquetas, imprimirEtiquetas } from "../../utils/productLabels/folha";
import { modeloDaConfig, papelGirado, pontoDaImpressora } from "../../utils/productLabels/modelos";

const props = defineProps({
  visible: { type: Boolean, default: false },
  products: { type: Array, default: () => [] },
});
const emit = defineEmits(["update:visible"]);
const toast = useToast();

const config = useLabelConfig();
const modelo = computed(() => modeloDaConfig(config.value));
const inicio = ref(1);
const itens = ref([]);
const paraTodos = ref(1);

watch(
  () => props.visible,
  (aberto) => {
    if (!aberto) return;
    inicio.value = 1;
    paraTodos.value = 1;
    itens.value = props.products.map((product) => {
      const encoded = encodeProductBarcode(product);
      return { product, encoded, copias: 1, codigo: encoded ? `${encoded.type}: ${encoded.text}` : "" };
    });
  },
  { immediate: true },
);

function aplicarParaTodos() {
  for (const item of itens.value) item.copias = Number(paraTodos.value) || 0;
}

const totalDeEtiquetas = computed(() => itens.value.reduce((soma, item) => soma + (Number(item.copias) || 0), 0));
// Giro e posição inicial são de um papel só: o giro é do rolo (a folha A4 sai
// sempre em pé) e a posição inicial é da folha já usada.
const opcoes = computed(() => {
  const folha = modelo.value.tipo === "folha";
  return { ...config.value, inicio: folha ? inicio.value : 1, rotacao: folha ? 0 : Number(config.value.rotacao) || 0 };
});

// O aviso aparece aqui, antes de imprimir — e não no caixa, quando o leitor
// não lê o código que saiu cortado ou fino demais.
function avisoDoCodigo(item) {
  if (!item.encoded) return "";
  const largura = larguraDoCodigo(modelo.value, opcoes.value, dadosDaEtiqueta(item.product));
  const m = moduloDoCodigo(item.encoded, largura, pontoDaImpressora(modelo.value, config.value.dpi));
  if (!m.cabe) return "Código não cabe nesta medida: sai reduzido e o leitor pode não ler. Use etiqueta mais larga ou um código mais curto.";
  if (m.pontos < 2) return "Barras de 1 ponto nesta medida: leitor comum pode não ler. Prefira etiqueta mais larga.";
  return "";
}

// A prévia segue as mesmas regras da impressão: o que se vê é o que sai. No
// rolo mostra a fileira inteira (as 2 ou 3 colunas, já giradas); na folha,
// só uma etiqueta, porque a página A4 não cabe no diálogo.
const previa = computed(() => {
  const primeiro = itens.value[0]?.product;
  if (!primeiro) return "";
  const dados = dadosDaEtiqueta(primeiro);
  const m = modelo.value;
  if (m.tipo === "termica") {
    const fileira = Array.from({ length: m.colunas }, () => dados);
    return documentoDeEtiquetas(fileira, m, { ...opcoes.value, previa: true, contorno: true, ajusteX: 0, ajusteY: 0 });
  }
  const umaEtiqueta = { ...m, pagina: m.etiqueta, colunas: 1, linhas: 1, margem: null, gap: null };
  return documentoDeEtiquetas([dados], umaEtiqueta, { ...opcoes.value, previa: true, contorno: true, ajusteX: 0, ajusteY: 0, rotacao: 0 });
});
// O papel que o driver precisa ter. Se for outro, o navegador encolhe ou
// amplia a página para caber — e girar não conserta isso.
const papel = computed(() => {
  const { w, h } = papelGirado(modelo.value, opcoes.value.rotacao);
  return { w: +w.toFixed(1), h: +h.toFixed(1) };
});
// 1 mm ≈ 3,78 px na tela; folga para a margem da página.
const alturaDaPrevia = computed(() => {
  const m = modelo.value;
  const altura = m.tipo === "termica" ? papelGirado(m, opcoes.value.rotacao).h : m.etiqueta.h;
  return Math.min(420, Math.round(altura * 3.78) + 24);
});

function gerar() {
  const lista = distribuirEtiquetas(itens.value, { inicio: opcoes.value.inicio });
  if (!imprimirEtiquetas(lista, modelo.value, opcoes.value)) {
    toast.add({ severity: "warn", summary: "Permita pop-ups", detail: "Libere pop-ups deste site para abrir as etiquetas.", life: 5000 });
    return;
  }
  emit("update:visible", false);
}
</script>

<style scoped>
.plabels { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.15fr); gap: 1.5rem; }
@media (max-width: 760px) { .plabels { grid-template-columns: 1fr; } }
.plabels__col { display: flex; flex-direction: column; gap: 0.6rem; min-width: 0; }
.plabels__titulo { margin: 0; font-size: 0.9rem; font-weight: 700; }
.plabels__titulo-linha { display: flex; align-items: center; justify-content: space-between; gap: 0.5rem; flex-wrap: wrap; margin-top: 0.4rem; }
.plabels__todos { display: flex; align-items: center; gap: 0.4rem; font-size: 0.8rem; }
.plabels__previa { width: 100%; border: 1px solid var(--surface-border, #e2e8f0); border-radius: 8px; background: #f1f5f9; }
.plabels__papel { display: flex; gap: 0.4rem; margin: 0; font-size: 0.78rem; color: var(--text-color-secondary, #64748b); }
.plabels__papel .pi { margin-top: 0.15rem; }
.plabels__lista { display: flex; flex-direction: column; gap: 0.4rem; max-height: 300px; overflow-y: auto; }
.plabels__item { display: flex; align-items: center; justify-content: space-between; gap: 0.75rem; padding: 0.45rem 0.6rem; border: 1px solid var(--surface-border, #e2e8f0); border-radius: 8px; }
.plabels__item-info { display: flex; flex-direction: column; min-width: 0; }
.plabels__item-info strong { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.plabels__item-info small { font-family: ui-monospace, monospace; color: var(--text-color-secondary, #64748b); font-size: 0.72rem; }
.plabels__aviso { color: #b45309 !important; font-family: inherit !important; }
.plabels__total { margin-right: auto; font-size: 0.85rem; color: var(--text-color-secondary, #64748b); }
</style>
