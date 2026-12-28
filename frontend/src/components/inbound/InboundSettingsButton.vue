<template>
  <button class="rpro-btn rpro-btn--ghost" type="button" :disabled="!restaurantId" :title="restaurantId ? 'Ciência automática e avisos de prazo' : 'Escolha uma unidade para configurar'" @click="open">
    <i class="pi pi-cog" aria-hidden="true" /> Manifestação
  </button>
  <Dialog v-model:visible="visible" modal header="Manifestação das notas desta unidade" :style="{ width: 'min(520px, 94vw)' }">
    <form v-if="form" id="inbound-settings" class="inbound-settings" @submit.prevent="save">
      <label class="inbound-settings__check">
        <input v-model="form.auto_science" type="checkbox" />
        <span>Dar ciência automaticamente nas notas novas
          <small>Baixa o XML sozinho, mas obriga a loja a confirmar (ou recusar) cada nota depois.</small></span>
      </label>
      <label class="inbound-settings__check">
        <input v-model="form.mandatory_sector" type="checkbox" />
        <span>Somos distribuidor, atacadista ou posto de combustível
          <small>Mostra os prazos menores que a lei exige para bebidas, cigarros e combustíveis.</small></span>
      </label>
      <label>Avisar do fim da ciência com <input v-model.number="form.science_alert_days" type="number" min="1" max="9" required /> dias</label>
      <label>Avisar do fim da confirmação com <input v-model.number="form.conclusive_alert_days" type="number" min="1" max="60" required /> dias</label>
      <p>A confirmação da operação nunca é automática.</p>
    </form>
    <p v-if="error" class="inbound-settings__error" role="alert">{{ error }}</p>
    <template #footer>
      <button class="rpro-btn rpro-btn--ghost" type="button" @click="visible = false">Cancelar</button>
      <button class="rpro-btn rpro-btn--primary" type="submit" form="inbound-settings" :disabled="!form || saving">Salvar</button>
    </template>
  </Dialog>
</template>

<script setup>
import { ref } from "vue";
import Dialog from "primevue/dialog";

import { api } from "../../services/api";
import { normalizeApiError } from "../../utils/apiError";

const props = defineProps({ restaurantId: { type: String, default: "" } });
const visible = ref(false);
const saving = ref(false);
const form = ref(null);
const error = ref("");
const URL = "/inbound-nfe/settings/";
const opcoes = () => ({ params: { restaurant: props.restaurantId }, skipRestaurantScope: true });

async function open() {
  form.value = null;
  error.value = "";
  visible.value = true;
  try {
    form.value = (await api.get(URL, opcoes())).data;
  } catch (err) {
    error.value = normalizeApiError(err).message;
  }
}

async function save() {
  saving.value = true;
  error.value = "";
  try {
    await api.put(URL, form.value, opcoes());
    visible.value = false;
  } catch (err) {
    error.value = normalizeApiError(err).message;
  } finally {
    saving.value = false;
  }
}
</script>

<style scoped>
.inbound-settings { display: grid; gap: 14px; color: var(--text-body); }
.inbound-settings p { margin: 0; color: var(--text-muted); }
.inbound-settings__check { display: flex; gap: 10px; align-items: flex-start; }
.inbound-settings__check input { width: 18px; height: 18px; flex-shrink: 0; }
.inbound-settings small { display: block; color: var(--text-muted); }
.inbound-settings input[type="number"] { width: 64px; height: 34px; padding: 0 8px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--surface-card); color: var(--text-body); }
.inbound-settings__error { color: var(--danger-text); }
</style>
