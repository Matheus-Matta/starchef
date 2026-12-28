<template>
  <section class="inbound-fiscal" aria-label="Situação fiscal da nota">
    <dl class="inbound-fiscal__grid">
      <div><dt>XML</dt><dd>{{ XML_LABELS[invoice.xml_status] || "—" }}<small v-if="origem">{{ origem }}</small></dd></div>
      <div><dt>Manifestação</dt><dd>{{ MANIFESTATION_LABELS[invoice.manifestation_situation] || "—" }}</dd></div>
      <div v-if="semXml && invoice.science_status !== 'registered'">
        <dt>Prazo da ciência</dt><dd>{{ prazo("science") }}</dd>
      </div>
      <div v-if="podeManifestar || invoice.manifestation_situation === 'confirmed_by_deadline'">
        <dt>Prazo para confirmar</dt><dd>{{ prazo("conclusive") }}</dd>
      </div>
      <div v-if="detalhes.operation"><dt>Natureza da operação</dt><dd>{{ detalhes.operation }}</dd></div>
    </dl>

    <ul v-if="avisos.length" class="inbound-fiscal__warnings">
      <li v-for="aviso in avisos" :key="aviso"><i class="pi pi-exclamation-triangle" aria-hidden="true" /> {{ aviso }}</li>
    </ul>

    <div v-if="podeManifestar" class="inbound-fiscal__actions">
      <button class="rpro-btn rpro-btn--ghost rpro-btn--sm" type="button" @click="$emit('manifest', 'confirm')">
        <i class="pi pi-verified" /> Confirmar operação
      </button>
      <button class="rpro-btn rpro-btn--ghost rpro-btn--sm" type="button" @click="$emit('manifest', 'not_performed')">Não realizada</button>
      <button class="rpro-btn rpro-btn--ghost rpro-btn--sm" type="button" @click="$emit('manifest', 'unknown')">Não reconheço</button>
    </div>

    <details v-if="parcelas.length">
      <summary>Cobrança informada na nota ({{ parcelas.length }} parcela{{ parcelas.length > 1 ? "s" : "" }})</summary>
      <table>
        <thead><tr><th>Parcela</th><th>Vencimento</th><th>Valor</th></tr></thead>
        <tbody>
          <tr v-for="p in parcelas" :key="p.number">
            <td>{{ p.number }}</td><td>{{ diaDaParcela(p.due_date) }}</td><td>{{ formatMoney(p.amount) }}</td>
          </tr>
        </tbody>
      </table>
    </details>

    <details v-if="tentativas.length">
      <summary>Histórico na SEFAZ ({{ tentativas.length }})</summary>
      <ul>
        <li v-for="t in tentativas" :key="t.id">
          <strong>{{ t.event_label }}</strong> — {{ formatDateTime(t.at) }} · {{ RESULTADO[t.status] || "Em envio" }}
          <span v-if="t.cstat">({{ t.cstat }}: {{ t.message }})</span>
          <span v-if="t.protocol">· Protocolo {{ t.protocol }}</span>
          <span v-if="t.previous_attempts">· {{ t.previous_attempts }} tentativa(s) antes</span>
        </li>
      </ul>
    </details>
  </section>
</template>

<script setup>
import { computed } from "vue";

import { formatDateTime, formatMoney } from "../../utils/format";
import { MANIFESTATION_LABELS, XML_LABELS, deadlineText, hasFullXml, isCancelled } from "../../utils/inboundSituation";

const props = defineProps({ invoice: { type: Object, required: true } });
defineEmits(["manifest"]);

const RESULTADO = { ACCEPTED: "Aceita", REJECTED: "Recusada", ERROR: "Falha de comunicação" };
const ORIGENS = { SEFAZ_DISTRIBUTION: "baixado da SEFAZ", MANUAL_UPLOAD: "arquivo importado" };

const detalhes = computed(() => props.invoice.fiscal_details || {});
const parcelas = computed(() => detalhes.value.installments || []);
const tentativas = computed(() => detalhes.value.attempts || []);
const origem = computed(() => ORIGENS[props.invoice.xml_source] || "");
const semXml = computed(() => !hasFullXml(props.invoice));
const podeManifestar = computed(() => !isCancelled(props.invoice)
  && Boolean(props.invoice.deadlines)
  && props.invoice.manifestation_situation !== "confirmed_by_deadline"
  && (props.invoice.deadlines.estimated || !props.invoice.deadlines.conclusive.expired));

const avisos = computed(() => {
  const lista = [...(props.invoice.xml_warnings || [])];
  const legal = detalhes.value.mandatory_deadline;
  if (legal && podeManifestar.value) {
    lista.push(`Manifestação obrigatória (${legal.reasons.join("; ")}): a confirmação ${deadlineText(legal.events.confirm, soData)}.`);
  }
  if (detalhes.value.fiscal_period_review) {
    lista.push("Nota com mais de 90 dias: confira com a contabilidade o período fiscal antes de dar entrada.");
  }
  return lista;
});

const soData = (valor) => new Date(valor).toLocaleDateString("pt-BR");
// Só o dia, sem fuso: `new Date("2027-01-15")` vira dia 14 no Brasil.
const diaDaParcela = (valor) => (valor ? valor.split("-").reverse().join("/") : "—");
const prazo = (qual) => deadlineText(props.invoice.deadlines?.[qual], soData, props.invoice.deadlines?.estimated);
</script>

<style scoped>
.inbound-fiscal { display: grid; gap: 12px; padding: 14px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--surface-card); color: var(--text-body); font-size: 13px; }
.inbound-fiscal__grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 12px; margin: 0; }
.inbound-fiscal dt { color: var(--text-muted); font-size: 12px; }
.inbound-fiscal dd { margin: 2px 0 0; font-weight: 600; }
.inbound-fiscal dd small { display: block; color: var(--text-muted); font-weight: 400; }
.inbound-fiscal__warnings { display: grid; gap: 6px; margin: 0; padding: 0; list-style: none; color: var(--warning-text); }
.inbound-fiscal__actions { display: flex; flex-wrap: wrap; gap: 8px; }
.inbound-fiscal summary { cursor: pointer; font-weight: 600; }
.inbound-fiscal table { margin-top: 8px; border-collapse: collapse; }
.inbound-fiscal th, .inbound-fiscal td { padding: 4px 16px 4px 0; text-align: left; }
.inbound-fiscal details ul { margin: 8px 0 0; padding-left: 18px; }
</style>
