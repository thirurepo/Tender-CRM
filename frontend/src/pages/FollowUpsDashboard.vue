<!--
  The Follow-ups dashboard (sidebar: Dashboard → Follow-ups). Leads and clients
  the team is actively tracking, who owns each next follow-up, and — for a
  manager — which ones have slipped far enough that they need to step in.

  Backed by tender_crm.api.follow_up_dashboard.get_follow_up_dashboard, which
  owns every rule on this page (what counts as tracked, who the effective
  owner is, when a follow-up escalates) and decides the scope: a team view for
  System Manager / Sales Manager / TSI CRM Global Access, "my follow-ups" for
  everyone else. The page renders the scope it is given rather than guessing
  from roles client-side, so the two can never disagree.
-->
<template>
  <div class="flex h-full flex-col overflow-hidden">
    <LayoutHeader>
      <template #left-header>
        <ViewBreadcrumbs routeName="Follow-ups Dashboard" />
      </template>
      <template #right-header>
        <Button
          :label="__('Refresh')"
          :iconLeft="LucideRefreshCcw"
          @click="load"
        />
      </template>
    </LayoutHeader>

    <div class="fud">
      <div class="fud__filters">
        <div class="fud__chips" role="group" :aria-label="__('Record type')">
          <button
            v-for="chip in TYPE_CHIPS"
            :key="chip.value"
            type="button"
            class="fud__chip"
            :class="{ 'fud__chip--active': recordType === chip.value }"
            :aria-pressed="recordType === chip.value"
            @click="recordType = chip.value"
          >
            {{ __(chip.label) }}
          </button>
        </div>
        <label v-if="team" class="fud__control">
          <span>{{ __('Follow-up owner') }}</span>
          <select v-model="owner" class="fud__select">
            <option value="">{{ __('Everyone') }}</option>
            <option :value="UNOWNED">{{ __('No owner') }}</option>
            <option v-for="u in userOptions" :key="u.name" :value="u.name">
              {{ u.full_name || u.name }}
            </option>
          </select>
        </label>
        <span v-if="data" class="fud__asof">
          {{ team ? __('Team view') : __('My follow-ups') }} ·
          {{ __('as of {0}', [formatDate(data.as_of, 'D MMM YYYY')]) }}
        </span>
      </div>

      <div v-if="state.error" class="fud__status">
        {{ __('Could not load follow-ups.') }}
        <button type="button" class="fud__link" @click="load">
          {{ __('Retry') }}
        </button>
      </div>
      <div v-else-if="!data" class="fud__status">{{ __('Loading…') }}</div>

      <template v-else>
        <div class="fud__tiles">
          <button
            v-for="tile in tiles"
            :key="tile.key"
            type="button"
            class="fud__tile"
            :class="{
              'fud__tile--alert': tile.alert && tile.value > 0,
              'fud__tile--static': !tile.target,
            }"
            :disabled="!tile.target"
            @click="tile.target && jumpTo(tile.target)"
          >
            <span class="fud__tile-value">{{ tile.value }}</span>
            <span class="fud__tile-label">{{ tile.label }}</span>
            <span v-if="tile.hint" class="fud__tile-hint">{{ tile.hint }}</span>
          </button>
        </div>

        <!-- Managers: the short list of things that need them, first. -->
        <section
          v-if="team"
          ref="escalationsEl"
          class="fud__card fud__card--alert"
        >
          <header class="fud__card-head">
            <h2 class="fud__card-title">
              {{ __('Needs you — {0}+ days overdue', [data.escalation_days]) }}
            </h2>
            <span class="fud__muted">
              {{ __('Nudge the owner, reassign, or take it yourself.') }}
            </span>
          </header>
          <FollowUpRows
            :rows="data.escalations"
            :total="data.kpis.escalated"
            :empty="
              __('Nothing has slipped. No follow-up is {0}+ days overdue.', [
                data.escalation_days,
              ])
            "
            :canReassign="team"
            :users="userOptions"
            @reschedule="reschedule"
            @reassign="reassign"
          />
        </section>

        <section ref="followUpsEl" class="fud__card">
          <header class="fud__card-head">
            <h2 class="fud__card-title">{{ __('Follow-ups') }}</h2>
            <div class="fud__chips" role="tablist">
              <button
                v-for="tab in TABS"
                :key="tab.key"
                type="button"
                role="tab"
                class="fud__chip"
                :class="{ 'fud__chip--active': tab.key === activeTab }"
                :aria-selected="tab.key === activeTab"
                @click="activeTab = tab.key"
              >
                {{ __(tab.label) }}
                <span class="fud__count">{{
                  data.follow_ups[tab.key].count
                }}</span>
              </button>
            </div>
          </header>
          <FollowUpRows
            :rows="data.follow_ups[activeTab].rows"
            :total="data.follow_ups[activeTab].count"
            :empty="__(TABS.find((t) => t.key === activeTab).empty)"
            :canReassign="team"
            :users="userOptions"
            @reschedule="reschedule"
            @reassign="reassign"
          />
        </section>

        <section v-if="team" class="fud__card">
          <header class="fud__card-head">
            <h2 class="fud__card-title">{{ __('By follow-up owner') }}</h2>
            <span class="fud__muted">{{
              __('Click a name to see only their follow-ups.')
            }}</span>
          </header>
          <div class="fud__table-wrap">
            <table class="fud__table">
              <thead>
                <tr>
                  <th>{{ __('Owner') }}</th>
                  <th class="num">{{ __('Leads') }}</th>
                  <th class="num">{{ __('Clients') }}</th>
                  <th class="num">{{ __('Needs you') }}</th>
                  <th class="num">{{ __('Overdue') }}</th>
                  <th class="num">{{ __('Today') }}</th>
                  <th class="num">{{ __('Next 7 days') }}</th>
                  <th class="num">{{ __('Not scheduled') }}</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in data.by_owner" :key="row.owner || UNOWNED">
                  <td>
                    <button
                      type="button"
                      class="fud__link fud__link--plain"
                      @click="owner = row.owner || UNOWNED"
                    >
                      {{
                        row.owner
                          ? getUser(row.owner).full_name
                          : __('No owner')
                      }}
                    </button>
                  </td>
                  <td class="num">{{ row.leads }}</td>
                  <td class="num">{{ row.clients }}</td>
                  <td class="num" :class="{ fud__alert: row.escalated }">
                    {{ row.escalated }}
                  </td>
                  <td class="num">{{ row.overdue }}</td>
                  <td class="num">{{ row.due_today }}</td>
                  <td class="num">{{ row.week }}</td>
                  <td class="num">{{ row.not_set }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      </template>
    </div>
  </div>
</template>

<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { Button, call, usePageMeta } from 'frappe-ui'
import LayoutHeader from '@/components/LayoutHeader.vue'
import ViewBreadcrumbs from '@/components/ViewBreadcrumbs.vue'
import FollowUpRows from '@/components/FollowUps/FollowUpRows.vue'
import { usersStore } from '@/stores/users'
import { formatDate } from '@/utils'
import LucideRefreshCcw from '~icons/lucide/refresh-ccw'

// Must match follow_up_dashboard.UNOWNED.
const UNOWNED = '__unowned__'

const TYPE_CHIPS = [
  { value: '', label: 'All' },
  { value: 'lead', label: 'Leads' },
  { value: 'client', label: 'Clients' },
]

// Keys match get_follow_up_dashboard's follow_ups buckets. "later" is left
// off on purpose: a follow-up more than a week out is not this week's work.
const TABS = [
  { key: 'overdue', label: 'Overdue', empty: 'Nothing overdue.' },
  { key: 'today', label: 'Today', empty: 'No follow-ups due today.' },
  { key: 'week', label: 'Next 7 days', empty: 'Nothing scheduled this week.' },
  {
    key: 'not_set',
    label: 'Not scheduled',
    empty: 'Everything tracked has a next follow-up date.',
  },
]

const { users, getUser } = usersStore()
const userOptions = computed(() => users.data?.crmUsers || [])

const recordType = ref('')
const owner = ref('')
const activeTab = ref('overdue')

const data = ref(null)
// Own state rather than a createResource, for the same reason as ActivityFeed:
// a filter change mid-request must not render the previous filters' response.
const state = reactive({ error: null })
let generation = 0

const team = computed(() => data.value?.scope === 'team')

async function load() {
  const requestedFor = ++generation
  state.error = null
  try {
    const result = await call(
      'tender_crm.api.follow_up_dashboard.get_follow_up_dashboard',
      {
        owner: owner.value || null,
        record_type: recordType.value || null,
      },
    )
    if (requestedFor !== generation) return
    data.value = result
    // Open on the first tab with something in it, so the page lands on work.
    if (!result.follow_ups[activeTab.value].count) {
      const first = TABS.find((t) => result.follow_ups[t.key].count)
      if (first) activeTab.value = first.key
    }
  } catch (error) {
    if (requestedFor === generation) state.error = error
  }
}

watch([recordType, owner], load, { immediate: true })

const tiles = computed(() => {
  const k = data.value.kpis
  const list = [
    {
      key: 'tracked',
      label: __('Tracked'),
      value: k.tracked,
      hint: __('{0} leads · {1} clients', [k.tracked_leads, k.tracked_clients]),
    },
  ]
  if (team.value) {
    list.push({
      key: 'escalated',
      label: __('Needs you'),
      value: k.escalated,
      hint: __('{0}+ days overdue', [data.value.escalation_days]),
      alert: true,
      target: 'escalations',
    })
  }
  list.push(
    {
      key: 'overdue',
      label: __('Overdue'),
      value: k.overdue,
      alert: !team.value,
      target: 'overdue',
    },
    {
      key: 'today',
      label: __('Due today'),
      value: k.due_today,
      target: 'today',
    },
    { key: 'week', label: __('Next 7 days'), value: k.week, target: 'week' },
    {
      key: 'not_set',
      label: __('Not scheduled'),
      value: k.not_set,
      target: 'not_set',
    },
  )
  if (team.value) {
    list.push({
      key: 'unowned',
      label: __('No owner'),
      value: k.unowned,
      alert: true,
      target: 'unowned',
    })
  }
  return list
})

const escalationsEl = ref(null)
const followUpsEl = ref(null)

function jumpTo(target) {
  if (target === 'escalations') {
    escalationsEl.value?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  } else if (target === 'unowned') {
    owner.value = UNOWNED
  } else {
    activeTab.value = target
    followUpsEl.value?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }
}

// Straight through set_value, as the Tasks page does for status: the lead's
// or client's own permission check applies, and nothing server-side reacts.
async function save(row, fieldname, value) {
  try {
    await call('frappe.client.set_value', {
      doctype: row.doctype,
      name: row.name,
      fieldname,
      value,
    })
  } catch (error) {
    state.error = error
    return
  }
  load()
}

function reschedule(row, date) {
  save(row, 'tsi_next_follow_up', date)
}

function reassign(row, user) {
  // Choosing the record's own owner stores nothing: an empty follow-up owner
  // already means them, and keeps following them if the account changes hands.
  save(row, 'tsi_follow_up_owner', user === row.record_owner ? null : user)
}

usePageMeta(() => ({ title: __('Follow-ups') }))
</script>

<style scoped>
.fud {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  font-family: var(--tsi-font-body);
  color: var(--tsi-color-text);
  padding: 0 var(--tsi-space-4) var(--tsi-space-6);
  display: flex;
  flex-direction: column;
  gap: var(--tsi-space-3);
}
.fud__filters {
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
.fud__chips {
  display: flex;
  flex-wrap: wrap;
  gap: var(--tsi-space-1);
}
.fud__chip {
  font-size: 12px;
  padding: 3px var(--tsi-space-2);
  border: 1px solid var(--tsi-color-divider);
  border-radius: var(--tsi-radius-lg);
  background: transparent;
  color: var(--tsi-color-neutral-700);
  cursor: pointer;
}
.fud__chip--active {
  background: var(--tsi-color-accent-100);
  border-color: var(--tsi-color-accent);
  color: var(--tsi-color-accent-800);
  font-weight: 600;
}
.fud__count {
  margin-left: 4px;
  font-variant-numeric: tabular-nums;
  color: var(--tsi-color-neutral-600);
}
.fud__control {
  display: flex;
  align-items: center;
  gap: var(--tsi-space-1);
  font-size: 12px;
  color: var(--tsi-color-neutral-600);
}
.fud__select {
  font-size: 12px;
  padding: 2px var(--tsi-space-1);
  border: 1px solid var(--tsi-color-divider);
  border-radius: var(--tsi-radius-md);
  background: var(--tsi-color-neutral-100);
  color: var(--tsi-color-text);
  height: 26px;
}
.fud__asof {
  margin-left: auto;
  font-size: 12px;
  color: var(--tsi-color-neutral-500);
}

.fud__tiles {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(140px, 1fr));
  gap: var(--tsi-space-2);
}
.fud__tile {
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
.fud__tile:hover:not(:disabled) {
  border-color: var(--tsi-color-accent);
}
.fud__tile--static {
  cursor: default;
}
.fud__tile-value {
  font-family: var(--tsi-font-heading);
  font-weight: var(--tsi-font-heading-weight);
  font-size: 26px;
  line-height: 1.1;
  font-variant-numeric: tabular-nums;
}
.fud__tile-label {
  font-size: 12px;
  color: var(--tsi-color-neutral-700);
}
.fud__tile-hint {
  font-size: 11px;
  color: var(--tsi-color-neutral-500);
}
.fud__tile--alert .fud__tile-value,
.fud__alert {
  color: var(--tsi-color-accent-2-700);
}

.fud__card {
  border: 1px solid var(--tsi-color-divider);
  border-radius: var(--tsi-radius-lg);
  background: var(--tsi-color-neutral-100);
  min-width: 0;
}
.fud__card--alert {
  border-left: 3px solid var(--tsi-color-accent-2-600);
}
.fud__card-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: var(--tsi-space-2);
  padding: var(--tsi-space-2) var(--tsi-space-3);
  border-bottom: 1px solid var(--tsi-color-divider);
}
.fud__card-title {
  font-family: var(--tsi-font-heading);
  font-weight: var(--tsi-font-heading-weight);
  font-size: 14px;
}
.fud__muted {
  font-size: 11px;
  color: var(--tsi-color-neutral-500);
}

.fud__table-wrap {
  overflow-x: auto;
}
.fud__table {
  width: 100%;
  border-collapse: collapse;
  font-size: 12px;
}
.fud__table th,
.fud__table td {
  padding: 6px var(--tsi-space-3);
  border-bottom: 1px solid var(--tsi-color-divider);
  text-align: left;
  white-space: nowrap;
}
.fud__table th {
  font-weight: 600;
  color: var(--tsi-color-neutral-600);
}
.fud__table .num {
  text-align: right;
  font-variant-numeric: tabular-nums;
}

.fud__status {
  padding: var(--tsi-space-6) var(--tsi-space-4);
  text-align: center;
  font-size: 13px;
  color: var(--tsi-color-neutral-600);
}
.fud__link {
  font-size: 12px;
  color: var(--tsi-color-accent-700);
  background: none;
  border: none;
  cursor: pointer;
  text-decoration: underline;
}
.fud__link--plain {
  padding: 0;
  text-decoration: none;
  color: inherit;
}
.fud__link--plain:hover {
  color: var(--tsi-color-accent-700);
  text-decoration: underline;
}
</style>
