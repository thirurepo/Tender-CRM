<!--
  The Leads dashboard (sidebar: Dashboard → Leads). One page for everyone:
  a salesperson sees the leads crm's permissions give them, a manager sees the
  team and gets the owner / territory filters and the per-owner table.

  Backed by tender_crm.api.lead_dashboard.get_lead_dashboard, which owns every
  definition shown here (available, last contacted, neglected, follow-up
  buckets) — this page only renders what it is given, so a tile and the list
  under it can never disagree.

  Snapshot figures (available, follow-ups, neglected) are as of today; only the
  "this period" tiles follow the period picker.
-->
<template>
  <div class="flex h-full flex-col overflow-hidden">
    <LayoutHeader>
      <template #left-header>
        <ViewBreadcrumbs routeName="Leads Dashboard" />
      </template>
      <template #right-header>
        <Button
          :label="__('Refresh')"
          :iconLeft="LucideRefreshCcw"
          @click="load"
        />
      </template>
    </LayoutHeader>

    <div class="ld">
      <div class="ld__filters">
        <label class="ld__control">
          <span>{{ __('Period') }}</span>
          <select v-model.number="periodDays" class="ld__select">
            <option v-for="d in PERIODS" :key="d" :value="d">
              {{ __('Last {0} days', [d]) }}
            </option>
          </select>
        </label>
        <template v-if="manager">
          <label class="ld__control">
            <span>{{ __('Owner') }}</span>
            <select v-model="leadOwner" class="ld__select">
              <option value="">{{ __('Everyone') }}</option>
              <option v-for="u in userOptions" :key="u.name" :value="u.name">
                {{ u.full_name || u.name }}
              </option>
            </select>
          </label>
          <label class="ld__control">
            <span>{{ __('Territory') }}</span>
            <select v-model="territory" class="ld__select">
              <option value="">{{ __('All') }}</option>
              <option v-for="t in territories" :key="t" :value="t">
                {{ t }}
              </option>
            </select>
          </label>
        </template>
        <span v-if="data" class="ld__asof">
          {{ __('As of {0}', [formatDate(data.as_of, 'D MMM YYYY')]) }}
        </span>
      </div>

      <div v-if="state.error" class="ld__status">
        {{ __('Could not load the dashboard.') }}
        <button type="button" class="ld__link" @click="load">
          {{ __('Retry') }}
        </button>
      </div>
      <div v-else-if="!data" class="ld__status">{{ __('Loading…') }}</div>

      <template v-else>
        <!-- KPI tiles. The actionable ones jump to the list that explains them. -->
        <div class="ld__tiles">
          <button
            v-for="tile in tiles"
            :key="tile.key"
            type="button"
            class="ld__tile"
            :class="{
              'ld__tile--alert': tile.alert && tile.value > 0,
              'ld__tile--static': !tile.target,
            }"
            :disabled="!tile.target"
            @click="tile.target && jumpTo(tile.target)"
          >
            <span class="ld__tile-value">{{ tile.value }}</span>
            <span class="ld__tile-label">{{ __(tile.label) }}</span>
            <span v-if="tile.hint" class="ld__tile-hint">{{ tile.hint }}</span>
          </button>
        </div>

        <!-- Follow-ups: the working list. -->
        <section ref="followUpsEl" class="ld__card">
          <header class="ld__card-head">
            <h2 class="ld__card-title">{{ __('Follow-ups') }}</h2>
            <div class="ld__tabs" role="tablist">
              <button
                v-for="tab in FOLLOW_UP_TABS"
                :key="tab.key"
                type="button"
                role="tab"
                class="ld__tab"
                :class="{ 'ld__tab--active': followUpTab === tab.key }"
                :aria-selected="followUpTab === tab.key"
                @click="followUpTab = tab.key"
              >
                {{ __(tab.label) }}
                <span class="ld__tab-count">{{
                  data.follow_ups[tab.key].count
                }}</span>
              </button>
            </div>
          </header>
          <LeadRows
            :rows="data.follow_ups[followUpTab].rows"
            :total="data.follow_ups[followUpTab].count"
            :empty="__(FOLLOW_UP_TABS.find((t) => t.key === followUpTab).empty)"
            editable
            @reschedule="reschedule"
          />
        </section>

        <div class="ld__grid">
          <section class="ld__card">
            <header class="ld__card-head">
              <h2 class="ld__card-title">
                {{ __('Available leads by status') }}
              </h2>
            </header>
            <BarList :items="statusBars" />
          </section>

          <section ref="neglectedEl" class="ld__card">
            <header class="ld__card-head">
              <h2 class="ld__card-title">
                {{
                  __('Neglected — no contact in {0}+ days', [data.neglect_days])
                }}
              </h2>
            </header>
            <LeadRows
              :rows="data.neglected"
              :total="data.kpis.neglected"
              :empty="__('Every open lead has been touched recently.')"
              compact
            />
          </section>
        </div>

        <section v-if="data.unworked.length" class="ld__card">
          <header class="ld__card-head">
            <h2 class="ld__card-title">
              {{ __('New leads nobody has worked yet') }}
            </h2>
          </header>
          <LeadRows :rows="data.unworked" :empty="''" compact />
        </section>

        <section v-if="data.by_owner" class="ld__card">
          <header class="ld__card-head">
            <h2 class="ld__card-title">{{ __('By salesperson') }}</h2>
          </header>
          <div class="ld__table-wrap">
            <table class="ld__table">
              <thead>
                <tr>
                  <th>{{ __('Owner') }}</th>
                  <th class="num">{{ __('Available') }}</th>
                  <th class="num">{{ __('Overdue') }}</th>
                  <th class="num">{{ __('Due today') }}</th>
                  <th class="num">{{ __('Contacted today') }}</th>
                  <th class="num">{{ __('Neglected') }}</th>
                  <th class="num">{{ __('Converted') }}</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in data.by_owner" :key="row.owner || '—'">
                  <td>
                    <span v-if="row.owner">{{
                      getUser(row.owner).full_name
                    }}</span>
                    <span v-else class="ld__muted">{{ __('No owner') }}</span>
                  </td>
                  <td class="num">{{ row.available }}</td>
                  <td class="num" :class="{ ld__alert: row.overdue }">
                    {{ row.overdue }}
                  </td>
                  <td class="num">{{ row.due_today }}</td>
                  <td class="num">{{ row.contacted_today }}</td>
                  <td class="num">{{ row.neglected }}</td>
                  <td class="num">{{ row.converted }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>

        <div class="ld__grid">
          <section class="ld__card">
            <header class="ld__card-head">
              <h2 class="ld__card-title">
                {{ __('Available leads by source') }}
              </h2>
            </header>
            <BarList :items="toBars(data.by_source)" />
          </section>
          <section class="ld__card">
            <header class="ld__card-head">
              <h2 class="ld__card-title">
                {{ __('Available leads by territory') }}
              </h2>
            </header>
            <BarList :items="toBars(data.by_territory)" />
          </section>
        </div>
      </template>
    </div>
  </div>
</template>

<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { Button, call, usePageMeta } from 'frappe-ui'
import LayoutHeader from '@/components/LayoutHeader.vue'
import ViewBreadcrumbs from '@/components/ViewBreadcrumbs.vue'
import BarList from '@/components/LeadsDashboard/BarList.vue'
import LeadRows from '@/components/LeadsDashboard/LeadRows.vue'
import { usersStore } from '@/stores/users'
import { statusesStore } from '@/stores/statuses'
import { formatDate } from '@/utils'
import { getLastXDays, parseDateRange } from '@/utils/dashboard'
import LucideRefreshCcw from '~icons/lucide/refresh-ccw'

const PERIODS = [7, 30, 60, 90]

// Keys match get_lead_dashboard's follow_ups buckets. "later" is left off on
// purpose: a follow-up more than a week out is not today's work.
const FOLLOW_UP_TABS = [
  { key: 'overdue', label: 'Overdue', empty: 'Nothing overdue.' },
  { key: 'today', label: 'Today', empty: 'No follow-ups due today.' },
  { key: 'week', label: 'Next 7 days', empty: 'Nothing scheduled this week.' },
  {
    key: 'not_set',
    label: 'Not scheduled',
    empty: 'Every open lead has a follow-up date.',
  },
]

const { users, getUser, isManager } = usersStore()
const { getLeadStatus } = statusesStore()

const manager = computed(() => isManager())
const userOptions = computed(() => users.data?.crmUsers || [])

const periodDays = ref(30)
const leadOwner = ref('')
const territory = ref('')
const followUpTab = ref('overdue')

const data = ref(null)
// Own state rather than a createResource, for the same reason as ActivityFeed:
// a filter change mid-request must not render the previous filters' response.
const state = reactive({ error: null })
let generation = 0

async function load() {
  const requestedFor = ++generation
  state.error = null
  const [fromDate, toDate] = parseDateRange(getLastXDays(periodDays.value))
  try {
    const result = await call(
      'tender_crm.api.lead_dashboard.get_lead_dashboard',
      {
        lead_owner: leadOwner.value || null,
        territory: territory.value || null,
        from_date: fromDate,
        to_date: toDate,
      },
    )
    if (requestedFor !== generation) return
    data.value = result
    // Land on the first tab with something in it, so the page opens on work.
    if (!result.follow_ups[followUpTab.value].count) {
      const first = FOLLOW_UP_TABS.find((t) => result.follow_ups[t.key].count)
      if (first) followUpTab.value = first.key
    }
  } catch (error) {
    if (requestedFor === generation) state.error = error
  }
}

watch([periodDays, leadOwner, territory], load, { immediate: true })

const territories = ref([])
call('frappe.client.get_list', {
  doctype: 'CRM Territory',
  fields: ['name'],
  filters: { is_group: 0 },
  order_by: 'name asc',
  limit_page_length: 0,
})
  .then((rows) => (territories.value = rows.map((r) => r.name)))
  .catch(() => (territories.value = []))

const tiles = computed(() => {
  const k = data.value.kpis
  const period = __('last {0} days', [periodDays.value])
  return [
    { key: 'available', label: 'Available leads', value: k.available },
    {
      key: 'overdue',
      label: 'Follow-ups overdue',
      value: k.overdue,
      alert: true,
      target: 'overdue',
    },
    {
      key: 'due_today',
      label: 'Due today',
      value: k.due_today,
      target: 'today',
    },
    {
      key: 'not_set',
      label: 'No follow-up set',
      value: data.value.follow_ups.not_set.count,
      target: 'not_set',
    },
    {
      key: 'contacted_today',
      label: 'Contacted today',
      value: k.contacted_today,
    },
    {
      key: 'neglected',
      label: 'Neglected',
      value: k.neglected,
      alert: true,
      target: 'neglected',
    },
    { key: 'new', label: 'New', value: k.new, hint: period },
    {
      key: 'contacted',
      label: 'Contacted',
      value: k.contacted_in_period,
      hint: period,
    },
    { key: 'converted', label: 'Converted', value: k.converted, hint: period },
    { key: 'lost', label: 'Lost', value: k.lost, hint: period },
  ]
})

const followUpsEl = ref(null)
const neglectedEl = ref(null)

function jumpTo(target) {
  if (target === 'neglected') {
    neglectedEl.value?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    return
  }
  followUpTab.value = target
  followUpsEl.value?.scrollIntoView({ behavior: 'smooth', block: 'start' })
}

async function reschedule(lead, date) {
  // Straight through set_value, as the Tasks page does for status: CRM Lead's
  // own permission check applies, and nothing server-side needs to react.
  try {
    await call('frappe.client.set_value', {
      doctype: 'CRM Lead',
      name: lead.name,
      fieldname: 'tsi_next_follow_up',
      value: date || null,
    })
  } catch (error) {
    state.error = error
    return
  }
  load()
}

const statusBars = computed(() =>
  data.value.by_status.map((s) => ({
    label: s.status || __('No status'),
    count: s.count,
    indicator: getLeadStatus(s.status)?.color,
  })),
)

function toBars(items) {
  return items.map((i) => ({ label: i.value || __('Not set'), count: i.count }))
}

usePageMeta(() => ({ title: __('Leads Dashboard') }))
</script>

<style scoped>
.ld {
  font-family: var(--tsi-font-body);
  color: var(--tsi-color-text);
  flex: 1;
  min-height: 0;
  padding: 0 var(--tsi-space-4) var(--tsi-space-6);
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: var(--tsi-space-3);
}

.ld__filters {
  position: sticky;
  top: 0;
  z-index: 1;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--tsi-space-2);
  padding: var(--tsi-space-3) 0;
  background: var(--tsi-color-neutral-100);
  border-bottom: 1px solid var(--tsi-color-divider);
}
.ld__control {
  display: flex;
  align-items: center;
  gap: var(--tsi-space-1);
  font-size: 12px;
  color: var(--tsi-color-neutral-600);
}
.ld__select {
  font-size: 12px;
  padding: 2px var(--tsi-space-1);
  border: 1px solid var(--tsi-color-divider);
  border-radius: var(--tsi-radius-md);
  background: var(--tsi-color-neutral-100);
  color: var(--tsi-color-text);
  height: 26px;
}
.ld__asof {
  margin-left: auto;
  font-size: 12px;
  color: var(--tsi-color-neutral-500);
}

