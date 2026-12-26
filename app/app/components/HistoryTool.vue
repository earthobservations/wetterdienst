<script setup lang="ts">
import type { StationSelectionState } from '~/types/station-selection-state.type'
import type { DataRequest } from '~/utils/data-request'
import { computed, ref, shallowRef } from 'vue'
import ParameterSelection from '~/components/ParameterSelection.vue'
import StationSelection from '~/components/StationSelection.vue'
import { describeFetchError } from '~/utils/api-error'
import { formatDate } from '~/utils/format'
import { historyRequestQuery } from '~/utils/history-request'
import { TOUR_FETCH_SCOPE } from '~/utils/tour-scope'

// The tour's own copy of the tool (GH-5035): it starts from the example in place of the address, writes no address, and asks for its lists under keys of its
// own, so that the reader's tool beside it keeps what it holds
const props = defineProps<{
  /** The query of the example the tour shows, as a shared link has it */
  example?: Record<string, string>
  /** What the lists of this copy are asked for under */
  fetchScope?: string
}>()
const emit = defineEmits<{
  /** Whether there is a result where the empty area was */
  selection: [chosen: boolean]
  /** The reader presses "Show me how" */
  tour: []
}>()
provide(TOUR_FETCH_SCOPE, props.fetchScope)

const { t } = useI18n()

const route = useRoute()
const router = useRouter()
// the copy is made anew for another example, so this is read once
const initialQuery: Record<string, any> = props.example ?? route.query

// Parameter selection state — driven by ParameterSelection component
const paramSel = ref({
  provider: initialQuery.provider?.toString() ?? 'dwd',
  network: initialQuery.network?.toString() ?? 'observation',
  resolution: initialQuery.resolution?.toString() ?? '',
  dataset: initialQuery.dataset?.toString() ?? '',
  parameters: [] as string[],
})

const provider = computed(() => paramSel.value.provider ?? '')
const network = computed(() => paramSel.value.network ?? '')
const resolution = computed(() => paramSel.value.resolution ?? '')
const dataset = computed(() => paramSel.value.dataset ?? '')

const stationSelectionState = ref<StationSelectionState>({
  mode: 'station',
  selection: {
    stations: [],
  },
  interpolation: {
    source: 'station',
  },
  dateRange: {},
})

const availableSections = ['name', 'parameter', 'device', 'geography', 'missing_data']
const selectedSections = ref<Array<string>>(
  initialQuery.sections ? initialQuery.sections.toString().split(',').filter(Boolean) : [],
)

const initialStationIds = ref<string[]>(
  initialQuery.stations ? initialQuery.stations.toString().split(',').filter(Boolean) : [],
)

// Reset stations when resolution or dataset changes via ParameterSelection
// (the stations of the link go with them: a picker mounted again must not restore them, GH-4773)
// A first choice is not a change: a link without a resolution or a dataset keeps its stations until one is chosen (GH-4909)
function forgetStations(_: string, before: string) {
  if (!before)
    return
  stationSelectionState.value.selection.stations = []
  initialStationIds.value = []
}
watch(resolution, forgetStations)
watch(dataset, forgetStations)

// Compute parameters string from selection
const parametersString = computed(() => {
  if (!resolution.value || !dataset.value) {
    return undefined
  }
  return `${resolution.value}/${dataset.value}`
})

// Compute station IDs from selection
const stationIds = computed(() => {
  const stations = stationSelectionState.value.selection?.stations || []
  return stations.map(s => s.station_id).join(',')
})

// Serialize current state to URL query params
function historyToQuery(): Record<string, string> {
  const q: Record<string, string> = {}
  if (provider.value)
    q.provider = provider.value
  if (network.value)
    q.network = network.value
  if (resolution.value)
    q.resolution = resolution.value
  if (dataset.value)
    q.dataset = dataset.value
  // the link's stations are written as they came until the picker has restored them (GH-4790)
  if (stationIds.value)
    q.stations = stationIds.value
  else if (initialStationIds.value.length)
    q.stations = initialStationIds.value.join(',')
  if (selectedSections.value.length)
    q.sections = selectedSections.value.join(',')
  return q
}

