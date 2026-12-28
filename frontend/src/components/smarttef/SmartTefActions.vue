<template>
  <span v-if="disponivel" class="smarttef-actions">
    <Button v-if="podeCobrar(order)" label="Cobrar na maquininha" severity="secondary" outlined icon="pi pi-credit-card" @click="abrir" />
    <Button label="Imprimir na maquininha" severity="secondary" outlined icon="pi pi-print" :loading="imprimindo" @click="imprimir" />
  </span>
  <Dialog v-model:visible="visivel" modal header="Cobrar na maquininha" :style="{ width: 'min(440px, 94vw)' }" :closable="!emAndamento(card)">
    <form v-if="!card" class="smarttef-form" @submit.prevent="cobrar">
      <label>Forma<Dropdown v-model="form.forma" :options="FORMAS" option-label="label" option-value="value" /></label>
      <label v-if="form.forma === 'CREDIT'">Parcelas<InputNumber v-model="form.parcelas" :min="1" :max="12" /></label>
      <label>Valor (em branco: o que falta pagar)<InputNumber v-model="form.valor" mode="currency" currency="BRL" locale="pt-BR" :min="1" /></label>
      <label>Maquininha (serial)<InputText v-model="form.serial_pos" placeholder="Em branco: qualquer uma da loja" /></label>
      <Button type="submit" label="Enviar para a maquininha" icon="pi pi-send" :loading="enviando" />
    </form>
    <div v-else class="smarttef-espera">
      <i :class="emAndamento(card) ? 'pi pi-spin pi-spinner' : 'pi pi-info-circle'" aria-hidden="true" />
      <p><strong>{{ card.status_label }}</strong> — R$ {{ card.valor }}</p>
      <p v-if="emAndamento(card)">Passe o cartão na maquininha. Esta tela atualiza sozinha.</p>
      <p v-if="card.motivo" class="smarttef-motivo">{{ card.motivo }}</p>
      <Button v-if="card.status === 'PDT'" label="Cancelar cobrança" severity="danger" outlined :loading="enviando" @click="cancelar" />
      <Button :label="emAndamento(card) ? 'Acompanhar depois' : 'Fechar'" :outlined="emAndamento(card)" @click="fechar" />
    </div>
  </Dialog>
</template>

<script setup>
/**
 * Cobrar e imprimir o pedido na maquininha pelo Smart TEF. Quem lança o
 * recebimento é o backend, quando a maquininha aprova (webhook ou consulta):
 * esta tela só manda o card e acompanha.
 */
import { onBeforeUnmount, onMounted, reactive, ref } from "vue";
import Button from "primevue/button";
import Dialog from "primevue/dialog";
import InputNumber from "primevue/inputnumber";
import InputText from "primevue/inputtext";
import Dropdown from "primevue/dropdown";
import { useToast } from "primevue/usetoast";

import { api } from "../../services/api";
import { normalizeApiError } from "../../utils/apiError";
import { FORMAS, corpoDaCobranca, desfecho, emAndamento, podeCobrar } from "./smarttefCobranca";

const BASE = "/integrations/poscontrole/smarttef/cards/";
const props = defineProps({ order: { type: Object, required: true } });
const emit = defineEmits(["changed"]);
const toast = useToast();
const disponivel = ref(false);
const visivel = ref(false);
const enviando = ref(false);
const imprimindo = ref(false);
const card = ref(null);
const form = reactive({ forma: "OTHERS", parcelas: 1, valor: null, serial_pos: "" });
let serialPadrao = "";
let relogio = null;

onMounted(async () => {
  try {
    const { data } = await api.get(`${BASE}disponivel/`, { params: { restaurant: props.order.restaurant } });
    disponivel.value = data.disponivel;
    serialPadrao = data.serial_pos || "";
  } catch {
    disponivel.value = false; // sem permissão (garçom) ou sem integração: sem botões
  }
});
onBeforeUnmount(parar);

// Uma consulta por vez: a próxima só é marcada quando a anterior responde. Com
// `setInterval`, o Smart TEF lento acumulava consultas e o aviso saía repetido.
function agendar() {
  clearTimeout(relogio);
  relogio = setTimeout(acompanhar, 4000);
}

// Sair da espera não cancela nada: o servidor continua consultando sozinho.
function parar() {
  clearTimeout(relogio);
  relogio = null;
}

function falhou(summary, error) {
  toast.add({ severity: "error", summary, detail: normalizeApiError(error).message, life: 7000 });
}

function abrir() {
  Object.assign(form, { forma: "OTHERS", parcelas: 1, valor: null, serial_pos: serialPadrao });
  card.value = null;
  visivel.value = true;
}

async function cobrar() {
  enviando.value = true;
  try {
    card.value = (await api.post(`${BASE}cobrar/`, corpoDaCobranca(props.order, form), { timeout: 30_000 })).data;
    agendar();
  } catch (error) {
    falhou("A cobrança não foi para a maquininha", error);
  } finally {
    enviando.value = false;
  }
}

async function acompanhar() {
  const esta = relogio;
  let novo;
  try {
    // `consultar` pergunta ao Smart TEF: funciona mesmo sem o webhook chegar.
    novo = (await api.post(`${BASE}${card.value.id}/consultar/`, {}, { timeout: 30_000 })).data;
  } catch {
    novo = null; // rede oscilou: tenta de novo no próximo tique
  }
  // Cancelada ou fechada enquanto a resposta vinha: ela é velha.
  if (relogio !== esta) return;
  if (novo) card.value = novo;
  if (emAndamento(card.value)) agendar();
  else {
    parar();
    toast.add({ ...desfecho(card.value), life: 7000 });
    emit("changed");
  }
}

async function cancelar() {
  enviando.value = true;
  try {
    card.value = (await api.post(`${BASE}${card.value.id}/cancelar/`, {})).data;
    parar();
  } catch (error) {
    falhou("Não foi possível cancelar a cobrança", error);
  } finally {
    enviando.value = false;
  }
}

function fechar() {
  parar();
  visivel.value = false;
}

async function imprimir() {
  imprimindo.value = true;
  try {
    const { data } = await api.post(`${BASE}imprimir/`, { pedido: props.order.id, serial_pos: serialPadrao }, { timeout: 30_000 });
    toast.add({ severity: "success", summary: "Cupom enviado para a maquininha", detail: `${data.length} parte(s).`, life: 4000 });
  } catch (error) {
    falhou("Não foi possível imprimir na maquininha", error);
  } finally {
    imprimindo.value = false;
  }
}
</script>

<style scoped>
.smarttef-actions { display: contents; }
.smarttef-form { display: grid; gap: 12px; }
.smarttef-form label { display: grid; gap: 4px; font-size: 13px; }
.smarttef-espera { display: grid; gap: 10px; justify-items: start; }
.smarttef-motivo { color: var(--text-danger, #b42318); }
</style>
