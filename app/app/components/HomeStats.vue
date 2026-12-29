<script setup lang="ts">
// The headline numbers of the home page, which a computer shows in the sentence's column and a phone below the tools (GH-4876): the
// page holds it in both places and shows one.
defineProps<{
  /** A value that has not come is null, and the tile holds its place while `loading`, and is a dash after */
  stats: Array<{ key: string, value: string | null, label: string }>
  loading: boolean
}>()
</script>

<template>
  <dl class="home-stats">
    <div v-for="stat in stats" :key="stat.key" class="home-stat">
      <dt class="text-sm text-muted">
        {{ stat.label }}
      </dt>
      <!-- the numbers of providers and parameters are the backend's: its place is held until it has answered,
           and it is a dash where the request failed -->
      <dd class="stat-value">
        <span v-if="stat.value === null && loading" class="inline-block h-8 w-12 rounded-md bg-elevated animate-pulse align-middle" aria-hidden="true" />
        <template v-else>
          {{ stat.value ?? '–' }}
        </template>
      </dd>
    </div>
  </dl>
</template>
