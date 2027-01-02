<script setup lang="ts">
import type { Station } from '#shared/types/api'
import type { ClimateStatistics } from '~/components/ClimateRead.vue'
import type { ClimateSource } from '~/utils/climate-model'
import type { Reference } from '~/utils/climate-rules'
import SavePlace from '~/components/SavePlace.vue'
import ToolExamples from '~/components/ToolExamples.vue'
import TourStartButton from '~/components/TourStartButton.vue'
import { API_FETCH } from '~/utils/api-answer'
import { describeFetchError } from '~/utils/api-error'
import { readThresholds, thresholdQueries } from '~/utils/climate-days'
import {
  DATASETS,
  fetchClimateStations,
  monthlyMeanQuery,
  monthlyPrecipitationQuery,
  monthlyTemperatureQuery,
  NETWORKS,
  readMonths,
  wasSkipped,
} from '~/utils/climate-model'
import { REFERENCES } from '~/utils/climate-rules'
import { ghcnCountryName } from '~/utils/ghcn-country'
import { GHCN_STATIONS_QUERY } from '~/utils/map-tool'
import { isOutage } from '~/utils/request-error'
import { draftOfStation } from '~/utils/saved-places'
import { TOUR_FETCH_SCOPE } from '~/utils/tour-scope'
import { gaveUpWaiting, GHCN_LIST_TIMEOUT_MS, withinDeadline } from '~/utils/within-deadline'

// The climate of a place (GH-4791): a station of DWD or of NOAA's GHCN daily (the source is in the link as `provider` and `network`, as in the stripes), and
// what of it is shown (`view`): the climate chart of the normals of its months, the days a year past thresholds, or its records. A view asks for what it needs
// when it is first shown, and the chart and the records need the same; the reference period is applied here, so that changing it asks for nothing.

// The tour's own copy of the tool: it starts from the example in place of the address, writes no address, and asks for its list under a key of its own
const props = defineProps<{
  /** The query of the example the tour shows, as a shared link has it */
  example?: Record<string, string>
  /** What the copy's requests are shared under */
  fetchScope?: string
}>()
const emit = defineEmits<{
  /** Whether a station is chosen, for the page's button of the tour */
  selection: [chosen: boolean]
  /** The button of the empty area is pressed */
  tour: []
}>()
provide(TOUR_FETCH_SCOPE, props.fetchScope)

const { t, locale } = useI18n()
const route = useRoute()
const router = useRouter()
// the address, or for the tour's copy the example, which is read once
const initialQuery: Record<string, any> = props.example ?? route.query

const VIEWS = ['chart', 'days', 'records'] as const
const view = ref<typeof VIEWS[number]>(VIEWS.find(one => one === initialQuery.view) ?? 'chart')
const viewOptions = computed(() => VIEWS.map(value => ({ value, label: t(`climate.views.${value}`) })))
const viewId = useId()
const reference = ref<Reference>(REFERENCES.find(one => one === initialQuery.reference) ?? '1991-2020')
const referenceItems = computed(() => REFERENCES.map(value => ({ value, label: value === 'all' ? t('climate.wholeRecord') : value.replace('-', '–') })))

// -- the station ------------------------------------------------------------------------------------------------------------
const source = ref<ClimateSource>(initialQuery.provider === 'noaa' && initialQuery.network === 'ghcn' ? 'ghcn' : 'dwd')
const sourceItems = computed(() => [
  { value: 'dwd' as const, label: t('compare.ghcn.sourceDwd'), icon: 'i-ph-map-pin' },
  { value: 'ghcn' as const, label: t('compare.ghcn.sourceGhcn'), icon: 'i-ph-globe-hemisphere-west' },
])
async function read_<T>(url: string, options?: { query?: Record<string, string>, signal?: AbortSignal }): Promise<T> {
  return await $fetch<never>(url, { ...options, ...API_FETCH }) as T
}
const { data: stationsData, pending: stationsPending, error: stationsError, refresh: refreshStations } = useAsyncData(
  computed(() => `climate-stations-${source.value}${props.fetchScope ? `-${props.fetchScope}` : ''}`),
  () => withinDeadline(signal => fetchClimateStations((url, options) => read_(url, { ...options, signal }), source.value), source.value === 'ghcn' ? GHCN_LIST_TIMEOUT_MS : undefined),
)
const stationsOutage = computed(() => !!stationsError.value && isOutage(stationsError.value))
const { busy: stationsRetrying, retry: retryStations } = useRetry(() => refreshStations())
// a station of a link that the list has not (a closed one of GHCN) is asked for by its id
const linked = shallowRef<Station | null>(null)
const listed = computed(() => stationsData.value?.stations)
const stations = computed(() => {
  const list = listed.value ?? []
  return linked.value && !list.some(station => station.station_id === linked.value!.station_id) ? [linked.value, ...list] : list
})
const selected = shallowRef<Station | null>(null)
const picked = computed(() => selected.value ? [selected.value] : [])
const wanted = ref(initialQuery.station?.toString() ?? null)
/** The station of the link that could not be asked for (an outage, with its Retry), or that there is none of (no message) */
const linkedFailure = shallowRef<{ id: string, message: string | null, missing: boolean } | null>(null)
const linking = ref(false)

