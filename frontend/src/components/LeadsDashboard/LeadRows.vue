<!--
  A list of leads on the Leads dashboard, in the row shape
  tender_crm.api.lead_dashboard._row returns. Clicking a row opens the lead.

  `editable` adds an inline Next Follow-up date picker and emits `reschedule`;
  the page does the write. `total`, when larger than the rows shown, is stated
  rather than letting a 20-row list pass for the whole set.
-->
<template>
  <div v-if="!rows.length" class="ld__empty">{{ empty }}</div>
  <div v-else>
    <ul class="ld__rows">
      <li v-for="row in rows" :key="row.name" class="ld__row">
        <button
          type="button"
          class="ld__row-main"
          @click="router.push(row.route)"
        >
          <span class="ld__row-title">
            <IndicatorIcon :class="getLeadStatus(row.status)?.color" />
            <span class="truncate">{{ row.lead_name }}</span>
          </span>
          <span class="ld__row-sub truncate">{{ subtitle(row) }}</span>
          <span
            v-if="!compact && row.follow_up_note"
            class="ld__row-note truncate"
          >
            {{ row.follow_up_note }}
          </span>
        </button>
        <span class="ld__row-meta">
          <span class="ld__muted">{{ __('Last contact') }}</span>
          <span>{{ day(row.last_contacted) }}</span>
        </span>
        <label v-if="editable" class="ld__row-meta">
          <span class="ld__muted">{{ __('Follow-up') }}</span>
          <input
            type="date"
            class="ld__date"
            :value="row.follow_up || ''"
            :aria-label="__('Next follow-up for {0}', [row.lead_name])"
            @change="emit('reschedule', row, $event.target.value)"
          />
        </label>
      </li>
    </ul>
    <div v-if="total && total > rows.length" class="ld__empty">
      {{ __('Showing {0} of {1}', [rows.length, total]) }}
    </div>
  </div>
</template>

<script setup>
import { useRouter } from 'vue-router'
import IndicatorIcon from '@/components/Icons/IndicatorIcon.vue'
import { usersStore } from '@/stores/users'
import { statusesStore } from '@/stores/statuses'
import { formatDate } from '@/utils'

defineProps({
  rows: { type: Array, required: true },
  total: { type: Number, default: null },
  empty: { type: String, default: '' },
  editable: Boolean,
  compact: Boolean,
})
const emit = defineEmits(['reschedule'])

const router = useRouter()
const { getUser } = usersStore()
const { getLeadStatus } = statusesStore()

function day(date) {
  return date ? formatDate(date, 'D MMM YYYY') : __('Never')
}

function subtitle(row) {
  return [
    row.organization,
    row.lead_owner && getUser(row.lead_owner).full_name,
    row.status,
  ]
    .filter(Boolean)
    .join(' · ')
}
</script>

<style scoped>
.ld__rows {
  list-style: none;
  margin: 0;
  padding: 0;
}
.ld__row {
  display: flex;
  align-items: center;
  gap: var(--tsi-space-3);
  padding: var(--tsi-space-2) var(--tsi-space-3);
  border-bottom: 1px solid var(--tsi-color-divider);
}
.ld__row:last-child {
  border-bottom: none;
}
.ld__row-main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 2px;
  background: none;
  border: none;
  padding: 0;
  text-align: left;
  cursor: pointer;
  color: inherit;
}
.ld__row-main:hover .ld__row-title {
  color: var(--tsi-color-accent-700);
}
.ld__row-title {
  display: flex;
  align-items: center;
  gap: var(--tsi-space-1);
  max-width: 100%;
  font-size: 13px;
  font-weight: 600;
}
.ld__row-sub,
.ld__row-note {
  max-width: 100%;
  font-size: 12px;
  color: var(--tsi-color-neutral-600);
}
.ld__row-note {
  font-style: italic;
}
.ld__row-meta {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 2px;
  font-size: 12px;
  white-space: nowrap;
}
.ld__muted {
  font-size: 11px;
  color: var(--tsi-color-neutral-500);
}
.ld__date {
  font-size: 12px;
  padding: 2px var(--tsi-space-1);
  border: 1px solid var(--tsi-color-divider);
  border-radius: var(--tsi-radius-md);
  background: var(--tsi-color-neutral-100);
  color: var(--tsi-color-text);
  height: 26px;
}
.ld__empty {
  padding: var(--tsi-space-2) var(--tsi-space-3);
  font-size: 12px;
  color: var(--tsi-color-neutral-600);
}
</style>
