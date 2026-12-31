<script setup lang="ts">
// What the backend says an answer is missing (`metadata.warnings`, GH-4908): how many, the first of them, and the rest to unfold, as a whole-dataset interpolation
// carries one for each parameter it could not estimate. Worded for the reader by their codes (GH-5066), see `utils/response-warning.ts`.
import type { ResponseWarning } from '#shared/types/api'
import type { DetailStation } from '~/utils/value-details'
import { stationWords, useWarningLines } from '~/composables/useWarningLines'

const props = defineProps<{
  warnings: ResponseWarning[]
  /** The page the words are for: the Explorer's (the default) add hints that name its controls */
  page?: 'explorer' | 'query'
  /** The request the answer is of, as the hints and the station names need it */
  request?: { query: Record<string, unknown>, stations: DetailStation[] }
}>()

const FIRST = 2
const { t } = useI18n()
const listId = useId()
const open = ref(false)
watch(() => props.warnings, () => {
  open.value = false
})
const linesOf = useWarningLines()
const { parameterLabel, resolutionLabel, datasetLabel } = useParameterLabel()
const { settings: appSettings } = useSettings()

// a parameter or a dataset as the chart names one (`resolution / dataset / parameter`, or the path the API takes with plain-language labels off)
function subject(path: string) {
  const [resolution, dataset, parameter] = path.split('/')
  const labels = [resolutionLabel(resolution), datasetLabel(dataset), ...(parameter ? [parameterLabel(parameter)] : [])]
  return appSettings.value.friendlyLabels ? labels.join(' / ') : path
}

const lines = computed(() => linesOf(props.warnings, {
  page: props.page ?? 'explorer',
  unwindowed: !!props.request && !props.request.query.timestamp,
  wide: props.request?.query.shape === 'wide',
  subject,
  station: stationWords(new Map(props.request?.stations.map(station => [station.id, station.name]))),
}))
const shown = computed(() => open.value ? lines.value : lines.value.slice(0, FIRST))
</script>

<template>
  <div class="rounded-lg border border-amber-500/60 bg-amber-50 p-3 text-sm dark:bg-amber-950/30" data-testid="response-warnings">
    <p class="flex items-center gap-2 font-medium">
      <UIcon name="i-ph-warning" class="size-4 shrink-0 text-amber-700 dark:text-amber-400" aria-hidden="true" />
      {{ t('dataViewer.warningsTitle', { count: lines.length }, lines.length) }}
    </p>
    <ul :id="listId" class="mt-1 list-disc space-y-1 ps-5 [overflow-wrap:anywhere]">
      <li v-for="(line, index) in shown" :key="index">
        <span :lang="line.lang">{{ line.text }}</span>
      </li>
    </ul>
    <UButton
      v-if="lines.length > FIRST"
      :label="open ? t('dataViewer.warningsShowFewer') : t('dataViewer.warningsShowAll', { count: lines.length })"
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