// Sync state → URL (replace so browser back/forward stack stays clean)
watch(
  [paramSel, () => stationIds.value, selectedSections, initialStationIds],
  // A rejected navigation (e.g. superseded by a subsequent replace() before
  // this one resolves) would otherwise be an unhandled promise rejection.
  () => props.example ? undefined : router.replace({ query: historyToQuery() }).catch(() => {}),
  { deep: true },
)

// The name a section's records give the station now: that of the record still open (no `valid_to`), or
// else of the one that ended last, of those the one begun last; none where that record has none. A
// section's records aren't in date order: the parameter and device sections list theirs per parameter
// or device, and an answer can join the records of two archives.
function currentStationName(
  records: Array<{ station_name: string | null, valid_from: string, valid_to: string | null }> = [],
): string | null {
  const ended = (record: { valid_to: string | null }) =>
    record.valid_to === null ? Number.POSITIVE_INFINITY : Date.parse(record.valid_to)
  // two open records end alike, where Infinity - Infinity is NaN: their start decides
  const current = [...records]
    .sort((a, b) => (ended(a) - ended(b)) || (Date.parse(a.valid_from) - Date.parse(b.valid_from)))
    .at(-1)
  return current?.station_name || null
}

// The station's name now, from its name history, or else from the other sections' records
function getStationName(history: StationHistory): string | null {
  return currentStationName(history.name?.station)
    ?? currentStationName(history.parameter)
    ?? currentStationName(history.device)
    ?? currentStationName(history.geography)
    ?? currentStationName(history.missing_data?.summary)
    ?? currentStationName(history.missing_data?.periods)
}

const parameterSelection = computed(() => ({
  provider: provider.value,
  network: network.value,
  resolution: resolution.value as Resolution,
  dataset: dataset.value,
  parameters: ['_all'],
}))

// The request the selection makes, new each call: what Fetch sends, and what holdsSelection compares with.
// Sections are sorted, so the order they were picked in doesn't make a request of its own.
function historyQuery() {
  return historyRequestQuery({
    provider: provider.value,
    network: network.value,
    parameters: parametersString.value,
    stations: stationIds.value,
    sections: selectedSections.value,
  })
}
const selectedQuery = computed(historyQuery)
type Stations = StationSelectionState['selection']['stations']
// what Show sent last: the request, and the stations it was sent for
const sent = shallowRef<{ query: ReturnType<typeof historyQuery>, stations: Stations } | null>(null)

// One key for the page's histories, whatever the request. Keyed by its query instead, as useFetch is by
// default, the fetch moved to another entry whenever the query changed: that aborted a fetch under way,
// left `status` idle, and left an entry behind for the rest of the session.
const { data, pending, status, refresh, clear: clearHistories, error } = useFetch('/api/history', {
  key: `${useId()}-history`,
  lazy: true,
  immediate: false,
  // fetched by Show alone, not whenever the selection changes
  watch: false,
  ...API_FETCH,
  query: computed(() => sent.value?.query ?? {}),
  // the answer carries the stations it was fetched for: the overview lists them, not the live selection,
  // which may have moved on since. Only the last Show's fetch answers, one Show superseded is cancelled.
  transform: (answer: HistoryResponse) => ({ ...answer, stations: sent.value?.stations ?? [] }),
  default: () => ({ histories: [], stations: [] }),
})

// Whether an answer came and has not been cleared. Nuxt's `status` is 'pending' again as the next Show goes out, so
// an answer that found no histories would lose its card then; this flag keeps it. A failed fetch and Reset end it.
const answered = ref(false)
watch(status, (now) => {
  if (now === 'success')
    answered.value = true
  else if (now === 'error' || now === 'idle')
    answered.value = false
})

// whether there is anything to put in the result card: an answer, one under way (the spinner is in the card, as
// Stripes' is), or histories still shown; a failed first fetch has its error in the form's card, and the placeholder
const hasResult = computed(() => answered.value || status.value === 'pending' || (data.value?.histories?.length ?? 0) > 0)

// the last fetch's error, gone once Show or Reset is pressed: a new fetch keeps `error` until it answers
const fetchErrorMessage = computed(() =>
  status.value === 'error' && error.value ? describeFetchError(error.value) : null)