.ld__tiles {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(150px, 1fr));
  gap: var(--tsi-space-2);
}
.ld__tile {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 2px;
  padding: var(--tsi-space-2) var(--tsi-space-3);
  border: 1px solid var(--tsi-color-divider);
  border-radius: var(--tsi-radius-lg);
  background: var(--tsi-color-neutral-100);
  text-align: left;
  cursor: pointer;
}
.ld__tile:hover:not(:disabled) {
  border-color: var(--tsi-color-accent);
}
.ld__tile--static {
  cursor: default;
}
.ld__tile-value {
  font-family: var(--tsi-font-heading);
  font-weight: var(--tsi-font-heading-weight);
  font-size: 26px;
  line-height: 1.1;
  font-variant-numeric: tabular-nums;
}
.ld__tile-label {
  font-size: 12px;
  color: var(--tsi-color-neutral-700);
}
.ld__tile-hint {
  font-size: 11px;
  color: var(--tsi-color-neutral-500);
}
.ld__tile--alert .ld__tile-value,
.ld__alert {
  color: var(--tsi-color-accent-2-700);
}

.ld__card {
  border: 1px solid var(--tsi-color-divider);
  border-radius: var(--tsi-radius-lg);
  background: var(--tsi-color-neutral-100);
  min-width: 0;
}
.ld__card-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: var(--tsi-space-2);
  padding: var(--tsi-space-2) var(--tsi-space-3);
  border-bottom: 1px solid var(--tsi-color-divider);
}
.ld__card-title {
  font-family: var(--tsi-font-heading);
  font-weight: var(--tsi-font-heading-weight);
  font-size: 14px;
}
.ld__grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(320px, 1fr));
  gap: var(--tsi-space-3);
}

