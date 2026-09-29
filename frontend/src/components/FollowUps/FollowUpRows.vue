<!--
  A list of tracked leads and clients on the Follow-ups dashboard, in the row
  shape tender_crm.api.follow_up_dashboard._row returns. Clicking a row opens
  the lead or client.

  Every row carries an inline Next Follow-up date picker (emits `reschedule`).
  With `canReassign` it also carries a follow-up owner picker (emits
  `reassign`): its blank choice means "the record's own owner", which is what
  an empty tsi_follow_up_owner means on the server. The page does the writes.
-->
<template>
  <div v-if="!rows.length" class="fu__empty">{{ empty }}</div>
  <div v-else>
    <ul class="fu__rows">
      <li
        v-for="row in rows"
        :key="`${row.doctype}:${row.name}`"
        class="fu__row"
        :class="{ 'fu__row--escalated': row.escalated }"
      >
        <button
          type="button"
          class="fu__row-main"
          @click="router.push(row.route)"
        >
          <span class="fu__row-title">
            <span class="fu__type" :class="`fu__type--${row.type}`">
              {{ row.type === 'lead' ? __('Lead') : __('Client') }}
            </span>
            <span class="truncate">{{ row.title }}</span>
            <span v-if="row.days_overdue" class="fu__overdue">
              {{ __('{0}d overdue', [row.days_overdue]) }}
            </span>
          </span>
          <span class="fu__row-sub truncate">
            {{ [row.subtitle, row.status].filter(Boolean).join(' · ') }}
          </span>
          <span v-if="row.note" class="fu__row-note truncate">{{
            row.note
          }}</span>
        </button>

        <span class="fu__meta">
          <span class="fu__muted">{{ __('Last contact') }}</span>
          <span>{{ day(row.last_contacted) }}</span>
        </span>

        <label v-if="canReassign" class="fu__meta">
          <span class="fu__muted">{{ __('Follow-up owner') }}</span>
          <select
            class="fu__input"
            :value="row.delegated ? row.owner : ''"
            :aria-label="__('Follow-up owner for {0}', [row.title])"
            @change="emit('reassign', row, $event.target.value || null)"
          >
            <option value="">
              {{ row.record_owner ? name(row.record_owner) : __('No owner') }}
              {{ __('(owner)') }}
            </option>
            <option v-for="u in users" :key="u.name" :value="u.name">
              {{ u.full_name || u.name }}
            </option>
          </select>
        </label>
        <span v-else-if="row.delegated" class="fu__meta">
          <span class="fu__muted">{{ __('Account owner') }}</span>
          <span>{{
            row.record_owner ? name(row.record_owner) : __('None')
          }}</span>
        </span>

        <label class="fu__meta">
          <span class="fu__muted">{{ __('Next follow-up') }}</span>
          <input
            type="date"
            class="fu__input"
            :value="row.follow_up || ''"
            :aria-label="__('Next follow-up for {0}', [row.title])"
            @change="emit('reschedule', row, $event.target.value || null)"
          />
        </label>
      </li>
    </ul>
    <div v-if="total && total > rows.length" class="fu__empty">
      {{ __('Showing {0} of {1}', [rows.length, total]) }}
    </div>
  </div>
</template>

<script setup>
import { useRouter } from 'vue-router'
import { usersStore } from '@/stores/users'
import { formatDate } from '@/utils'

defineProps({
  rows: { type: Array, required: true },
  total: { type: Number, default: null },
  empty: { type: String, default: '' },
  canReassign: Boolean,
  // CRM users offered in the owner picker.
  users: { type: Array, default: () => [] },
})
const emit = defineEmits(['reschedule', 'reassign'])

const router = useRouter()
const { getUser } = usersStore()

function day(date) {
  return date ? formatDate(date, 'D MMM YYYY') : __('Never')
}

function name(email) {
  return getUser(email).full_name
}
</script>

<style scoped>
.fu__rows {
  list-style: none;
  margin: 0;
  padding: 0;
}
.fu__row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--tsi-space-2) var(--tsi-space-3);
  padding: var(--tsi-space-2) var(--tsi-space-3);
  border-bottom: 1px solid var(--tsi-color-divider);
}
.fu__row:last-child {
  border-bottom: none;
}
.fu__row--escalated {
  box-shadow: inset 3px 0 0 var(--tsi-color-accent-2-600);
}
.fu__row-main {
  flex: 1 1 240px;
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
.fu__row-main:hover .fu__row-title {
  color: var(--tsi-color-accent-700);
}
.fu__row-title {
  display: flex;
  align-items: center;
  gap: var(--tsi-space-1);
  max-width: 100%;
  font-size: 13px;
  font-weight: 600;
}
.fu__type {
  flex: none;
  font-size: 10px;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  padding: 1px 5px;
  border-radius: var(--tsi-radius-md);
}
.fu__type--lead {
  background: var(--tsi-color-accent-100);
  color: var(--tsi-color-accent-800);
}
.fu__type--client {
  background: var(--tsi-color-neutral-200);
  color: var(--tsi-color-neutral-800);
}
.fu__overdue {
  flex: none;
  font-size: 11px;
  font-weight: 600;
  color: var(--tsi-color-accent-2-700);
}
.fu__row-sub,
.fu__row-note {
  max-width: 100%;
  font-size: 12px;
  color: var(--tsi-color-neutral-600);
}
.fu__row-note {
  font-style: italic;
}
.fu__meta {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 2px;
  font-size: 12px;
  white-space: nowrap;
}
.fu__muted {
  font-size: 11px;
  color: var(--tsi-color-neutral-500);
}
.fu__input {
  font-size: 12px;
  padding: 2px var(--tsi-space-1);
  border: 1px solid var(--tsi-color-divider);
  border-radius: var(--tsi-radius-md);
  background: var(--tsi-color-neutral-100);
  color: var(--tsi-color-text);
  height: 26px;
  max-width: 180px;
}
.fu__empty {
  padding: var(--tsi-space-2) var(--tsi-space-3);
  font-size: 12px;
  color: var(--tsi-color-neutral-600);
}
</style>
