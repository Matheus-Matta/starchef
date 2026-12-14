import { watch } from "vue";

/**
 * Campo cujo valor OUTRO campo decide: `travadoPor: { campo, valores, valor }`.
 *
 * Exemplo: "Emitir ao confirmar a impressão" liga "Perguntar antes de imprimir
 * a NFC-e" — é a pergunta que emite. Com o rádio nessa opção a chave fica
 * ligada e bloqueada; o backend garante o mesmo, isto só evita mostrar ao
 * usuário um valor que o servidor vai trocar ao salvar.
 *
 * Devolve `undefined` quando o campo está livre.
 */
export function valorTravado(field, formData) {
  const trava = field?.travadoPor;
  if (!trava || !trava.valores.includes(formData[trava.campo])) return undefined;
  return trava.valor;
}

/** Mantém no `formData` o valor de cada campo travado enquanto a trava vale. */
export function useCamposTravados(fields, formData) {
  watch(
    () => fields.value.map((field) => valorTravado(field, formData)),
    (valores) => {
      valores.forEach((valor, i) => {
        if (valor !== undefined) formData[fields.value[i].name] = valor;
      });
    },
    { immediate: true },
  );
}