.ld__tabs {
  display: flex;
  flex-wrap: wrap;
  gap: var(--tsi-space-1);
}
.ld__tab {
  font-size: 12px;
  padding: 3px var(--tsi-space-2);
  border: 1px solid var(--tsi-color-divider);
  border-radius: var(--tsi-radius-lg);
  background: transparent;
  color: var(--tsi-color-neutral-700);
  cursor: pointer;
}
.ld__tab--active {
  background: var(--tsi-color-accent-100);
  border-color: var(--tsi-color-accent);
  color: var(--tsi-color-accent-800);
  font-weight: 600;
}
.ld__tab-count {
  margin-left: 4px;
  font-variant-numeric: tabular-nums;
  color: var(--tsi-color-neutral-600);
}

.ld__muted {
  font-size: 11px;
  color: var(--tsi-color-neutral-500);
}

.ld__table-wrap {
  overflow-x: auto;
}
.ld__table {
  width: 100%;
  border-collapse: collapse;
  font-size: 12px;
}
.ld__table th,
.ld__table td {
  padding: 6px var(--tsi-space-3);
  border-bottom: 1px solid var(--tsi-color-divider);
  text-align: left;
  white-space: nowrap;
}
.ld__table th {
  font-weight: 600;
  color: var(--tsi-color-neutral-600);
}
.ld__table .num {
  text-align: right;
  font-variant-numeric: tabular-nums;
}

.ld__status {
  padding: var(--tsi-space-6) var(--tsi-space-4);
  text-align: center;
  font-size: 13px;
  color: var(--tsi-color-neutral-600);
}
.ld__link {
  font-size: 12px;
  color: var(--tsi-color-accent-700);
  background: none;
  border: none;
  cursor: pointer;
  text-decoration: underline;
}
</style>