/** With `retrying` the failure's notice stays, with its busy Retry, until there is an answer */
async function takeLinkedStation(id: string, retrying = false) {
  const of = source.value
  const stillWanted = () => source.value === of && wanted.value === id && !selected.value
  if (!retrying)
    linkedFailure.value = null
  linking.value = true
  try {
    const answer = await withinDeadline(signal => read_<{ stations?: Station[] }>('/api/stations', { query: { ...NETWORKS[of], parameters: DATASETS[of], stations: id }, signal }))
    if (!stillWanted())
      return
    const station = answer.stations?.[0]
    if (station) {
      linkedFailure.value = null
      linked.value = station
      selected.value = station
    }
    else {
      // a lookup that went without a file of the provider may only be missing the station: an outage, and never "no such station"
      linkedFailure.value = { id, message: null, missing: !wasSkipped(answer) }
    }
  }
  catch (error) {
    if (stillWanted())
      // a read that was given up has no words of the server's, and the browser's are English
      linkedFailure.value = { id, message: gaveUpWaiting(error) ? null : describeFetchError(error), missing: false }
  }
  finally {
    linking.value = false
  }
}
const { busy: linkRetrying, retry: retryLink } = useRetry(() => takeLinkedStation(linkedFailure.value!.id, true))
watch(listed, (list) => {
  if (!list || !wanted.value || selected.value)
    return
  const found = list.find(station => station.station_id === wanted.value)
  if (found)
    selected.value = found
  else
    void takeLinkedStation(wanted.value)
}, { immediate: true })
useRetryWhenOnline(() => !!stationsError.value && !stationsPending.value, retryStations)
useRetryWhenOnline(() => !!linkedFailure.value && !linkedFailure.value.missing, retryLink)
const country = computed(() => source.value === 'ghcn' && selected.value ? ghcnCountryName(selected.value.station_id, locale.value) : null)
/** Whether the station shown no longer reports */
const stopped = computed(() => {
  const to = selected.value?.end_timestamp?.slice(0, 4)
  return !!to && Number(to) < new Date().getUTCFullYear() - 1
})
const record = computed(() => {
  const station = selected.value
  const from = station?.start_timestamp?.slice(0, 4)
  const to = station?.end_timestamp?.slice(0, 4)
  if (!from)
    return null
  return stopped.value ? t('climate.stopped', { from, to }) : t('climate.since', { year: from })
})

// the picker folds into a line after a choice, as the forecast's does (GH-4877)
const expanded = ref(false)
const folded = computed(() => !!selected.value && !expanded.value)
const picker = useTemplateRef<{ focusContent: () => void, told: () => string }>('picker')
const foldButton = useTemplateRef<{ $el: HTMLElement }>('foldButton')
const pickerId = useId()
async function setExpanded(open: boolean) {
  expanded.value = open
  await nextTick()
  if (open)
    picker.value?.focusContent()
  else
    foldButton.value?.$el.focus()
}
/** After a pick in the picker: folded, unless the picker has something new to say of it (the distance of the nearest station to a position) */
function foldAfterPick(before: string | undefined) {
  expanded.value = true
  void nextTick(() => {
    const after = picker.value?.told()
    if (after && after !== before)
      return
    void setExpanded(false)
  })
}
function onPick(list: Station[]) {
  const before = picker.value?.told()
  selected.value = list[0] ?? null
  wanted.value = selected.value?.station_id ?? null
  linkedFailure.value = null
  foldAfterPick(before)
}
// "Manage" of a full list of saved places opens their panel, which is in the picker: it is open before the panel takes the focus
watch(useSavedPlacesManager().requested, (asked) => {
  if (asked)
    expanded.value = true
}, { flush: 'sync' })
// folded by something else than "Done" or a pick (a linked station that arrives late) with the focus in it: the focus goes to the line, not with what is folded away
const pickerBox = useTemplateRef<HTMLElement>('pickerBox')
watch(folded, (now) => {
  if (now && pickerBox.value?.contains(document.activeElement))
    void nextTick(() => foldButton.value?.$el.focus())
})

