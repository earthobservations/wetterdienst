<script setup lang="ts">
import type { ResponseWarning, Station, StatisticsResponse } from '#shared/types/api'
import type { ClimateMonths, ClimateSource } from '~/utils/climate-model'
import type { Reference } from '~/utils/climate-rules'
import type { ProviderTerms } from '~/utils/provider-credit'
import SavePlace from '~/components/SavePlace.vue'
import { API_FETCH } from '~/utils/api-answer'
import { describeFetchError } from '~/utils/api-error'
import {
  DATASETS,
  fetchClimateStations,
  monthlyMeanQuery,
  monthlyPrecipitationQuery,
  monthlyTemperatureQuery,
  NETWORKS,
  normalsOf,
  readMonths,
  wasSkipped,
} from '~/utils/climate-model'
import { annualOf, REFERENCES, yearsNeeded, yearsOfReference } from '~/utils/climate-rules'
import { climateScale } from '~/utils/climate-scale'
import { formatNumber } from '~/utils/format'
import { ghcnCountryName } from '~/utils/ghcn-country'
import { GHCN_STATIONS_QUERY } from '~/utils/map-tool'
import { isOutage } from '~/utils/request-error'
import { draftOfStation } from '~/utils/saved-places'
import { gaveUpWaiting, GHCN_LIST_TIMEOUT_MS, withinDeadline } from '~/utils/within-deadline'

// The climate of a place (GH-4791): the normals of the months of a station of DWD or of NOAA's GHCN daily (the source is in the link as `provider` and
// `network`, as in the stripes). Two `statistics` requests for a station (three at one of GHCN with no maximum and minimum); the reference period is applied
// here, so that changing it asks for nothing.

const { t, locale } = useI18n()
const route = useRoute()
const router = useRouter()
const formatLanguage = useFormatLanguage()
const localePath = useAppLocalePath()

const reference = ref<Reference>(REFERENCES.find(one => one === route.query.reference) ?? '1991-2020')
const referenceItems = computed(() => REFERENCES.map(value => ({ value, label: value === 'all' ? t('climate.wholeRecord') : value.replace('-', '–') })))