// Nothing new to fetch where the selection is what Fetch sent last, still under way or answered. A fetch
// that failed, or one Clear cleared, holds nothing, so Fetch is offered again for the same selection.
const holdsSelection = computed(() =>
  (status.value === 'pending' || status.value === 'success')
  && sent.value !== null
  && JSON.stringify(sent.value.query) === JSON.stringify(selectedQuery.value))

const canFetch = computed(() => Boolean(resolution.value && dataset.value && stationIds.value) && !holdsSelection.value)

function run() {
  if (!canFetch.value) {
    return
  }
  sent.value = { query: historyQuery(), stations: [...stationSelectionState.value.selection.stations] }
  refresh()
}

// "Get this data" (GH-4801): what Show sent last. The histories on screen are the answer to it once it has answered: until then the button is off, since the card keeps the
// histories of the request before while the next is on its way
const dataRequest = computed<DataRequest | null>(() => sent.value ? { operation: 'history', query: sent.value.query } : null)
const dataRequestStations = computed(() => sent.value?.stations.map(station => ({ id: station.station_id, name: station.name ?? null })) ?? [])

function clear() {
  // aborts a fetch under way, and empties the results
  answered.value = false
  clearHistories()
}

watch(hasResult, chosen => emit('selection', chosen), { immediate: true })

// which sections of which station are open
const opened = reactive<Record<string, boolean>>({})
// The tour's copy opens and closes a section at once: the tour scrolls to a section as soon as it is there, and one that
// still grows, or one above that still closes, would leave the page elsewhere
const sectionUi = props.example ? { content: 'data-[state=open]:animate-none data-[state=closed]:animate-none' } : undefined
const stationSelectionRef = ref<InstanceType<typeof StationSelection> | null>(null)

function refetch() {
  clear()
  run()
}

// what the tour waits for, step by step, and what it does (GH-5035)
defineExpose({
  tourStatus: computed(() => {
    const first = data.value?.histories?.[0]
    return {
      placeReady: stationSelectionState.value.selection.stations.length > 0,
      placeFailed: stationSelectionRef.value?.failed ?? false,
      answered: answered.value && !pending.value,
      pending: pending.value,
      sections: [
        ...(first?.geography?.length ? ['geography' as const] : []),
        ...(first?.device?.length ? ['device' as const] : []),
        ...(first?.missing_data?.summary?.length || first?.missing_data?.periods?.length ? ['missing_data' as const] : []),
      ],
      fetchFailure: fetchErrorMessage.value,
    }
  }),
  fetchHistory: run,
  refetchHistory: refetch,
  openSection: (section: string) => {
    for (const key of Object.keys(opened))
      opened[key] = false
    opened[`${data.value.histories[0]!.station_id}-${section}`] = true
  },
  tourRetry: () => {
    if (!pending.value && !fetchErrorMessage.value)
      return false
    refetch()
    return true
  },
})
</script>

