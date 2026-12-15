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
              'Users with CRM access, their roles and territories. Roles are managed in the Frappe User form and territories on CRM Territory; this page only shows them.',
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
        class="flex justify-end gap-6 px-2 pb-1 text-p-sm text-ink-gray-5"
      >
        <span class="w-64 text-right">{{ __('Territories') }}</span>
        <span class="w-56 text-right">{{ __('Roles') }}</span>
      </div>
      <ul class="divide-y divide-outline-elevation-2 overflow-y-auto px-2">
        <template v-for="user in usersList" :key="user.name">
          <li class="flex items-center justify-between py-2">
            <div class="flex items-center">
              <Avatar
                :image="user.user_image"
                :label="user.full_name"
                size="xl"
              />
              <div class="flex flex-col ml-3">
                <div class="flex items-center text-p-base text-ink-gray-8">
                  {{ user.full_name }}
                </div>
                <div class="text-p-sm text-ink-gray-5">
                  {{ user.name }}
                </div>
              </div>
            </div>
            <div class="flex items-center gap-6">
              <div class="w-64 text-p-sm text-ink-gray-6 text-right">
                <span v-if="user.all_territories">{{ __('All territories') }}</span>
                <span v-else-if="user.territories.length">
                  {{ user.territories.join(', ') }}
                </span>
                <span v-else class="text-ink-gray-4">{{ __('No territory') }}</span>
              </div>
              <div class="flex w-56 flex-wrap justify-end gap-1">
                <Badge
                  v-for="role in user.roles"
                  :key="role"
                  :label="roleLabels[role] || role"
                  variant="subtle"
                />
              </div>
            </div>
          </li>
        </template>
      </ul>
    </div>
  </div>
</template>

<script setup>
import EmptyState from '@/components/ListViews/EmptyState.vue'
import { Avatar, Badge, TextInput, Select, createResource } from 'frappe-ui'
import { ref, computed, onMounted } from 'vue'

// Read-only: roles and territories are edited in Frappe's own User form and on
// CRM Territory. The list comes from tender_crm's own endpoint because crm's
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

onMounted(() => {
  if (searchRef.value) {
    searchRef.value.el.focus()
  }
})
</script>
