<!--
  One row of the Activity Feed: who did what to which record, and when.

  Hovering (or keyboard-focusing) a row shows its full message in a pop-up;
  clicking opens the same message in a dialog. Neither navigates — the dialog's
  "Open record" button does, through the named route the server built
  (tender_crm.api.feed._route_for), never a hand-assembled path. A row used to
  be a plain link, which meant the only way to read a long comment was to leave
  the feed and lose your place.

  Every sentence here — "commented", "moved this to Qualified", "assigned this
  to Eric" — arrives already built and translated in `event.summary`. The row
  only lays it out; it does not interpret event types, beyond picking an icon
  and deciding whether a status pill or an excerpt is worth showing.
-->
<template>
  <div
    class="feed-event"
    role="button"
    tabindex="0"
    :aria-label="`${event.actor_name} ${event.summary} ${event.reference_title}`"
    @click="open = true"
    @keydown.enter.prevent="open = true"
    @keydown.space.prevent="open = true"
  >
    <div class="feed-event__avatar">
      <span v-if="!event.actor" class="feed-event__legacy" :title="__('Legacy CRM')">
        <FeatherIcon name="archive" class="size-3.5" />
      </span>
      <UserAvatar v-else :user="event.actor" size="md" />
    </div>

    <div class="feed-event__body">
      <div class="feed-event__line">
        <span class="feed-event__actor">{{ event.actor_name }}</span>
        <span class="feed-event__summary">{{ event.summary }}</span>
        <span class="feed-event__entity" :class="`feed-event__entity--${event.entity}`">
          {{ entityLabel }}
        </span>
        <span class="feed-event__title">{{ event.reference_title }}</span>
      </div>
      <div v-if="event.detail" class="feed-event__detail">{{ event.detail }}</div>
    </div>

    <div class="feed-event__meta">
      <FeatherIcon :name="icon" class="feed-event__icon" />
      <span v-if="isDateOnly(event)" class="feed-event__time" :title="__('Date carried over from the legacy CRM — no time of day was recorded')">
        {{ formatDate(event.timestamp, 'D MMM YYYY') }}
      </span>
      <TimelineTimestamp v-else :date="event.timestamp" class-name="feed-event__time" />
    </div>

    <!-- Full message on hover/focus. Pure CSS show/hide: no listeners to leak
         across a long infinite-scroll list. -->
    <div class="feed-event__popup" role="tooltip">
      <div class="feed-event__popup-head">
        {{ event.actor_name }} {{ event.summary }} · {{ entityLabel }} {{ event.reference_title }}
      </div>
      <div class="feed-event__popup-body">{{ message }}</div>
    </div>

    <Dialog v-model="open" :options="{ title: event.reference_title, size: 'lg' }">
      <template #body-content>
        <div class="feed-event__dialog-head">
          {{ event.actor_name }} {{ event.summary }}
        </div>
        <div class="feed-event__dialog-body">{{ message }}</div>
        <div class="feed-event__dialog-actions">
          <Button variant="solid" :label="__('Open record')" @click.stop="openRecord" />
        </div>
      </template>
    </Dialog>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { Button, Dialog, FeatherIcon } from 'frappe-ui'
import TimelineTimestamp from '@/components/Activities/TimelineTimestamp.vue'
import UserAvatar from '@/components/UserAvatar.vue'
import { formatDate } from '@/utils'
import { isDateOnly } from '@/utils/activityFeed'

const props = defineProps({
  event: { type: Object, required: true },
})

// The sidebar's vocabulary, not doctype names: a CRM Organization is a
// "Client" everywhere a user can see it.
const ENTITY_LABELS = {
  lead: 'Lead',
  client: 'Client',
  task: 'Task',
  ticket: 'Ticket',
}

const ICONS = {
  created: 'plus-circle',
  comment: 'message-square',
  status_change: 'arrow-right-circle',
  email: 'mail',
  call: 'phone',
  assignment: 'user-plus',
  field_change: 'edit-3',
}

const router = useRouter()
const open = ref(false)

// The whole message where the server sent one (comments, emails), else the
// excerpt, else the sentence the row already shows — so the pop-up is never empty.
const message = computed(
  () => props.event.full_detail || props.event.detail || props.event.summary,
)

