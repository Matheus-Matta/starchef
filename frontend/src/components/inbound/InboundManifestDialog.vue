<template>
  <Dialog
    :visible="visible"
    modal
    :header="texto.titulo"
    :style="{ width: '560px', maxWidth: '95vw' }"
    :closable="!sending"
    @update:visible="$emit('update:visible', $event)"
  >
    <div v-if="invoice" class="rpro__science-modal">
      <div class="rpro__science-info-card">
        <div class="rpro__science-row">
          <span class="text-muted">Fornecedor:</span>
          <strong>{{ invoice.supplier_name || invoice.supplier_cnpj || "—" }}</strong>
        </div>
        <div class="rpro__science-grid">
          <div><span class="text-muted">Nota fiscal:</span> <strong>{{ invoice.number || "—" }}</strong></div>
          <div><span class="text-muted">Emissão:</span> <strong>{{ formatDateTime(invoice.issue_date) }}</strong></div>
          <div><span class="text-muted">Valor:</span> <strong>{{ formatMoney(invoice.total_invoice) }}</strong></div>
        </div>
        <code class="font-mono text-xs">{{ invoice.access_key }}</code>
      </div>

      <p v-if="scienceExpired" class="inbound-manifest__expired">
        <i class="pi pi-clock" aria-hidden="true" /> O prazo de 10 dias para registrar a ciência desta nota terminou.
      </p>
      <div class="rpro__science-alert">
        <div class="rpro__science-alert-text">
          <p>{{ texto.explicacao }}</p>
          <p class="mt-2"><strong>Atenção:</strong> {{ texto.efeito }}</p>
        </div>
      </div>

      <label v-if="event === 'confirm'" class="inbound-manifest__check">
        <input v-model="received" type="checkbox" />
        <span>Recebi as mercadorias desta nota e quero confirmar a operação na SEFAZ.</span>
      </label>
      <label v-if="event === 'not_performed'" class="inbound-manifest__reason">
        <span>O que aconteceu? (15 a 255 letras)</span>
        <Textarea v-model="reason" rows="3" maxlength="255" placeholder="Ex.: mercadoria recusada na entrega por estar vencida" />
      </label>
      <p v-if="error" class="inbound-manifest__error" role="alert">{{ error }}</p>
    </div>

    <template #footer>
      <button class="rpro-btn rpro-btn--ghost" type="button" :disabled="sending" @click="$emit('update:visible', false)">
        Voltar
      </button>
      <button v-if="offersImport" class="rpro-btn rpro-btn--ghost" type="button" :disabled="sending" @click="$emit('import-xml')">
        <i class="pi pi-upload" /> Importar XML
      </button>
      <button class="rpro-btn rpro-btn--primary" type="button" data-test="send" :disabled="sending || !ready" @click="send">
        <i :class="sending ? 'pi pi-spin pi-spinner' : 'pi pi-send'" /> {{ sending ? "Enviando à SEFAZ..." : texto.botao }}
      </button>
    </template>
  </Dialog>
</template>

<script setup>
import { computed, ref, watch } from "vue";
import Dialog from "primevue/dialog";
import Textarea from "primevue/textarea";
import { useToast } from "primevue/usetoast";

import { api } from "../../services/api";
import { normalizeApiError } from "../../utils/apiError";
import { formatDateTime, formatMoney } from "../../utils/format";
import { hasFullXml } from "../../utils/inboundSituation";

const props = defineProps({
  visible: { type: Boolean, default: false },
  invoice: { type: Object, default: null },
  /** science | confirm | unknown | not_performed */
  mode: { type: String, default: "science" },
});
const emit = defineEmits(["update:visible", "done", "import-xml"]);
const toast = useToast();

const event = ref(props.mode);
const received = ref(false);
const reason = ref("");
const error = ref("");
const sending = ref(false);

const semXml = computed(() => !hasFullXml(props.invoice));
const scienceExpired = computed(() => event.value === "confirm" && semXml.value
  && (props.invoice?.science_status === "deadline_expired" || props.mode === "science"));
const offersImport = computed(() => event.value === "confirm" && semXml.value);
const ready = computed(() => {
  if (event.value === "confirm") return received.value;
  if (event.value === "not_performed") return reason.value.trim().length >= 15;
  return true;
});

const texto = computed(() => ({
  science: {
    titulo: "Dar ciência desta NF-e?",
    explicacao: "A ciência (210210) informa à SEFAZ que a loja soube desta nota e libera o XML com os produtos. Não diz que a mercadoria chegou nem mexe no estoque.",
    efeito: "depois da ciência, a loja precisa confirmar, desconhecer ou dizer que a operação não se realizou.",
    botao: "Dar ciência e obter XML",
  },
  confirm: {
    titulo: "Confirmar a operação?",
    explicacao: "A confirmação (210200) declara à SEFAZ que a compra é da loja e que as mercadorias foram recebidas.",
    efeito: "tem efeito fiscal e impede o fornecedor de cancelar a nota enquanto valer. Não confirme só para baixar o XML.",
    botao: semXml.value ? "Confirmar operação e baixar XML" : "Confirmar operação",
  },
  unknown: {
    titulo: "Desconhecer a operação?",
    explicacao: "O desconhecimento (210220) declara à SEFAZ que a loja não fez esta compra.",
    efeito: "use só quando a nota foi emitida sem a loja ter comprado. Estoque já lançado não é estornado sozinho.",
    botao: "Declarar que não reconheço",
  },
  not_performed: {
    titulo: "Operação não realizada?",
    explicacao: "O evento 210240 declara que a compra foi combinada, mas não se concluiu (recusa, extravio, devolução na entrega).",
    efeito: "estoque já lançado não é estornado sozinho: revise a entrada depois.",
    botao: "Declarar não realizada",
  },
}[event.value]));

watch(() => props.visible, (aberto) => {
  if (!aberto) return;
  event.value = props.mode;
  received.value = false;
  reason.value = "";
  error.value = "";
}, { immediate: true });

async function send() {
  sending.value = true;
  error.value = "";
  const base = `/inbound-nfe/${props.invoice.id}`;
  try {
    const { data } = event.value === "science"
      ? await api.post(`${base}/register-science/`)
      : await api.post(`${base}/manifest/`, { event: event.value, reason: reason.value.trim(), goods_received: received.value });
    toast.add({ severity: "success", summary: "Manifestação na SEFAZ", detail: data.message, life: 8000 });
    emit("update:visible", false);
    emit("done", data.invoice);
  } catch (err) {
    const falha = normalizeApiError(err);
    // A SEFAZ disse que a ciência venceu: em vez de um erro, a saída.
    if (falha.code === "science_deadline_expired") event.value = "confirm";
    else error.value = falha.message;
  } finally {
    sending.value = false;
  }
}
</script>

<style scoped>
.inbound-manifest__expired { margin: 0; color: var(--warning-text); font-weight: 600; }
.inbound-manifest__check { display: flex; gap: 10px; align-items: flex-start; cursor: pointer; color: var(--text-body); }
.inbound-manifest__check input { width: 18px; height: 18px; flex-shrink: 0; }
.inbound-manifest__reason { display: grid; gap: 6px; color: var(--text-body); }
.inbound-manifest__error { margin: 0; color: var(--danger-text); }
</style>
