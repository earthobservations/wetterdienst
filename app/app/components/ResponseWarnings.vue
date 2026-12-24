<script setup lang="ts">
// What the backend says an answer is missing (`metadata.warnings`, GH-4908): how many, the first of them, and the rest to unfold, as a whole-dataset interpolation
// carries one for each parameter it could not estimate. The messages are the backend's and English.
import type { ResponseWarning } from '#shared/types/api'

const props = defineProps<{ warnings: ResponseWarning[] }>()

const FIRST = 2
const { t } = useI18n()
const listId = useId()
const open = ref(false)
watch(() => props.warnings, () => {
  open.value = false
})
const shown = computed(() => open.value ? props.warnings : props.warnings.slice(0, FIRST))
</script>

<template>
  <div class="rounded-lg border border-amber-500/60 bg-amber-50 p-3 text-sm dark:bg-amber-950/30" data-testid="response-warnings">
    <p class="flex items-center gap-2 font-medium">
      <UIcon name="i-ph-warning" class="size-4 shrink-0 text-amber-700 dark:text-amber-400" aria-hidden="true" />
      {{ t('dataViewer.warningsTitle', { count: warnings.length }, warnings.length) }}
    </p>
    <ul :id="listId" class="mt-1 list-disc space-y-1 ps-5 [overflow-wrap:anywhere]">
      <li v-for="(warning, index) in shown" :key="index">
        <span lang="en">{{ warning.message }}</span>
      </li>
    </ul>
    <UButton
      v-if="warnings.length > FIRST"
      :label="open ? t('dataViewer.warningsShowFewer') : t('dataViewer.warningsShowAll', { count: warnings.length })"
      :trailing-icon="open ? 'i-ph-caret-up' : 'i-ph-caret-down'"
      :aria-expanded="open"
      :aria-controls="listId"
      variant="ghost"
      color="neutral"
      size="xs"
      class="mt-1"
      @click="open = !open"
    />
  </div>
</template>
