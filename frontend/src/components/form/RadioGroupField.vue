<template>
  <!-- Rádio, e não dropdown, quando são poucas opções e a diferença entre elas
       precisa ser lida: cada uma traz a própria explicação embaixo. -->
  <div :id="id" class="radio-group" role="radiogroup">
    <label
      v-for="option in options"
      :key="option.value"
      class="radio-group__option"
      :class="{ 'radio-group__option--checked': modelValue === option.value, 'radio-group__option--disabled': disabled }"
    >
      <input
        type="radio"
        :name="id"
        :value="option.value"
        :checked="modelValue === option.value"
        :disabled="disabled"
        @change="emit('update:modelValue', option.value)"
      />
      <span class="radio-group__text">
        <strong>{{ option.label }}</strong>
        <small v-if="option.hint">{{ option.hint }}</small>
      </span>
    </label>
  </div>
</template>

<script setup>
defineProps({
  id: { type: String, required: true },
  modelValue: { type: [String, Number, Boolean], default: null },
  options: { type: Array, required: true },
  disabled: { type: Boolean, default: false },
});
const emit = defineEmits(["update:modelValue"]);
</script>

<style scoped>
.radio-group {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}
.radio-group__option {
  display: flex;
  align-items: flex-start;
  gap: 0.6rem;
  padding: 0.6rem 0.75rem;
  border: 1px solid var(--surface-border, #e2e8f0);
  border-radius: 8px;
  cursor: pointer;
}
.radio-group__option--checked {
  border-color: var(--primary-color, #2563eb);
}
.radio-group__option--disabled {
  cursor: default;
  opacity: 0.75;
}
.radio-group__option input {
  margin-top: 0.2rem;
}
.radio-group__text {
  display: flex;
  flex-direction: column;
  gap: 0.15rem;
}
.radio-group__text small {
  color: var(--text-color-secondary, #64748b);
}
</style>