function changeSource(value: ClimateSource) {
  if (value === source.value)
    return
  source.value = value
  selected.value = null
  linked.value = null
  linkedFailure.value = null
  wanted.value = null
  expanded.value = false
}
// the address is written when a link's station arrives too: never over a move of the reader's that is under way (GH-5147)
const whenStill = useWhenStill()
watch([source, () => selected.value?.station_id, view, reference], () => {
  if (props.example)
    return
  void whenStill(() => {
    router.replace({ query: { ...(source.value === 'ghcn' ? NETWORKS.ghcn : {}), ...(wanted.value ? { station: wanted.value } : {}), ...(view.value === 'chart' ? {} : { view: view.value }), reference: reference.value } }).catch(() => {})
  })
})

// -- the reads --------------------------------------------------------------------------------------------------------------
async function readChart(statistics: ClimateStatistics, of: ClimateSource, station: string) {
  // the temperatures first: they make the server read the station's files, which the others take from its cache
  const temperature = await statistics(monthlyTemperatureQuery(of, station))
  const precipitation = await statistics(monthlyPrecipitationQuery(of, station))
  const meanOnly = of === 'ghcn' && !readMonths(of, temperature, precipitation).series.mean.some(month => month.value !== null) ? await statistics(monthlyMeanQuery(station)) : undefined
  return { data: readMonths(of, temperature, precipitation, meanOnly), answers: [temperature, precipitation, ...(meanOnly ? [meanOnly] : [])] }
}
async function readDays(statistics: ClimateStatistics, of: ClimateSource, station: string) {
  const [first, ...others] = thresholdQueries(of, station)
  const answers = [await statistics(first!)]
  answers.push(...await Promise.all(others.map(statistics)))
  return { data: readThresholds(answers), answers }
}
/** The stripes are made for the stations of DWD that still report, and of GHCN for those of their list, which has the temperatures for it */
const striped = computed(() => source.value === 'ghcn' ? !!listed.value?.some(station => station.station_id === selected.value?.station_id) : !stopped.value)

// the notices with a Retry take themselves away where it works: the focus goes on to what it was for
const linkNotice = useTemplateRef<HTMLElement>('linkNotice')
// (a station there is none of leaves the words and takes the Retry away: the focus goes to the picker then)
useFocusAfterRetry(() => !!linkedFailure.value && !linkedFailure.value.missing, linkNotice, () => foldButton.value?.$el ?? pickerBox.value)
const listNotice = useTemplateRef<HTMLElement>('listNotice')
const listOutage = computed(() => !!stationsData.value?.outage)
useFocusAfterRetry(listOutage, listNotice, () => pickerBox.value)

watch(() => !!selected.value, chosen => emit('selection', chosen), { immediate: true })

// what the tour waits for, step by step, and what it does
const chartRead = useTemplateRef<{ tourStatus: { drawn: boolean, failure: string | null }, tourRetry: () => boolean }>('chartRead')
const daysRead = useTemplateRef<{ tourStatus: { drawn: boolean, failure: string | null }, tourRetry: () => boolean }>('daysRead')
const notYet = { drawn: false, failure: null }
defineExpose({
  tourStatus: computed(() => ({
    stationReady: !!selected.value,
    stationFailed: !selected.value && (!!stationsError.value || !!linkedFailure.value),
    view: view.value,
    chart: chartRead.value?.tourStatus ?? notYet,
    days: daysRead.value?.tourStatus ?? notYet,
  })),
  showView: (to: typeof VIEWS[number]) => {
    view.value = to
  },
  // the list, or the station of the example, is asked for by a new copy
  tourRetry: () => (view.value === 'days' ? daysRead : chartRead).value?.tourRetry() ?? false,
})
</script>

