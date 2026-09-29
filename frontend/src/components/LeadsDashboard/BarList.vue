<!--
  Horizontal bars for the Leads dashboard's breakdowns (status, source,
  territory). One hue on purpose: the bar length carries the value, so a colour
  per bar would add a legend's worth of reading for no information. Where an
  item has a status colour it is shown as a small dot beside the label instead.
-->
<template>
  <div v-if="!items.length" class="ld__empty">{{ __('No leads.') }}</div>
  <ul v-else class="ld__bars">
    <li v-for="item in items" :key="item.label" class="ld__bar-row">
      <span class="ld__bar-label">
        <IndicatorIcon v-if="item.indicator" :class="item.indicator" />
        <span class="truncate">{{ item.label }}</span>
      </span>
      <span class="ld__bar-track">
        <span
          class="ld__bar-fill"
          :style="{ width: `${(item.count / max) * 100}%` }"
        />
      </span>
      <span class="ld__bar-value">{{ item.count }}</span>
    </li>
  </ul>
</template>

<script setup>
import { computed } from 'vue'
import IndicatorIcon from '@/components/Icons/IndicatorIcon.vue'

const props = defineProps({
  // [{ label, count, indicator? }] — indicator is a status colour class.
  items: { type: Array, required: true },
})

const max = computed(() => Math.max(...props.items.map((i) => i.count), 1))
</script>

<style scoped>
.ld__bars {
  list-style: none;
  margin: 0;
  padding: var(--tsi-space-2) var(--tsi-space-3);
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.ld__bar-row {
  display: grid;
  grid-template-columns: minmax(90px, 35%) 1fr auto;
  align-items: center;
  gap: var(--tsi-space-2);
  font-size: 12px;
}
.ld__bar-label {
  display: flex;
  align-items: center;
  gap: var(--tsi-space-1);
  min-width: 0;
}
.ld__bar-track {
  height: 10px;
  background: var(--tsi-color-neutral-200);
  border-radius: var(--tsi-radius-md);
  overflow: hidden;
}
.ld__bar-fill {
  display: block;
  height: 100%;
  background: var(--tsi-color-accent-600);
}
.ld__bar-value {
  font-variant-numeric: tabular-nums;
  min-width: 3ch;
  text-align: right;
}
.ld__empty {
  padding: var(--tsi-space-2) var(--tsi-space-3);
  font-size: 12px;
  color: var(--tsi-color-neutral-600);
}
</style>
