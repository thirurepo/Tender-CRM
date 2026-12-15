<!--
  The main dashboard: how many clients and leads are active, how many hours were
  billed, and which clients those hours went to — for a calendar period
  (this/last week, this/last month), optionally narrowed to one territory and
  one owner.

  The Active clients and Active leads tiles are links: they open the Clients /
  Leads list pre-filtered with exactly the filters the server counted with
  (`client_filters` / `lead_filters`), passed as `?filters=<json>` — see
  ViewControls.getUrlFilters. The counts and the lists therefore cannot drift.

  Backed by tender_crm.api.dashboard (get_dashboard_summary / get_filter_options)
  rather than crm.api.dashboard.get_dashboard: the vendor endpoint serves a
  stored widget layout of deal metrics and has no territory filter or Flexi
  hours. The drag-to-arrange editor went with it, since there is no longer a
  stored layout to edit.

  Every filter change refetches; the numbers are never filtered in the browser.
-->
<template>
  <div class="flex flex-col h-full overflow-hidden">
    <LayoutHeader>
      <template #left-header>
        <ViewBreadcrumbs routeName="Dashboard" />
      </template>
      <template #right-header>
        <Button
          :label="__('Refresh')"
          :iconLeft="LucideRefreshCcw"
          :loading="summary.loading"
          @click="summary.reload()"
        />
      </template>
    </LayoutHeader>

    <div class="dash__filters">
      <label class="dash__control">
        <span>{{ __('Period') }}</span>
        <select v-model="period" class="dash__select">
          <option v-for="p in PERIODS" :key="p.value" :value="p.value">
            {{ __(p.label) }}
          </option>
        </select>
      </label>
      <label class="dash__control">
        <span>{{ __('Territory') }}</span>
        <select v-model="territory" class="dash__select">
          <option value="">{{ __('All territories') }}</option>
          <option v-for="t in territories" :key="t" :value="t">{{ t }}</option>
        </select>
      </label>
      <label class="dash__control">
        <span>{{ __('User') }}</span>
        <select v-model="user" class="dash__select">
          <option value="">{{ __('Everyone') }}</option>
          <option v-for="u in userOptions" :key="u.name" :value="u.name">
            {{ u.full_name || u.name }}
          </option>
        </select>
      </label>
      <button v-if="hasFilters" type="button" class="dash__clear" @click="clearFilters">
        {{ __('Clear') }}
      </button>
    </div>

    <div class="w-full overflow-y-auto dash__body">
      <div v-if="summary.error" class="dash__status">
        {{ __('Could not load the dashboard.') }}
        <button type="button" class="dash__clear" @click="summary.reload()">{{ __('Retry') }}</button>
      </div>

      <template v-else>
        <div class="dash__tiles">
          <router-link v-if="clientsLink" :to="clientsLink" class="dash__tile dash__tile--link">
            <div class="dash__tile-label">{{ __('Active clients') }}</div>
            <div class="dash__tile-value">{{ tile(data?.active_clients) }}</div>
          </router-link>
          <div v-else class="dash__tile">
            <div class="dash__tile-label">{{ __('Active clients') }}</div>
            <div class="dash__tile-value">–</div>
          </div>
          <router-link v-if="leadsLink" :to="leadsLink" class="dash__tile dash__tile--link">
            <div class="dash__tile-label">{{ __('Active leads') }}</div>
            <div class="dash__tile-value">{{ tile(data?.active_leads) }}</div>
          </router-link>
          <div v-else class="dash__tile">
            <div class="dash__tile-label">{{ __('Active leads') }}</div>
            <div class="dash__tile-value">–</div>
          </div>
          <div class="dash__tile">
            <div class="dash__tile-label">
              {{ __('Hours billed') }}
              <span class="dash__tile-note">{{ periodRange }}</span>
            </div>
            <div class="dash__tile-value">{{ tile(data?.total_hours) }}</div>
          </div>
        </div>

        <section class="dash__chart">
          <h3 class="dash__chart-title">{{ __('Client billing hours') }}</h3>
          <AxisChart v-if="chartConfig" :config="chartConfig" />
          <div v-else-if="!summary.loading" class="dash__status">
            {{ __('No hours billed in this period.') }}
          </div>
          <p v-if="data?.other_clients" class="dash__chart-note">
            {{ __('Plus {0} more clients with {1} hours.', [data.other_clients, data.other_hours]) }}
          </p>
        </section>
      </template>
    </div>
  </div>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { AxisChart, Button, createResource, usePageMeta } from 'frappe-ui'
import LayoutHeader from '@/components/LayoutHeader.vue'
import ViewBreadcrumbs from '@/components/ViewBreadcrumbs.vue'
import { formatDate } from '@/utils'
import LucideRefreshCcw from '~icons/lucide/refresh-ccw'

// `value` is what tender_crm.api.dashboard.PERIODS understands.
const PERIODS = [
  { value: 'this_week', label: 'This week' },
  { value: 'last_week', label: 'Last week' },
  { value: 'current_month', label: 'Current month' },
  { value: 'last_month', label: 'Last month' },
]
const DEFAULT_PERIOD = 'current_month'