<template>
  <div class="page-body">
    <ToolWorkbench>
      <template #setup>
        <ParameterSelection v-model="paramSel" :show-parameters="false" restrict-provider="dwd" restrict-network="observation" />

        <UCard data-tour="history-station">
          <template #header>
            <div class="flex items-center gap-2">
              <UIcon name="i-ph-map-pin" class="text-primary-600 dark:text-primary-500 shrink-0" />
              <h2 class="text-lg font-bold">
                {{ t('cardTitle.station') }}
              </h2>
            </div>
          </template>
          <div v-if="resolution && dataset">
            <StationSelection
              ref="stationSelectionRef"
              v-model="stationSelectionState.selection"
              v-model:initial-station-ids="initialStationIds"
              :parameter-selection="parameterSelection"
              :multiple="true"
              tool="history"
            />
          </div>
          <div v-else class="text-sm text-gray-500 dark:text-gray-400">
            {{ t('history.selectFirst') }}
          </div>
        </UCard>

        <UCard>
          <template #header>
            <div class="flex items-center gap-2">
              <UIcon name="i-ph-funnel" class="text-primary-600 dark:text-primary-500 shrink-0" />
              <h2 class="text-lg font-bold">
                {{ t('history.sectionsTitle') }}
              </h2>
            </div>
          </template>
          <div class="space-y-4">
            <USelectMenu
              v-model="selectedSections"
              :items="availableSections"
              multiple
              :placeholder="t('history.selectSections')"
              class="w-full"
            />
            <div class="flex flex-col sm:flex-row gap-2">
              <UButton :label="t('common.fetch')" icon="i-ph-play" color="primary" :disabled="!canFetch" class="w-full" data-tour="history-show" @click="run" />
              <UButton :label="t('common.clear')" icon="i-ph-x" variant="outline" class="w-full" @click="clear" />
            </div>
            <div v-if="pending" class="flex items-center gap-2 text-sm text-gray-600 dark:text-gray-400">
              <UIcon name="i-ph-circle-notch" class="animate-spin shrink-0" />
              {{ t('common.loading') }}
            </div>
            <div v-if="fetchErrorMessage" class="flex items-center gap-2 text-sm text-red-600 dark:text-red-400">
              <UIcon name="i-ph-warning-circle" class="shrink-0" />
              {{ t('history.error') }}{{ t('common.colon') }} {{ fetchErrorMessage }}
            </div>
          </div>
        </UCard>
      </template>
      <template #result>
        <!-- the card is for what there is to put in it; before a query the placeholder every tool shows (GH-3850) -->
        <ToolPlaceholder v-if="!hasResult" tool="history">
          <TourStartButton v-if="!example" place="empty" @press="emit('tour')" />
        </ToolPlaceholder>
        <UCard v-else>
          <template #header>
            <div class="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
              <div class="flex items-center gap-2">
                <UIcon name="i-ph-table" class="text-primary-600 dark:text-primary-500 shrink-0" />
                <h2 class="text-lg font-bold">
                  {{ t('history.resultsTitle') }}
                </h2>
              </div>
              <!-- the request the histories on screen answer (GH-4801) -->
              <GetDataButton v-if="data.histories?.length && dataRequest" :request="dataRequest" :stations="dataRequestStations" :disabled="pending" />
            </div>
          </template>

          <div>
            <div v-if="pending && !data.histories?.length" class="flex items-center justify-center gap-2 py-8 text-gray-600 dark:text-gray-400">
              <UIcon name="i-ph-circle-notch" class="animate-spin shrink-0" />
              {{ t('common.loading') }}
            </div>
            <div v-else-if="data.histories && data.histories.length === 0" class="text-sm text-gray-600 dark:text-gray-400">
              {{ t('history.noneFound') }}
            </div>
            <div v-else class="space-y-6">
              <!-- Selected Stations Overview -->
              <div v-if="data.stations?.length > 0">
                <h3 class="text-base font-bold mb-3">
                  {{ t('history.selectedStations') }}
                </h3>
                <div class="overflow-x-auto">
                  <table class="min-w-full divide-y divide-gray-200 dark:divide-gray-700">
                    <thead class="bg-gray-50 dark:bg-gray-800">
                      <tr>
                        <th class="px-4 py-2 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase">
                          {{ t('history.colStationId') }}
                        </th>
                        <th class="px-4 py-2 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase">
                          {{ t('history.colName') }}
                        </th>
                        <th class="px-4 py-2 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase">
                          {{ t('history.colLatitude') }}
                        </th>
                        <th class="px-4 py-2 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase">
                          {{ t('history.colLongitude') }}
                        </th>
                        <th class="px-4 py-2 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase">
                          {{ t('history.colElevationM') }}
                        </th>
                        <th class="px-4 py-2 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase">
                          {{ t('history.colRegion') }}
                        </th>
                      </tr>
                    </thead>
                    <tbody class="bg-white dark:bg-gray-900 divide-y divide-gray-200 dark:divide-gray-700">
                      <tr v-for="station in data.stations" :key="station.station_id">
                        <td class="px-4 py-2 text-sm font-medium">
                          {{ station.station_id }}
                        </td>
                        <td class="px-4 py-2 text-sm">
                          {{ station.name || '-' }}
                        </td>
                        <!-- a position keeps its point in every language: it is copied into a map or a query (GH-2971) -->
                        <td class="px-4 py-2 text-sm">
                          {{ station.latitude != null ? station.latitude.toFixed(4) : '-' }}
                        </td>
                        <td class="px-4 py-2 text-sm">
                          {{ station.longitude != null ? station.longitude.toFixed(4) : '-' }}
                        </td>
                        <td class="px-4 py-2 text-sm">
                          {{ station.elevation != null ? station.elevation.toFixed(1) : '-' }}
                        </td>
                        <td class="px-4 py-2 text-sm">
                          {{ station.region || '-' }}
                        </td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>

              <!-- History Data by Station -->
              <div v-if="data.histories && data.histories.length > 0">
                <h3 class="text-base font-bold mb-3">
                  {{ t('history.stationHistoryTitle') }}
                </h3>
                <div class="space-y-4">
                  <div v-for="(history, idx) in data.histories" :key="idx">
                    <UCard>
                      <!-- Station Info Card Header displays basic station info -->
                      <template #header>
                        <div class="flex items-center gap-2 flex-wrap">
                          <UIcon name="i-ph-map-pin" class="text-primary-600 dark:text-primary-500 shrink-0" />
                          <h3 class="text-lg font-bold">
                            {{ t('history.stationIdPrefix') }}{{ t('common.colon') }} {{ history.station_id }}
                            <span
                              v-if="getStationName(history)"
                              class="text-sm text-gray-600 dark:text-gray-400 font-normal ml-2"
                            >
                              {{ getStationName(history) }}
                            </span>
                          </h3>
                        </div>
                      </template>

                      <!-- Name History -->
                      <div
                        v-if="history.name && (history.name.station?.length || history.name.operator?.length)"
                        class="mb-6"
                      >
                        <UCollapsible>
                          <UButton
                            :label="t('history.nameHistory')"
                            variant="ghost"
                            trailing-icon="i-ph-caret-down"
                            block
                            class="mb-2"
                          />
                          <template #content>
                            <!-- Station Name History -->
                            <div v-if="history.name.station?.length" class="mb-4">
                              <h4 class="text-sm font-bold mb-2 text-gray-700 dark:text-gray-300">
                                {{ t('history.stationNames') }}
                              </h4>
                              <div class="overflow-x-auto">
                                <table class="min-w-full divide-y divide-gray-200 dark:divide-gray-700">
                                  <thead class="bg-gray-50 dark:bg-gray-800">
                                    <tr>
                                      <th class="px-4 py-2 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase">
                                        {{ t('history.colStartDate') }}
                                      </th>
                                      <th class="px-4 py-2 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase">
                                        {{ t('history.colEndDate') }}
                                      </th>
                                      <th class="px-4 py-2 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase">
                                        {{ t('history.rowStationName') }}
                                      </th>
                                    </tr>
                                  </thead>
                                  <tbody class="bg-white dark:bg-gray-900 divide-y divide-gray-200 dark:divide-gray-700">
                                    <tr v-for="(entry, i) in history.name.station" :key="i">
                                      <td class="px-4 py-2 text-sm">
                                        {{ entry.valid_from ? formatDate(entry.valid_from) : '-' }}
                                      </td>
                                      <td class="px-4 py-2 text-sm">
                                        {{ entry.valid_to ? formatDate(entry.valid_to) : '-' }}
                                      </td>
                                      <td class="px-4 py-2 text-sm">
                                        {{ entry.station_name || '-' }}
                                      </td>
                                    </tr>
                                  </tbody>
                                </table>
                              </div>
                            </div>

                            <!-- Operator Name History -->
                            <div v-if="history.name.operator?.length">
                              <h4 class="text-sm font-bold mb-2 text-gray-700 dark:text-gray-300">
                                {{ t('history.operatorNames') }}
                              </h4>
                              <div class="overflow-x-auto">
                                <table class="min-w-full divide-y divide-gray-200 dark:divide-gray-700">
                                  <thead class="bg-gray-50 dark:bg-gray-800">
                                    <tr>
                                      <th class="px-4 py-2 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase">
                                        {{ t('history.colStartDate') }}
                                      </th>
                                      <th class="px-4 py-2 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase">
                                        {{ t('history.colEndDate') }}
                                      </th>
                                      <th class="px-4 py-2 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase">
                                        {{ t('history.colOperatorName') }}
                                      </th>
                                    </tr>
                                  </thead>
                                  <tbody class="bg-white dark:bg-gray-900 divide-y divide-gray-200 dark:divide-gray-700">
                                    <tr v-for="(entry, i) in history.name.operator" :key="i">
                                      <td class="px-4 py-2 text-sm">
                                        {{ entry.valid_from ? formatDate(entry.valid_from) : '-' }}
                                      </td>
                                      <td class="px-4 py-2 text-sm">
                                        {{ entry.valid_to ? formatDate(entry.valid_to) : '-' }}
                                      </td>
                                      <td class="px-4 py-2 text-sm">
                                        {{ entry.operator_name || '-' }}
                                      </td>
                                    </tr>
                                  </tbody>
                                </table>
                              </div>
                            </div>
                          </template>
                        </UCollapsible>
                      </div>

                      <!-- Parameter History -->
                      <div v-if="history.parameter?.length" class="mb-6">
                        <UCollapsible>
                          <UButton
                            :label="t('history.parameterHistory')"
                            variant="ghost"
                            trailing-icon="i-ph-caret-down"
                            block
                            class="mb-2"
                          />
                          <template #content>
                            <div class="overflow-x-auto">
                              <table class="min-w-full divide-y divide-gray-200 dark:divide-gray-700">
                                <thead class="bg-gray-50 dark:bg-gray-800">
                                  <tr>
                                    <th class="px-4 py-2 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase">
                                      {{ t('history.colStartDate') }}
                                    </th>
                                    <th class="px-4 py-2 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase">
                                      {{ t('history.colEndDate') }}
                                    </th>
                                    <th class="px-4 py-2 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase">
                                      {{ t('history.colParameter') }}
                                    </th>
                                    <th class="px-4 py-2 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase">
                                      {{ t('history.colDescription') }}
                                    </th>
                                    <th class="px-4 py-2 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase">
                                      {{ t('history.colUnit') }}
                                    </th>
                                  </tr>
                                </thead>
                                <tbody class="bg-white dark:bg-gray-900 divide-y divide-gray-200 dark:divide-gray-700">
                                  <tr v-for="(entry, i) in history.parameter" :key="i">
                                    <td class="px-4 py-2 text-sm">
                                      {{ entry.valid_from ? formatDate(entry.valid_from) : '-' }}
                                    </td>
                                    <td class="px-4 py-2 text-sm">
                                      {{ entry.valid_to ? formatDate(entry.valid_to) : '-' }}
                                    </td>
                                    <td class="px-4 py-2 text-sm">
                                      {{ entry.parameter || '-' }}
                                    </td>
                                    <td class="px-4 py-2 text-sm">
                                      {{ entry.description || '-' }}
                                    </td>
                                    <td class="px-4 py-2 text-sm">
                                      {{ entry.unit || '-' }}
                                    </td>
                                  </tr>
                                </tbody>
                              </table>
                            </div>
                          </template>
                        </UCollapsible>
                      </div>

                      <!-- Device History -->
                      <div v-if="history.device?.length" class="mb-6">
                        <UCollapsible
                          v-model:open="opened[`${history.station_id}-device`]"
                          :ui="sectionUi"
                          :data-tour="idx === 0 ? 'history-device' : undefined"
                        >
                          <UButton
                            :label="t('history.deviceHistory')"
                            variant="ghost"
                            trailing-icon="i-ph-caret-down"
                            block
                            class="mb-2"
                          />
                          <template #content>
                            <div class="overflow-x-auto">
                              <table class="min-w-full divide-y divide-gray-200 dark:divide-gray-700">
                                <thead class="bg-gray-50 dark:bg-gray-800">
                                  <tr>
                                    <th class="px-4 py-2 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase">
                                      {{ t('history.colStartDate') }}
                                    </th>
                                    <th class="px-4 py-2 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase">
                                      {{ t('history.colEndDate') }}
                                    </th>
                                    <th class="px-4 py-2 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase">
                                      {{ t('history.colDeviceType') }}
                                    </th>
                                    <th class="px-4 py-2 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase">
                                      {{ t('history.colDeviceHeight') }}
                                    </th>
                                    <th class="px-4 py-2 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase">
                                      {{ t('history.colMethod') }}
                                    </th>
                                  </tr>
                                </thead>
                                <tbody class="bg-white dark:bg-gray-900 divide-y divide-gray-200 dark:divide-gray-700">
                                  <tr v-for="(entry, i) in history.device" :key="i">
                                    <td class="px-4 py-2 text-sm">
                                      {{ entry.valid_from ? formatDate(entry.valid_from) : '-' }}
                                    </td>
                                    <td class="px-4 py-2 text-sm">
                                      {{ entry.valid_to ? formatDate(entry.valid_to) : '-' }}
                                    </td>
                                    <td class="px-4 py-2 text-sm">
                                      {{ entry.device_type || '-' }}
                                    </td>
                                    <td class="px-4 py-2 text-sm">
                                      {{ entry.device_height ?? '-' }}
                                    </td>
                                    <td class="px-4 py-2 text-sm">
                                      {{ entry.method || '-' }}
                                    </td>
                                  </tr>
                                </tbody>
                              </table>
                            </div>
                          </template>
                        </UCollapsible>
                      </div>

                      <!-- Geography History -->
                      <div v-if="history.geography?.length" class="mb-6">
                        <UCollapsible
                          v-model:open="opened[`${history.station_id}-geography`]"
                          :ui="sectionUi"
                          :data-tour="idx === 0 ? 'history-geography' : undefined"
                        >
                          <UButton
                            :label="t('history.geographyHistory')"
                            variant="ghost"
                            trailing-icon="i-ph-caret-down"
                            block
                            class="mb-2"
                          />
                          <template #content>
                            <div class="overflow-x-auto">
                              <table class="min-w-full divide-y divide-gray-200 dark:divide-gray-700">
                                <thead class="bg-gray-50 dark:bg-gray-800">
                                  <tr>
                                    <th class="px-4 py-2 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase">
                                      {{ t('history.colStartDate') }}
                                    </th>
                                    <th class="px-4 py-2 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase">
                                      {{ t('history.colEndDate') }}
                                    </th>
                                    <th class="px-4 py-2 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase">
                                      {{ t('history.colLatitude') }}
                                    </th>
                                    <th class="px-4 py-2 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase">
                                      {{ t('history.colLongitude') }}
                                    </th>
                                    <th class="px-4 py-2 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase">
                                      {{ t('history.rowStationElevation') }}
                                    </th>
                                  </tr>
                                </thead>
                                <tbody class="bg-white dark:bg-gray-900 divide-y divide-gray-200 dark:divide-gray-700">
                                  <tr v-for="(entry, i) in history.geography" :key="i">
                                    <td class="px-4 py-2 text-sm">
                                      {{ entry.valid_from ? formatDate(entry.valid_from) : '-' }}
                                    </td>
                                    <td class="px-4 py-2 text-sm">
                                      {{ entry.valid_to ? formatDate(entry.valid_to) : '-' }}
                                    </td>
                                    <td class="px-4 py-2 text-sm">
                                      {{ entry.latitude ?? '-' }}
                                    </td>
                                    <td class="px-4 py-2 text-sm">
                                      {{ entry.longitude ?? '-' }}
                                    </td>
                                    <td class="px-4 py-2 text-sm">
                                      {{ entry.station_elevation ?? '-' }}
                                    </td>
                                  </tr>
                                </tbody>
                              </table>
                            </div>
                          </template>
                        </UCollapsible>
                      </div>

                      <!-- Missing Data History -->
                      <div
                        v-if="history.missing_data && (history.missing_data.summary?.length || history.missing_data.periods?.length)"
                      >
                        <UCollapsible
                          v-model:open="opened[`${history.station_id}-missing_data`]"
                          :ui="sectionUi"
                          :data-tour="idx === 0 ? 'history-missing_data' : undefined"
                        >
                          <UButton
                            :label="t('history.missingDataHistory')"
                            variant="ghost"
                            trailing-icon="i-ph-caret-down"
                            block
                            class="mb-2"
                          />
                          <template #content>
                            <!-- Summary -->
                            <div v-if="history.missing_data.summary?.length" class="mb-4">
                              <h4 class="text-sm font-bold mb-2 text-gray-700 dark:text-gray-300">
                                {{ t('history.summary') }}
                              </h4>
                              <div class="overflow-x-auto">
                                <table class="min-w-full divide-y divide-gray-200 dark:divide-gray-700">
                                  <thead class="bg-gray-50 dark:bg-gray-800">
                                    <tr>
                                      <th class="px-4 py-2 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase">
                                        {{ t('history.colStartDate') }}
                                      </th>
                                      <th class="px-4 py-2 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase">
                                        {{ t('history.colEndDate') }}
                                      </th>
                                      <th class="px-4 py-2 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase">
                                        {{ t('history.colParameter') }}
                                      </th>
                                      <th class="px-4 py-2 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase">
                                        {{ t('history.colMissingCount') }}
                                      </th>
                                    </tr>
                                  </thead>
                                  <tbody class="bg-white dark:bg-gray-900 divide-y divide-gray-200 dark:divide-gray-700">
                                    <tr v-for="(entry, i) in history.missing_data.summary" :key="i">
                                      <td class="px-4 py-2 text-sm">
                                        {{ entry.valid_from ? formatDate(entry.valid_from) : '-' }}
                                      </td>
                                      <td class="px-4 py-2 text-sm">
                                        {{ entry.valid_to ? formatDate(entry.valid_to) : '-' }}
                                      </td>
                                      <td class="px-4 py-2 text-sm">
                                        {{ entry.parameter || '-' }}
                                      </td>
                                      <td class="px-4 py-2 text-sm">
                                        {{ entry.missing_count ?? '-' }}
                                      </td>
                                    </tr>
                                  </tbody>
                                </table>
                              </div>
                            </div>

                            <!-- Periods -->
                            <div v-if="history.missing_data.periods?.length">
                              <h4 class="text-sm font-bold mb-2 text-gray-700 dark:text-gray-300">
                                {{ t('history.periods') }}
                              </h4>
                              <div class="overflow-x-auto">
                                <table class="min-w-full divide-y divide-gray-200 dark:divide-gray-700">
                                  <thead class="bg-gray-50 dark:bg-gray-800">
                                    <tr>
                                      <th class="px-4 py-2 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase">
                                        {{ t('history.colStartDate') }}
                                      </th>
                                      <th class="px-4 py-2 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase">
                                        {{ t('history.colEndDate') }}
                                      </th>
                                      <th class="px-4 py-2 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase">
                                        {{ t('history.colParameter') }}
                                      </th>
                                      <th class="px-4 py-2 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase">
                                        {{ t('history.colMissingCount') }}
                                      </th>
                                    </tr>
                                  </thead>
                                  <tbody class="bg-white dark:bg-gray-900 divide-y divide-gray-200 dark:divide-gray-700">
                                    <tr v-for="(entry, i) in history.missing_data.periods" :key="i">
                                      <td class="px-4 py-2 text-sm">
                                        {{ entry.valid_from ? formatDate(entry.valid_from) : '-' }}
                                      </td>
                                      <td class="px-4 py-2 text-sm">
                                        {{ entry.valid_to ? formatDate(entry.valid_to) : '-' }}
                                      </td>
                                      <td class="px-4 py-2 text-sm">
                                        {{ entry.parameter || '-' }}
                                      </td>
                                      <td class="px-4 py-2 text-sm">
                                        {{ entry.missing_count ?? '-' }}
                                      </td>
                                    </tr>
                                  </tbody>
                                </table>
                              </div>
                            </div>
                          </template>
                        </UCollapsible>
                      </div>
                    </UCard>
                  </div>
                </div>
              </div>
              <!-- whose records these are and what was done to them (GH-4255); the station histories are DWD's alone -->
              <ProviderCredit :provider="provider" data-testid="history-credit" />
            </div>
          </div>
        </UCard>
      </template>
    </ToolWorkbench>
  </div>
</template>
