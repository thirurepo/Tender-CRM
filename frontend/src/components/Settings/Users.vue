<template>
  <div class="flex h-full flex-col gap-6 p-6 text-ink-gray-8">
    <!-- Header -->
    <div class="flex justify-between px-2 pt-2">
      <div class="flex flex-col gap-1 w-9/12">
        <h2 class="flex gap-2 text-2xl-semibold leading-none h-5">
          {{ __('Users') }}
        </h2>
        <p class="text-p-base text-ink-gray-6">
          {{
            __(
              'Users with CRM access, their roles and territories. Roles are managed in the Frappe User form. Use Edit to enable or disable any number of territories for a user.',
            )
          }}
        </p>
      </div>
    </div>

    <!-- loading state -->
    <div v-if="crmUsers.loading" class="flex mt-28 justify-between w-full h-full">
      <Button
        :loading="crmUsers.loading"
        variant="ghost"
        class="w-full"
        size="2xl"
      />
    </div>

    <!-- Empty State -->
    <EmptyState
      v-if="!crmUsers.loading && !crmUsers.data?.length"
      name="Users"
      :description="__('Grant CRM User or CRM Manager in the Frappe User form.')"
      icon="user"
    />

    <!-- Users List -->
    <div
      v-if="!crmUsers.loading && crmUsers.data?.length"
      class="flex flex-col overflow-hidden"
    >
      <div
        v-if="crmUsers.data?.length0"
        class="flex items-center gap-2 mb-4 px-2 pt-0.5"
      >
        <TextInput
          ref="searchRef"
          v-model="search"
          :placeholder="__('Search User')"
          class="w-full"
          :debounce="300"
        >
          <template #prefix>
            <span
              class="lucide-search h-4 w-4 text-ink-gray-6"
              aria-hidden="true"
            />
          </template>
        </TextInput>
        <Select
          v-model="currentRole"
          class="shrink-0"
          :options="roleFilterOptions"
        />
      </div>
      <div
        class="grid grid-cols-[minmax(0,1fr)_14rem_13rem_4rem] items-center gap-4 px-2 pb-1 text-p-sm text-ink-gray-5"
      >
        <span>{{ __('User') }}</span>
        <span>{{ __('Territories') }}</span>
        <span>{{ __('Roles') }}</span>
        <span />
      </div>
      <ul class="divide-y divide-outline-elevation-2 overflow-y-auto overflow-x-hidden px-2">
        <template v-for="user in usersList" :key="user.name">
          <li class="grid grid-cols-[minmax(0,1fr)_14rem_13rem_4rem] items-center gap-4 py-2">
            <div class="flex min-w-0 items-center">
              <Avatar
                :image="user.user_image"
                :label="user.full_name"
                size="xl"
              />
              <div class="ml-3 flex min-w-0 flex-col">
                <div class="flex items-center text-p-base text-ink-gray-8">
                  {{ user.full_name }}
                </div>
                <div class="truncate text-p-sm text-ink-gray-5">
                  {{ user.name }}
                </div>
              </div>
            </div>
            <div class="min-w-0 text-p-sm text-ink-gray-6">
                <span v-if="user.all_territories">{{ __('All territories') }}</span>
                <span v-else-if="user.territories.length">
                  {{ user.territories.join(', ') }}
                </span>
                <span v-else class="text-ink-gray-4">{{ __('No territory') }}</span>
            </div>
            <div class="flex flex-wrap gap-1">
                <Badge
                  v-for="role in user.roles"
                  :key="role"
                  :label="roleLabels[role] || role"
                  variant="subtle"
                />
            </div>
            <div class="flex justify-end">
                <Button
                  v-if="canEdit"
                  size="sm"
                  variant="subtle"
                  :label="__('Edit')"
                  @click="openEditor(user)"
                />
            </div>
          </li>
        </template>
      </ul>
    </div>

    <!-- Territory editor -->
    <Dialog v-model="showEditor" :options="{ title: __('Territories'), size: 'lg' }">
      <template #body-content>
        <div class="flex flex-col gap-3">
          <p class="text-p-sm text-ink-gray-6">
            {{ editing?.full_name }} · {{ editing?.name }}
          </p>
          <p v-if="editing?.all_territories" class="text-p-sm text-ink-gray-6">
            {{ __('This user has Global Access and already sees every territory; selections here do not narrow what they can see.') }}
          </p>
          <TextInput v-model="terrSearch" :placeholder="__('Search territory')" />
          <div class="flex items-center justify-between text-p-sm text-ink-gray-6">
            <span>{{ __('{0} selected', [selected.size]) }}</span>
            <span class="flex gap-3">
              <button class="hover:underline" @click="selectAll">{{ __('Select all') }}</button>
              <button class="hover:underline" @click="selected = new Set()">{{ __('Clear') }}</button>
            </span>
          </div>
          <ul class="max-h-80 overflow-y-auto divide-y divide-outline-elevation-2">
            <li v-for="t in visibleTerritories" :key="t.name" class="py-1.5">
              <Checkbox
                :model-value="selected.has(t.name)"
                :label="t.name"
                @update:model-value="toggle(t.name, $event)"
              />
              <span
                v-if="t.users?.filter((u) => u !== editing?.name).length"
                class="ml-6 text-p-xs text-ink-gray-5"
              >
                {{ __('also {0}', [t.users.filter((u) => u !== editing?.name).join(', ')]) }}
              </span>
            </li>
          </ul>
          <p class="text-p-xs text-ink-gray-5">
            {{ __('A territory can be assigned to several users. A user sees the territories assigned here and everything beneath them; with none assigned they see no clients or leads.') }}
          </p>
        </div>
      </template>
      <template #actions>
        <Button variant="solid" class="w-full" :loading="saving" :label="__('Save')" @click="save" />
      </template>
    </Dialog>
  </div>