const period = ref(DEFAULT_PERIOD)
const territory = ref('')
const user = ref('')

const hasFilters = computed(
  () => period.value !== DEFAULT_PERIOD || Boolean(territory.value || user.value),
)

// Territories and users come from the server so the dropdowns only offer values
// the viewer can read and that actually own something.
const options = createResource({
  url: 'tender_crm.api.dashboard.get_filter_options',
  auto: true,
})
const territories = computed(() => options.data?.territories || [])
const userOptions = computed(() => options.data?.users || [])

const summary = createResource({
  url: 'tender_crm.api.dashboard.get_dashboard_summary',
  makeParams: () => ({
    period: period.value,
    territory: territory.value || null,
    user: user.value || null,
  }),
  auto: true,
})
const data = computed(() => summary.data)

// A tile reads "–" until the first response, not a misleading 0.
const tile = (value) => (value === undefined || value === null ? '–' : value)

// "1 Dec – 31 Dec", from the server's resolved dates, so the tile says exactly
// which days the hours cover.
const periodRange = computed(() => {
  const f = data.value?.filters
  if (!f) return ''
  const fmt = (d) => formatDate(d, 'D MMM')
  return `${fmt(f.from_date)} – ${fmt(f.to_date)}`
})

// The tile opens the list the number was counted from. Null until the first
// response, when there are no filters to hand over yet.
const listLink = (name, filters) =>
  filters ? { name, query: { filters: JSON.stringify(filters) } } : null
const clientsLink = computed(() => listLink('Organizations', data.value?.client_filters))
const leadsLink = computed(() => listLink('Leads', data.value?.lead_filters))

const chartConfig = computed(() => {
  const rows = data.value?.billing_hours || []
  if (!rows.length) return null
  return {
    data: rows,
    xAxis: { key: 'client', type: 'category', title: __('Client') },
    yAxis: { title: __('Hours') },
    // showDataLabels prints each client's hours on top of its bar.
    series: [{ name: 'hours', type: 'bar', showDataLabels: true }],
  }
})

function clearFilters() {
  period.value = DEFAULT_PERIOD
  territory.value = ''
  user.value = ''
}

watch([period, territory, user], () => summary.reload())

usePageMeta(() => ({ title: __('CRM Dashboard') }))
</script>

<style scoped>
.dash__filters {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--tsi-space-3);
  padding: var(--tsi-space-4) var(--tsi-space-5) var(--tsi-space-2);
}
.dash__control {
  display: flex;
  align-items: center;
  gap: var(--tsi-space-1);
  font-size: 12px;
  color: var(--tsi-color-neutral-600);
}
.dash__select {
  font-size: 13px;
  height: 28px;
  padding: 2px var(--tsi-space-2);
  border: 1px solid var(--tsi-color-divider);
  border-radius: var(--tsi-radius-md);
  background: var(--tsi-color-neutral-100);
  color: var(--tsi-color-text);
}
.dash__clear {
  font-size: 12px;
  color: var(--tsi-color-accent-700);
  background: none;
  border: none;
  cursor: pointer;
  text-decoration: underline;
}

.dash__body {
  padding: var(--tsi-space-3) var(--tsi-space-5) var(--tsi-space-6);
  font-family: var(--tsi-font-body);
  color: var(--tsi-color-text);
}
.dash__tiles {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
  gap: var(--tsi-space-3);
}
.dash__tile {
  padding: var(--tsi-space-4);
  border: 1px solid var(--tsi-color-divider);
  border-radius: var(--tsi-radius-lg);
  background: var(--tsi-color-neutral-100);
}
.dash__tile--link {
  display: block;
  text-decoration: none;
  color: inherit;
  cursor: pointer;
}
.dash__tile--link:hover {
  border-color: var(--tsi-color-accent);
  background: var(--tsi-color-bg);
}
.dash__tile-label {
  font-size: 12px;
  color: var(--tsi-color-neutral-600);
}
.dash__tile-note {
  margin-left: var(--tsi-space-1);
  color: var(--tsi-color-neutral-500);
}
.dash__tile-value {
  margin-top: var(--tsi-space-1);
  font-family: var(--tsi-font-heading);
  font-size: 28px;
  font-weight: var(--tsi-font-heading-weight);
}

.dash__chart {
  margin-top: var(--tsi-space-4);
  padding: var(--tsi-space-4);
  border: 1px solid var(--tsi-color-divider);
  border-radius: var(--tsi-radius-lg);
  background: var(--tsi-color-neutral-100);
}
.dash__chart-title {
  margin-bottom: var(--tsi-space-2);
  font-size: 14px;
  font-weight: 600;
}
.dash__chart-note {
  margin-top: var(--tsi-space-2);
  font-size: 12px;
  color: var(--tsi-color-neutral-600);
}
.dash__status {
  padding: var(--tsi-space-6) var(--tsi-space-4);
  text-align: center;
  font-size: 13px;
  color: var(--tsi-color-neutral-600);
}
</style>