<template>
  <div class="page-body flex flex-col gap-6">
    <ToolExamples v-if="!example && !selected && !wanted" tool="climate" />
    <UCard data-tour="climate-station">
      <div class="flex flex-col gap-3">
        <div v-if="selected" class="flex flex-wrap items-center gap-2">
          <p class="min-w-0 flex-1 basis-28 break-words font-medium">
            {{ selected.name }} <span class="text-muted font-normal">({{ country ? `${country}, ` : '' }}{{ selected.station_id }}{{ record ? `, ${record}` : '' }})</span>
          </p>
          <UButton
            ref="foldButton" :label="folded ? t('compare.change') : t('compare.done')" color="neutral" variant="outline" class="min-h-11"
            :aria-expanded="!folded" :aria-controls="pickerId" @click="setExpanded(folded)"
          />
          <SavePlace :draft="draftOfStation(selected, NETWORKS[source])" icon-on-phone />
        </div>
        <!-- a picker the reader is using stays open when a linked station arrives -->
        <div
          :id="pickerId" ref="pickerBox" tabindex="-1" class="flex flex-col gap-3" :class="folded ? 'invisible -mt-3 h-0 overflow-hidden' : ''"
          @focusin="expanded = true" @click.capture="expanded = true"
        >
          <SegmentedControl :model-value="source" :options="sourceItems" :label="t('compare.ghcn.sourceLabel')" class="self-start" @update:model-value="changeSource($event)" />
          <StationPicker
            :key="source" ref="picker" tool="climate" :label="t('climate.station')" :stations="stations" :selected="picked" :loading="stationsPending" :error="!!stationsError"
            :retryable="stationsOutage" :retrying="stationsRetrying" locate="list" :name-query="source === 'ghcn' ? GHCN_STATIONS_QUERY : { ...NETWORKS.dwd, parameters: `${DATASETS.dwd}/temperature_air_mean_2m` }" :network="NETWORKS[source]"
            @update:selected="onPick" @retry="retryStations"
          />
          <div v-if="listOutage" ref="listNotice" role="alert" class="flex flex-col items-start gap-2" data-testid="climate-list-partial">
            <p class="text-sm text-error">
              {{ t('compare.honesty.outage') }}
            </p>
            <RetryButton :busy="stationsRetrying" @retry="retryStations" />
          </div>
          <div v-if="linkedFailure" ref="linkNotice" class="flex flex-col items-start gap-2" data-testid="climate-linked-failure">
            <p role="alert" class="text-sm text-error">
              <template v-if="linkedFailure.missing">
                {{ t('climate.unknownStation', { id: linkedFailure.id }) }}
              </template>
              <template v-else>
                {{ t('mapTool.stationsFailed') }} ({{ linkedFailure.id }}){{ linkedFailure.message ? `${t('common.colon')} ${linkedFailure.message}` : '' }}
              </template>
            </p>
            <RetryButton v-if="!linkedFailure.missing" :busy="linkRetrying" @retry="retryLink" />
          </div>
        </div>
      </div>
    </UCard>

    <div v-if="!selected && linking" role="status" class="flex h-40 items-center justify-center gap-2 text-muted">
      <UIcon name="i-ph-circle-notch" class="animate-spin" />{{ t('common.loading') }}
    </div>
    <ToolPlaceholder v-else-if="!selected" tool="climate">
      <TourStartButton v-if="!example" place="empty" @press="emit('tour')" />
    </ToolPlaceholder>
    <UCard v-else>
      <template #header>
        <div class="flex flex-wrap items-center justify-between gap-3">
          <SegmentedControl v-model="view" :options="viewOptions" :label="t('climate.viewLabel')" :controls="viewId" />
          <label class="flex items-center gap-2 text-sm">
            {{ t('climate.reference') }}
            <USelect v-model="reference" :items="referenceItems" class="min-w-36" :aria-label="t('climate.reference')" />
          </label>
        </div>
      </template>

      <div :id="viewId">
        <!-- the chart and the records are made of the same months: one read of them -->
        <div v-show="view !== 'days'">
          <ClimateRead ref="chartRead" :station="selected" :source="source" :active="view !== 'days'" :read="readChart" :stripes="striped" testid="climate">
            <template #default="{ data, station, partial }">
              <ClimateRecords v-if="view === 'records'" :months="data" :reference="reference" :partial="partial" />
              <ClimateNormals v-else :months="data" :name="station.name ?? ''" :reference="reference" :partial="partial" />
            </template>
          </ClimateRead>
        </div>
        <div v-show="view === 'days'">
          <ClimateRead ref="daysRead" :station="selected" :source="source" :active="view === 'days'" :read="readDays" :stripes="striped" testid="climate-days">
            <template #default="{ data, station, partial }">
              <ClimateDays :years="data" :reference="reference" :latitude="station.latitude ?? 0" :partial="partial" />
            </template>
          </ClimateRead>
        </div>
      </div>
    </UCard>
  </div>
</template>
