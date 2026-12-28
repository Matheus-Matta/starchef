<template>
  <button class="ajuda-cadastro" v-bind="$attrs" type="button" @click="visible = true">
    <i class="pi pi-question-circle" aria-hidden="true" /> {{ ajuda.botao || "Ajuda" }}
  </button>
  <Dialog v-model:visible="visible" modal :header="ajuda.titulo" :style="{ width: 'min(680px, 94vw)' }">
    <div class="ajuda-cadastro__conteudo">
      <p v-if="ajuda.resumo" class="ajuda-cadastro__resumo">{{ ajuda.resumo }}</p>
      <section v-for="secao in ajuda.secoes" :key="secao.titulo" class="ajuda-cadastro__secao">
        <h3>{{ secao.titulo }}</h3>
        <p v-if="secao.texto">{{ secao.texto }}</p>
        <ol v-if="secao.passos?.length">
          <li v-for="passo in secao.passos" :key="passo">{{ passo }}</li>
        </ol>
        <ul v-if="secao.itens?.length">
          <li v-for="item in secao.itens" :key="item">{{ item }}</li>
        </ul>
        <pre v-if="secao.exemplo" class="ajuda-cadastro__exemplo">{{ secao.exemplo }}</pre>
      </section>
    </div>
  </Dialog>
</template>

<script setup>
/**
 * O "como configurar" de um cadastro, declarado no próprio recurso
 * (`pro.ajuda`): título, resumo e seções com texto, passos numerados, itens e
 * um exemplo. Aparece na lista e no formulário — é no formulário que a dúvida
 * nasce, e é na lista que ficam os botões de ação que o passo a passo cita.
 */
import { ref } from "vue";
import Dialog from "primevue/dialog";

defineOptions({ inheritAttrs: false });
defineProps({ ajuda: { type: Object, required: true } });
const visible = ref(false);
</script>

<style scoped>
.ajuda-cadastro { display: inline-flex; align-items: center; justify-content: center; gap: 7px; height: 38px; padding: 0 14px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--surface-card); color: var(--text-body); font: var(--weight-semibold) 13px/1 var(--font-sans); cursor: pointer; transition: background var(--dur-fast) var(--ease-out), border-color var(--dur-fast) var(--ease-out); }
.ajuda-cadastro:hover { background: var(--surface-hover); border-color: var(--border-strong); }
.ajuda-cadastro:active { transform: scale(.98); }
.ajuda-cadastro:focus-visible { outline: 2px solid var(--brand); outline-offset: 2px; }
.ajuda-cadastro__conteudo { display: grid; gap: 18px; color: var(--text-body); line-height: 1.6; }
.ajuda-cadastro__resumo { margin: 0; }
.ajuda-cadastro__secao h3 { margin: 0 0 6px; font: var(--weight-semibold) 14px/1.3 var(--font-sans); color: var(--text-strong, var(--text-body)); }
.ajuda-cadastro__secao p { margin: 0 0 6px; }
.ajuda-cadastro__secao ol, .ajuda-cadastro__secao ul { margin: 0; padding-left: 20px; display: grid; gap: 6px; }
.ajuda-cadastro__exemplo { margin: 8px 0 0; padding: 10px 12px; border-radius: var(--radius-md); background: var(--surface-hover); font: 12px/1.5 var(--font-mono, monospace); white-space: pre-wrap; word-break: break-word; }
</style>