function openRecord() {
  open.value = false
  router.push(props.event.route)
}

const entityLabel = computed(() => __(ENTITY_LABELS[props.event.entity] || props.event.entity))
const icon = computed(() => ICONS[props.event.event_type] || 'activity')
</script>

<style scoped>
.feed-event {
  display: flex;
  align-items: flex-start;
  gap: var(--tsi-space-3);
  padding: var(--tsi-space-2) var(--tsi-space-4);
  position: relative;
  cursor: pointer;
  color: var(--tsi-color-text);
  font-family: var(--tsi-font-body);
  border-left: 2px solid transparent;
}
.feed-event:hover,
.feed-event:focus-visible {
  background: var(--tsi-color-bg);
  border-left-color: var(--tsi-color-accent);
}

.feed-event__popup {
  display: none;
  position: absolute;
  left: var(--tsi-space-4);
  top: 100%;
  z-index: 20;
  width: min(480px, calc(100% - 2 * var(--tsi-space-4)));
  max-height: 260px;
  overflow-y: auto;
  padding: var(--tsi-space-3);
  border: 1px solid var(--tsi-color-divider);
  border-radius: var(--tsi-radius-lg);
  background: var(--tsi-color-neutral-100);
  box-shadow: 0 6px 20px rgba(0, 0, 0, 0.15);
  pointer-events: none;
}
.feed-event:hover .feed-event__popup,
.feed-event:focus-visible .feed-event__popup {
  display: block;
}
.feed-event__popup-head {
  margin-bottom: var(--tsi-space-1);
  font-size: 11px;
  color: var(--tsi-color-neutral-600);
}
.feed-event__popup-body,
.feed-event__dialog-body {
  font-size: 13px;
  line-height: 1.5;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.feed-event__dialog-head {
  margin-bottom: var(--tsi-space-2);
  font-size: 12px;
  color: var(--tsi-color-neutral-600);
}
.feed-event__dialog-actions {
  display: flex;
  justify-content: flex-end;
  margin-top: var(--tsi-space-4);
}

.feed-event__avatar {
  flex-shrink: 0;
  padding-top: 1px;
}
.feed-event__legacy {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  border-radius: 50%;
  background: var(--tsi-color-neutral-200);
  color: var(--tsi-color-neutral-600);
}

.feed-event__body {
  flex: 1;
  min-width: 0;
}
.feed-event__line {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  column-gap: var(--tsi-space-1);
  font-size: 13px;
  line-height: 1.5;
}
.feed-event__actor {
  font-weight: 600;
}
.feed-event__summary {
  color: var(--tsi-color-neutral-700);
}
.feed-event__title {
  font-weight: 600;
  color: var(--tsi-color-accent-700);
}
.feed-event__entity {
  font-size: 10px;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  padding: 0 var(--tsi-space-1);
  border-radius: var(--tsi-radius-md);
  background: var(--tsi-color-neutral-200);
  color: var(--tsi-color-neutral-700);
}
/* One tint per sidebar entity, drawn from the design's two accent ramps so
   the four stay distinguishable without introducing new colours. */
.feed-event__entity--lead {
  background: var(--tsi-color-accent-100);
  color: var(--tsi-color-accent-800);
}
.feed-event__entity--client {
  background: var(--tsi-color-accent-2-100);
  color: var(--tsi-color-accent-2-800);
}
.feed-event__entity--ticket {
  background: var(--tsi-color-accent-2-200);
  color: var(--tsi-color-accent-2-900);
}

.feed-event__detail {
  margin-top: 2px;
  font-size: 12px;
  color: var(--tsi-color-neutral-600);
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.feed-event__meta {
  display: flex;
  align-items: center;
  gap: var(--tsi-space-1);
  flex-shrink: 0;
  padding-top: 2px;
}
.feed-event__icon {
  width: 13px;
  height: 13px;
  color: var(--tsi-color-neutral-500);
}
.feed-event__time,
:deep(.feed-event__time) {
  font-size: 12px;
  color: var(--tsi-color-neutral-500);
  white-space: nowrap;
}
</style>
