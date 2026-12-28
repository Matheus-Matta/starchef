<template>
  <details class="ibsopt" data-test="ibscbs-opcoes">
    <summary>
      Regras e alíquotas
      <small>{{ mudou ? "Alteradas por esta loja" : "No padrão do sistema" }}</small>
    </summary>

    <table>
      <caption>Alíquotas por ano (%)</caption>
      <thead><tr><th>Ano</th><th v-for="t in TRIBUTOS" :key="t.key">{{ t.label }}</th></tr></thead>
      <tbody>
        <tr v-for="ano in anos" :key="ano">
          <th scope="row">{{ ano }}</th>
          <td v-for="t in TRIBUTOS" :key="t.key">
            <input
              type="text" inputmode="decimal" :aria-label="`${t.label} de ${ano}`" :data-test="`${t.key}-${ano}`"
              :value="String(value.aliquotas[ano][t.key]).replace('.', ',')"
              @change="setAliquota(ano, t.key, $event.target.value)"
            />
          </td>
        </tr>
      </tbody>
    </table>
    <button v-if="proximoAno <= 2033" class="ibsopt__link" type="button" data-test="novo-ano" @click="addAno">
      <i class="pi pi-plus" aria-hidden="true" /> Cadastrar {{ proximoAno }}
    </button>

    <label class="ibsopt__field">
      <span>Início da cobrança</span>
      <input type="date" :value="value.cobranca_desde" @change="$event.target.value && set('cobranca_desde', $event.target.value)" />
      <small>Antes desta data o imposto só aparece na nota. Mude se o governo adiar de novo.</small>
    </label>

    <label class="ibsopt__field">
      <span>Depois do início da cobrança</span>
      <select data-test="apos-cobranca" :value="value.apos_cobranca" @change="set('apos_cobranca', $event.target.value)">
        <option value="recusar">Segurar a nota até o sistema ser atualizado</option>
        <option value="sem_grupo">Emitir a nota sem IBS/CBS</option>
      </select>
      <small>O sistema ainda não monta a nota com o imposto cobrado por fora do preço.</small>
    </label>

    <label class="ibsopt__field">
      <span>Produto sem código no perfil fiscal</span>
      <select :value="value.codigo_padrao" @change="set('codigo_padrao', $event.target.value)">
        <option value="integral">Usar 000001 — alíquota cheia</option>
        <option value="restaurante">Usar 200047 — preparado na casa, redução de 40%</option>
        <option value="exigir">Não usar nenhum e mostrar como pendência</option>
      </select>
      <small>O código do perfil do produto sempre vale mais. Bebida alcoólica e revenda não têm a redução.</small>
    </label>

    <label v-for="opcao in SIM_OU_NAO" :key="opcao.key" class="ibsopt__check">
      <input type="checkbox" :data-test="opcao.key" :checked="value[opcao.key]" @change="set(opcao.key, $event.target.checked)" />
      <span>{{ opcao.label }}<small>{{ opcao.hint }}</small></span>
    </label>

    <button v-if="mudou" class="ibsopt__link" type="button" data-test="voltar-padrao" @click="emit('update', { ...clonar(value.padrao), padrao: value.padrao })">
      <i class="pi pi-undo" aria-hidden="true" /> Voltar tudo ao padrão
    </button>
  </details>
</template>

<script setup>
import { computed } from "vue";

// `value` vem pronto da API: o padrão com as mudanças da loja por cima, e o
// `padrao` puro ao lado. O servidor grava só a diferença.
const props = defineProps({ value: { type: Object, required: true } });
const emit = defineEmits(["update"]);

const TRIBUTOS = [
  { key: "cbs", label: "CBS" },
  { key: "ibs_uf", label: "IBS estadual" },
  { key: "ibs_mun", label: "IBS municipal" },
];
const SIM_OU_NAO = [
  { key: "base_sem_tributos", label: "Tirar ICMS, PIS e COFINS da base", hint: "É a regra da lei a partir de 2027." },
  { key: "taxa_servico_na_base", label: "Taxa de serviço entra na base", hint: "Desmarque se ela é repassada inteira aos funcionários. Só sai da base até 15% do consumo." },
  { key: "enviar_no_simples", label: "Enviar mesmo no Simples Nacional", hint: "Em 2027 o Simples usa outro formato de nota. Ligue só se o contador pedir." },
];

const clonar = (dado) => JSON.parse(JSON.stringify(dado));
const anos = computed(() => Object.keys(props.value.aliquotas).sort());
const proximoAno = computed(() => Number(anos.value.at(-1)) + 1);
const comparavel = (regras) => JSON.stringify([
  Object.keys(regras.aliquotas).sort().map((ano) => [ano, ...TRIBUTOS.map((t) => Number(regras.aliquotas[ano][t.key]))]),
  ...["cobranca_desde", "apos_cobranca", "codigo_padrao", ...SIM_OU_NAO.map((o) => o.key)].map((k) => regras[k]),
]);
const mudou = computed(() => comparavel(props.value) !== comparavel(props.value.padrao));

function set(campo, dado) {
  emit("update", { ...props.value, [campo]: dado });
}
function setAliquota(ano, tributo, texto) {
  const aliquotas = clonar(props.value.aliquotas);
  aliquotas[ano][tributo] = texto.trim().replace(",", ".");
  set("aliquotas", aliquotas);
}
function addAno() {
  // Parte do ano anterior: em 2028, por exemplo, o IBS é o mesmo de 2027.
  set("aliquotas", { ...props.value.aliquotas, [proximoAno.value]: { ...props.value.aliquotas[anos.value.at(-1)] } });
}
</script>

<style scoped>
.ibsopt summary { cursor: pointer; font-weight: 600; }
.ibsopt[open] summary { margin-bottom: 16px; }
.ibsopt small { display: block; color: var(--text-color-secondary, #6b7280); font-weight: 400; }
.ibsopt summary small { display: inline; margin-left: 8px; }
.ibsopt table { border-collapse: collapse; }
.ibsopt caption { text-align: left; font-weight: 600; padding-bottom: 6px; }
.ibsopt th, .ibsopt td { padding: 4px 12px 4px 0; text-align: left; }
.ibsopt td input { width: 88px; }
.ibsopt input:not([type="checkbox"]), .ibsopt select { min-height: 38px; padding: 0 10px; border: 1px solid var(--surface-border, #d1d5db); border-radius: 8px; background: var(--surface-card, #fff); color: inherit; }
.ibsopt__field { display: grid; gap: 4px; max-width: 460px; margin-top: 14px; }
.ibsopt__check { display: flex; gap: 10px; align-items: flex-start; margin-top: 14px; }
.ibsopt__link { margin-top: 12px; padding: 0; border: 0; background: none; color: var(--primary-color, #2563eb); cursor: pointer; }
</style>