</template>

<script setup>
import EmptyState from '@/components/ListViews/EmptyState.vue'
import {
  Avatar,
  Badge,
  Button,
  Checkbox,
  Dialog,
  TextInput,
  Select,
  createResource,
  call,
  toast,
} from 'frappe-ui'
import { sessionStore } from '@/stores/session'
import { ref, computed, onMounted } from 'vue'

// Roles are edited in Frappe's own User form; territories are edited here via
// tender_crm.api.crm_users.set_user_territories. The list comes from tender_crm's own endpoint because crm's
// get_users only knows the Sales roles (see tender_crm/api/crm_users.py).
const crmUsers = createResource({
  url: 'tender_crm.api.crm_users.get_crm_users',
  auto: true,
  cache: 'tsi-crm-users-roster',
})

const searchRef = ref(null)
const search = ref('')
const currentRole = ref('All')

const roleLabels = {
  'System Manager': __('Admin'),
  'CRM Manager': __('CRM Manager'),
  'CRM User': __('CRM User'),
  'TSI CRM Global Access': __('Global Access'),
}

const roleFilterOptions = [
  { label: __('All'), value: 'All' },
  ...Object.entries(roleLabels).map(([value, label]) => ({ label, value })),
]

const usersList = computed(() => {
  const q = search.value.toLowerCase()
  return (crmUsers.data || [])
    .filter(
      (user) =>
        user.name?.toLowerCase().includes(q) ||
        user.full_name?.toLowerCase().includes(q),
    )
    .filter(
      (user) =>
        currentRole.value === 'All' || user.roles.includes(currentRole.value),
    )
})

// --- Territory editor -------------------------------------------------------
// Only CRM Manager / System Manager may write; the server enforces it too, the
// button is hidden for everyone else so it is not a dead end.
const { user: sessionUser } = sessionStore()
const canEdit = computed(() => {
  if (sessionUser === 'Administrator') return true
  const me = (crmUsers.data || []).find((u) => u.name === sessionUser)
  return !!me?.roles.some((r) => r === 'System Manager' || r === 'CRM Manager')
})

const territories = createResource({
  url: 'tender_crm.api.crm_users.get_assignable_territories',
})

const showEditor = ref(false)
const editing = ref(null)
const selected = ref(new Set())
const terrSearch = ref('')
const saving = ref(false)

const visibleTerritories = computed(() => {
  const q = terrSearch.value.toLowerCase()
  return (territories.data || []).filter((t) => t.name.toLowerCase().includes(q))
})

function openEditor(user) {
  editing.value = user
  selected.value = new Set(user.territories)
  terrSearch.value = ''
  territories.fetch()
  showEditor.value = true
}

function toggle(name, on) {
  const next = new Set(selected.value)
  on ? next.add(name) : next.delete(name)
  selected.value = next
}

function selectAll() {
  selected.value = new Set((territories.data || []).map((t) => t.name))
}

async function save() {
  saving.value = true
  try {
    await call('tender_crm.api.crm_users.set_user_territories', {
      user: editing.value.name,
      territories: [...selected.value],
    })
    toast.success(__('Territories updated'))
    showEditor.value = false
    crmUsers.reload()
  } catch (e) {
    toast.error(e?.messages?.[0] || e?.message || __('Could not save territories'))
  } finally {
    saving.value = false
  }
}

onMounted(() => {
  if (searchRef.value) {
    searchRef.value.el.focus()
  }
})
</script>