// -- the station ------------------------------------------------------------------------------------------------------------
const source = ref<ClimateSource>(route.query.provider === 'noaa' && route.query.network === 'ghcn' ? 'ghcn' : 'dwd')
const sourceItems = computed(() => [
  { value: 'dwd' as const, label: t('compare.ghcn.sourceDwd'), icon: 'i-ph-map-pin' },
  { value: 'ghcn' as const, label: t('compare.ghcn.sourceGhcn'), icon: 'i-ph-globe-hemisphere-west' },
])
async function read_<T>(url: string, options?: { query?: Record<string, string>, signal?: AbortSignal }): Promise<T> {
  return await $fetch<never>(url, { ...options, ...API_FETCH }) as T
}
const { data: stationsData, pending: stationsPending, error: stationsError, refresh: refreshStations } = useAsyncData(
  computed(() => `climate-stations-${source.value}`),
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
const wanted = ref(route.query.station?.toString() ?? null)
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
watch([source, () => selected.value?.station_id, reference], () => {
  void whenStill(() => {
    router.replace({ query: { ...(source.value === 'ghcn' ? NETWORKS.ghcn : {}), ...(wanted.value ? { station: wanted.value } : {}), reference: reference.value } }).catch(() => {})
  })
})

// -- the reads --------------------------------------------------------------------------------------------------------------
interface Loaded { station: Station, source: ClimateSource, months: ClimateMonths, provider: ProviderTerms | null, warnings: ResponseWarning[] }
const loaded = shallowRef<Loaded | null>(null)
const loading = ref(false)
const failure = ref<string | null>(null)
let controller: AbortController | null = null

/** How often the read has failed, so that a Retry that fails too is announced again */
const failures = ref(0)
/** With `retrying`, what is on the screen stays, with its busy Retry, until there is an answer */
async function load(retrying = false) {
  const station = selected.value
  controller?.abort()
  if (!retrying)
    failure.value = null
  if (!station) {
    loaded.value = null
    return
  }
  const mine = controller = new AbortController()
  loading.value = true
  const read = (query: Record<string, string>) => $fetch<StatisticsResponse>('/api/statistics', { query, ...API_FETCH, signal: mine.signal })
  const of = source.value
  try {
    // the temperatures first: they make the server read the station's files, which the others take from its cache
    const temperature = await read(monthlyTemperatureQuery(of, station.station_id))
    const precipitation = await read(monthlyPrecipitationQuery(of, station.station_id))
    const meanOnly = of === 'ghcn' && !readMonths(of, temperature, precipitation).series.mean.some(month => month.value !== null) ? await read(monthlyMeanQuery(station.station_id)) : undefined
    if (controller !== mine)
      return
    const answers = [temperature, precipitation, ...(meanOnly ? [meanOnly] : [])]
    failure.value = null
    const provider = answers.find(answer => answer.metadata?.provider)?.metadata?.provider
    loaded.value = {
      station,
      source: of,
      months: readMonths(of, temperature, precipitation, meanOnly),
      provider: provider ? { attribution: provider.attribution ?? null, license: provider.license ?? null } : null,
      // what a reader must know of the answer: an outage, a cut answer or the mirror of NOAA's data, not the notes of `statistics` on its own rules
      warnings: answers.flatMap(answer => answer.metadata?.warnings ?? []).filter(warning => ['file-skipped', 'timeout-partial', 'source-fallback'].includes(warning.code)).filter((warning, index, all) => all.findIndex(other => other.code === warning.code) === index),
    }
  }
  catch (error) {
    if (controller === mine && !mine.signal.aborted) {
      // a Retry of a partial answer that fails leaves what there is on the screen, and says so beside it
      if (!retrying)
        loaded.value = null
      failure.value = describeFetchError(error)
      failures.value++
    }
  }
  finally {
    if (controller === mine)
      loading.value = false
  }
}
watch(() => selected.value?.station_id, () => load(), { immediate: true })
const { busy: readRetrying, retry: retryRead } = useRetry(() => load(true))
useRetryWhenOnline(() => !!failure.value, retryRead)
/** The provider did not deliver a file, or the server did not read everything in time: what is missing is no fact about the station */
const partial = computed(() => !!loaded.value?.warnings.some(warning => warning.code === 'file-skipped' || warning.code === 'timeout-partial'))

// the notices with a Retry take themselves away where it works: the focus goes on to what it was for
const resultBox = useTemplateRef<HTMLElement>('resultBox')
const readNotice = useTemplateRef<HTMLElement>('readNotice')
useFocusAfterRetry(() => !!failure.value && !loaded.value, readNotice, resultBox)
const linkNotice = useTemplateRef<HTMLElement>('linkNotice')
// (a station there is none of leaves the words and takes the Retry away: the focus goes to the picker then)
useFocusAfterRetry(() => !!linkedFailure.value && !linkedFailure.value.missing, linkNotice, () => foldButton.value?.$el ?? pickerBox.value)
const listNotice = useTemplateRef<HTMLElement>('listNotice')
const listOutage = computed(() => !!stationsData.value?.outage)
useFocusAfterRetry(listOutage, listNotice, () => pickerBox.value)
const partialNotice = useTemplateRef<HTMLElement>('partialNotice')
useFocusAfterRetry(partial, partialNotice, resultBox)
onBeforeUnmount(() => controller?.abort())

// -- what is made of them ---------------------------------------------------------------------------------------------------
const monthName = (month: number, style: 'short' | 'long' | 'narrow') => new Intl.DateTimeFormat(formatLanguage.value, { month: style, timeZone: 'UTC' }).format(Date.UTC(2001, month - 1, 1))
const monthsShort = computed(() => Array.from({ length: 12 }, (_, index) => monthName(index + 1, 'short')))
const monthsNarrow = computed(() => Array.from({ length: 12 }, (_, index) => monthName(index + 1, 'narrow')))
const referenceName = computed(() => reference.value === 'all' ? t('climate.wholeRecord') : reference.value.replace('-', '–'))
const number = (value: number | null, digits: number) => value === null ? '–' : formatNumber(value, formatLanguage.value, digits)
const temperature = (value: number | null) => value === null ? '–' : `${number(value, 1)}\u00A0°C`
const precipitation = (value: number | null) => value === null ? '–' : `${number(value, 0)}\u00A0mm`

const span = computed(() => yearsOfReference(reference.value))
const recordYears = computed(() => Object.values(loaded.value?.months.series ?? {}).flatMap(months => months.filter(one => one.value !== null).map(one => one.year)))
const meanName = computed(() => t(loaded.value?.months.method === 'midpoint' ? 'climate.series.midpoint' : 'climate.series.mean'))

const normals = computed(() => {
  const months = loaded.value?.months
  if (!months)
    return null
  const all = normalsOf(months, reference.value)
  const ids = ['min', 'mean', 'max', 'precipitation'] as const
  // the series the station has a complete month of at all: one it never had (a station that reads rain alone) is no gap of the reference
  const had = ids.filter(id => months.series[id].some(one => one.value !== null))
  const values = { min: all.min.map(one => one.value), mean: all.mean.map(one => one.value), max: all.max.map(one => one.value), precipitation: all.precipitation.map(one => one.value) }
  return {
    ...values,
    empty: !had.length,
    fewest: had.length ? Math.min(...had.flatMap(id => all[id].map(one => one.years))) : 0,
    annualMean: annualOf(values.mean, 'mean'),
    annualPrecipitation: annualOf(values.precipitation, 'sum'),
    missing: had.some(id => values[id].includes(null)),
    drawn: had.some(id => values[id].some(value => value !== null)),
  }
})
const normalRows = computed(() => {
  const now = normals.value
  if (!now)
    return []
  const row = (name: string, max: number | null, mean: number | null, min: number | null, rain: number | null) => [name, number(max, 1), number(mean, 1), number(min, 1), number(rain, 0)]
  return [
    ...Array.from({ length: 12 }, (_, index) => row(monthName(index + 1, 'long'), now.max[index]!, now.mean[index]!, now.min[index]!, now.precipitation[index]!)),
    row(t('climate.year'), annualOf(now.max, 'mean'), now.annualMean, annualOf(now.min, 'mean'), now.annualPrecipitation),
  ]
})
const normalColumns = computed(() => [t('climate.month'), t('climate.columns.max'), t(loaded.value?.months.method === 'midpoint' ? 'climate.columns.midpoint' : 'climate.columns.mean'), t('climate.columns.min'), t('climate.columns.precipitation')])
const scale = computed(() => climateScale([...(normals.value?.max ?? []), ...(normals.value?.mean ?? []), ...(normals.value?.min ?? [])], normals.value?.precipitation ?? []))
const hasTemperature = computed(() => [...(normals.value?.max ?? []), ...(normals.value?.mean ?? []), ...(normals.value?.min ?? [])].some(value => value !== null))
const chartLabel = computed(() => t('climate.chartLabel', { name: loaded.value?.station.name ?? '', period: referenceName.value }))
</script>

<template>
  <div class="page-body flex flex-col gap-6">
    <UCard>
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
    <ToolPlaceholder v-else-if="!selected" tool="climate" />
    <UCard v-else>
      <template #header>
        <div class="flex flex-wrap items-center gap-3">
          <label class="flex items-center gap-2 text-sm">
            {{ t('climate.reference') }}
            <USelect v-model="reference" :items="referenceItems" class="min-w-36" :aria-label="t('climate.reference')" />
          </label>
        </div>
      </template>

      <div v-if="loading && !readRetrying" role="status" class="flex h-64 items-center justify-center gap-2 text-muted">
        <UIcon name="i-ph-circle-notch" class="animate-spin" />{{ t('common.loading') }}
      </div>
      <div v-else-if="failure && !loaded" ref="readNotice" class="flex h-40 flex-col items-center justify-center gap-2 text-center">
        <div :key="failures" role="alert" class="flex flex-col gap-2">
          <span class="font-medium">{{ t('dataViewer.fetchError') }}</span>
          <span class="text-sm">{{ failure }}</span>
        </div>
        <RetryButton :busy="readRetrying" @retry="retryRead" />
      </div>
      <div v-else-if="loaded && normals" ref="resultBox" tabindex="-1" class="flex flex-col gap-4" data-testid="climate-result">
        <ResponseWarnings v-if="loaded.warnings.length" :warnings="loaded.warnings" />
        <div v-if="partial" ref="partialNotice" class="flex flex-col items-start gap-2" data-testid="climate-partial">
          <p class="text-sm">
            {{ t(loaded.source === 'dwd' ? 'compare.honesty.outage' : 'compare.ghcn.outage') }}
          </p>
          <p v-if="failure" :key="failures" role="alert" class="text-sm text-error">
            {{ t('dataViewer.fetchError') }}{{ t('common.colon') }} {{ failure }}
          </p>
          <RetryButton :busy="readRetrying" @retry="retryRead" />
        </div>

        <p v-if="normals.empty && !partial" role="status" class="text-sm">
          {{ t('climate.nothing') }}
        </p>
        <template v-else-if="!normals.empty">
          <div>
            <h2 class="text-lg font-bold">
              {{ t('climate.chartTitle', { period: referenceName }) }}
            </h2>
            <p class="text-sm text-muted">
              {{ t('climate.annual', { temperature: temperature(normals.annualMean), precipitation: precipitation(normals.annualPrecipitation) }) }}
            </p>
          </div>
          <p v-if="normals.missing && !partial" role="status" class="text-sm">
            {{ t(span ? 'climate.tooFew' : 'climate.tooFewAll', { needed: yearsNeeded(reference), years: normals.fewest }) }}
          </p>
          <ClimateDiagram
            v-if="normals.drawn" :label="chartLabel" :months="monthsShort" :initials="monthsNarrow" :max="normals.max" :mean="normals.mean" :min="normals.min"
            :precipitation="normals.precipitation" :mean-name="meanName" :scale="scale"
          />
          <div class="flex flex-col gap-1 text-sm text-muted">
            <p v-if="normals.drawn && hasTemperature" data-testid="climate-scale">
              {{ t(scale.ratio === 2 ? 'climate.scaleUsual' : 'climate.scaleWet', { mm: scale.ratio * 10 }) }}
            </p>
            <p v-if="!partial">
              {{ span ? t('climate.normalNote', { period: referenceName, needed: yearsNeeded(reference), fewest: normals.fewest }) : t('climate.allNote', { from: Math.min(...recordYears), to: Math.max(...recordYears) }) }}
            </p>
            <p v-if="loaded.months.method === 'midpoint'">
              {{ t('climate.midpointNote') }}
            </p>
          </div>
          <ChartTable :caption="chartLabel" :columns="normalColumns" :rows="normalRows" />
        </template>

        <p class="text-sm text-muted">
          {{ t(loaded.source === 'ghcn' ? 'climate.ghcnNote' : 'climate.preliminary') }}
        </p>
        <ProviderCredit :terms="loaded.provider" derived />
        <!-- the stripes are made for the stations of DWD that still report, and of GHCN for those of their list, which has the temperatures for it -->
        <NuxtLink v-if="loaded.source === 'ghcn' ? listed?.some(station => station.station_id === loaded!.station.station_id) : !stopped" :to="localePath(`/stripes?${loaded.source === 'ghcn' ? 'provider=noaa&network=ghcn&' : ''}station=${loaded.station.station_id}`)" class="text-sm text-primary underline">
          {{ t('climate.openStripes') }}
        </NuxtLink>
      </div>
    </UCard>
  </div>
</template>
