<script setup lang="ts">
import type { Value } from '#shared/types/api'
import type { EstimateRow, EstimateStation, StationsAnswer } from '~/utils/explorer-estimate'
import type { DayView, LiveMode, LiveStation, TableRow } from '~/utils/live-estimate'
import type { ParameterFact } from '~/utils/value-details'
import MapNotLoaded from '~/components/MapNotLoaded.vue'
import { API_FETCH } from '~/utils/api-answer'
import { parameterKey, seriesOf, stationsOf, stationsRequest, takenAtAnyTime, takenOf, unnamedRequest, zeroedByRule } from '~/utils/explorer-estimate'
import { unitLookup } from '~/utils/explorer-units'
import { broughtTo, heightCorrection } from '~/utils/height-correction'
import { stationMarkSvg } from '~/utils/live-estimate-marks'
import { withinDeadline } from '~/utils/within-deadline'

// The map of an interpolation's or a summary's result in the Explorer (GH-5204): at one time of the answer, the point, the stations the value was
// made of and a table of their distance, height, reading and weight. Closed until the reader opens it, and only then is anything fetched: the map's
// code and tiles, and one request for the stations of the time shown (`stationsRequest`), another for each other time chosen, each kept for when it
// is chosen again. The stations are those the answer names, so a long series costs no more than the times looked at.

const props = defineProps<{
  mode: LiveMode
  /** The query of the request the rows answer */
  query: Record<string, unknown>
  rows: Value[]
  /** The answer's facts of its parameters, which have the units */
  facts: readonly ParameterFact[]
  /** What the answer says it was made at: the elevation, and the parameters whose readings were brought to it */
  made?: object | null
  /** When the data of the answer was last updated, which for a forecast is its run */
  updated?: string | null
}>()

const LiveEstimateMap = defineAsyncComponent({ loader: () => import('~/components/LiveEstimateMap.vue'), errorComponent: MapNotLoaded })

/** How long a time chosen has to stay chosen before it is asked for, in ms: a slider dragged asks for where it ends */
const SETTLE_MS = 300
/** The networks whose readings are of a run that the next one replaces */
const FORECASTS = ['mosmix', 'dmo', 'swsmos', 'uvi']
const METHOD = '/docs/usage/interpolation/method#which-stations-are-used'

const { t } = useI18n()
const formatLanguage = useFormatLanguage()
const localePath = useAppLocalePath()
const { parameterLabel } = useParameterLabel()
const { isDark } = useChartTheme()
const id = useId()

const open = ref(false)

// sorted once the map is open: a long series is no work for a reader who does not look
const series = computed(() => open.value ? seriesOf(props.rows as EstimateRow[]) : new Map<string, EstimateRow[]>())
const chosenKey = ref('')
const key = computed(() => series.value.has(chosenKey.value) ? chosenKey.value : series.value.keys().next().value ?? '')
const rowsOfKey = computed(() => series.value.get(key.value) ?? [])
const parameterItems = computed(() => [...series.value].map(([value, rows]) => ({ value, label: parameterLabel(rows[0]!.parameter) })))

// the time is kept as text, so that it stays where another parameter has it too
const chosenTime = ref('')
const index = computed(() => {
  const at = rowsOfKey.value.findIndex(row => row.timestamp === chosenTime.value)
  if (at >= 0)
    return at
  // the first time with a value, where a map shows stations
  return Math.max(0, rowsOfKey.value.findIndex(row => row.value !== null))
})
const row = computed(() => rowsOfKey.value[index.value])
const slider = useTemplateRef<HTMLInputElement>('slider')
const notice = useTemplateRef<HTMLElement>('notice')
/** One time back or on. A button that ends up disabled at the series' end drops the focus, which the slider takes. */
async function step(delta: number, event: MouseEvent) {
  const button = event.currentTarget as HTMLButtonElement
  const focused = document.activeElement === button
  choose(index.value + delta)
  await nextTick()
  if (focused && button.disabled)
    slider.value?.focus()
}
function choose(at: number) {
  const next = rowsOfKey.value[Math.min(rowsOfKey.value.length - 1, Math.max(0, at))]
  if (next)
    chosenTime.value = next.timestamp
}
/**
 * The first time of the day typed, or the last one before it. A day outside the series is none: a year typed digit by digit passes through
 * 0002, 0020 and 0202 on its way.
 */
function goToDay(day: string) {
  const days = rowsOfKey.value.map(candidate => candidate.timestamp.slice(0, 10))
  if (!day || day < days[0]! || day > days.at(-1)!)
    return
  const first = days.indexOf(day)
  choose(first >= 0 ? first : days.findLastIndex(candidate => candidate < day))
}

// the date field follows the time shown, but not while it is typed in, which writing to it would break off
const typedDay = ref('')
let typing = false
function followDay() {
  typedDay.value = row.value?.timestamp.slice(0, 10) ?? ''
}
watch(() => row.value?.timestamp, () => {
  if (!typing)
    followDay()
}, { immediate: true })
function leaveDay() {
  typing = false
  followDay()
}

const point = computed(() => ({ latitude: Number(props.query.latitude), longitude: Number(props.query.longitude) }))
const madeAt = computed(() => props.made as { elevation?: number | null, elevation_corrected?: readonly string[] } | null | undefined)
const height = computed(() => madeAt.value?.elevation ?? null)
/** The canonical name of a row's parameter, which its own is except where names are not humanized */
function canonicalOf(of: EstimateRow): string {
  const fact = props.query.humanize === false ? props.facts.find(known => known.dataset === of.dataset && known.name_original === of.parameter) : undefined
  return fact?.name ?? of.parameter
}

/** What a time shows, once its stations have come */
interface Shown { row: EstimateRow, stations: EstimateStation[], newerRun: boolean }
const shown = shallowRef<Shown | null>(null)
const busy = ref(false)
const failed = ref(false)
useFocusAfterRetry(failed, notice, slider)
const answers = new Map<string, StationsAnswer>()
let controller: AbortController | undefined
let settle: ReturnType<typeof setTimeout> | undefined

function stop() {
  clearTimeout(settle)
  controller?.abort()
  busy.value = false
}

/** Whether the readings are of a forecast run published after the one the estimate was made of. An observation's update changes no reading told. */
function isNewerRun(answer: StationsAnswer): boolean {
  const readings = answer.metadata?.data_updated_at
  return FORECASTS.includes(String(props.query.network)) && !!readings && !!props.updated && Date.parse(readings) > Date.parse(props.updated)
}

async function load(wait = 0) {
  stop()
  const of = row.value
  if (!open.value || !of)
    return
  failed.value = false
  // a time without a value shows the stations of the other times, which may have nothing to say either
  const ids = takenOf(of).length ? takenOf(of) : takenAtAnyTime(rowsOfKey.value, index.value)
  if (!ids.length) {
    shown.value = { row: of, stations: [], newerRun: false }
    return
  }
  // by the canonical name: a source's own name, which the rows carry where names are not humanized, may hold a slash no request can
  const named = { ...of, parameter: canonicalOf(of) }
  const { path, query } = stationsRequest(props.query, named, ids)
  const requested = JSON.stringify(query)
  const show = (answer: StationsAnswer) => shown.value = { row: of, stations: stationsOf(props.mode, point.value, of, ids, answer, `${props.query.provider}/${props.query.network}`), newerRun: isNewerRun(answer) }
  const kept = answers.get(requested)
  if (kept) {
    show(kept)
    return
  }
  const own = controller = new AbortController()
  busy.value = true
  if (wait) {
    await new Promise<void>(resolve => settle = setTimeout(resolve, wait))
    if (own.signal.aborted)
      return
  }
  // given up by the next time chosen, or by the wait
  function get({ path, query }: { path: string, query: Record<string, unknown> }) {
    return withinDeadline((deadline) => {
      const either = new AbortController()
      for (const signal of [own.signal, deadline])
        signal.addEventListener('abort', () => either.abort(), { once: true })
      return $fetch<StationsAnswer>(path, { query, signal: either.signal, ...API_FETCH })
    }) as Promise<StationsAnswer>
  }
  try {
    let answer = await get({ path, query })
    const more = unnamedRequest(props.query, named, ids, answer)
    if (more && !own.signal.aborted) {
      const { stations = [] } = await get(more)
      answer = { ...answer, stations: [...answer.stations ?? [], ...stations] }
    }
    if (own.signal.aborted)
      return
    answers.set(requested, answer)
    show(answer)
  }
  catch {
    if (!own.signal.aborted) {
      failed.value = true
      // what another time showed is not this one's
      shown.value = null
    }
  }
  finally {
    if (controller === own)
      busy.value = false
  }
}

// a new answer: what was fetched for the one before is not its
watch(() => [props.rows, JSON.stringify(props.query)], () => {
  stop()
  answers.clear()
  shown.value = null
  failed.value = false
  chosenTime.value = ''
  // after a wait, as the time shown may move with the new rows: one request, not one that the next gives up at once
  void load(SETTLE_MS)
})
watch(open, () => void load())
watch(row, (now, before) => {
  if (now && before && (now.timestamp !== before.timestamp || parameterKey(now) !== parameterKey(before)))
    void load(SETTLE_MS)
})
onBeforeUnmount(stop)

// -------------------------------------------------------------------------------------------- what is written

const numberText = (value: number, options: Intl.NumberFormatOptions) => new Intl.NumberFormat(formatLanguage.value, options).format(value)
/** Two decimals, and below 1 three digits that say something: 0.004 in of rain is not 0 */
const measureText = (value: number) => numberText(value, Math.abs(value) < 1 ? { maximumSignificantDigits: 3 } : { maximumFractionDigits: 2 })
const unit = computed(() => {
  const of = shown.value?.row
  return of ? unitLookup(props.facts)(of.dataset, of.parameter) ?? '' : ''
})
const valueText = (value: number | null) => value === null ? t('estimateMap.noValue') : `${measureText(value)} ${unit.value}`.trim()
/** A time as the reader's language writes it: a date for daily and coarser values, with the hour and UTC for finer ones */
function whenText(of: EstimateRow): string {
  const daily = ['daily', 'monthly', 'annual'].includes(of.resolution)
  return new Intl.DateTimeFormat(formatLanguage.value, {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    timeZone: 'UTC',
    ...(daily ? {} : { hour: '2-digit', minute: '2-digit', hourCycle: 'h23', timeZoneName: 'short' }),
  }).format(new Date(of.timestamp))
}
const distanceText = (km: number | null) => km === null ? t('estimateMap.unknown') : `${new Intl.NumberFormat(formatLanguage.value, { minimumFractionDigits: 1, maximumFractionDigits: 1 }).format(km)} km`
const heightText = (metres: number | null) => metres === null ? t('estimateMap.unknown') : `${numberText(metres, { maximumFractionDigits: 0 })}\u00A0m`
function weightText(weight: number) {
  const format = new Intl.NumberFormat(formatLanguage.value, { style: 'percent', maximumFractionDigits: 0 })
  // a station the answer names has a share, so a small one is not written as none
  return weight < 0.005 ? `< ${format.format(0.01)}` : format.format(weight)
}
function roleText(station: EstimateStation): string {
  if (!station.taken)
    return t('estimateMap.notUsed')
  if (props.mode === 'summary')
    return t('estimateMap.used')
  return station.weight === null ? t('estimateMap.unknown') : weightText(station.weight)
}

/** Whether the answer brought the readings of the time shown to its elevation, and by what, where that can be repeated here */
const corrected = computed(() => {
  const of = shown.value?.row
  return !!of && height.value !== null && !!madeAt.value?.elevation_corrected?.includes(`${of.resolution}/${of.dataset}/${canonicalOf(of)}`)
})
const correction = computed(() => corrected.value ? heightCorrection(canonicalOf(shown.value!.row), unit.value) : null)
/** A station's reading as the estimate weighed it, at the answer's elevation; null where it cannot be placed there */
function atHeight(station: EstimateStation): number | null {
  const by = correction.value
  return by && station.reading !== null && station.elevation !== null ? broughtTo(by, station.reading, station.elevation, height.value!) : null
}

// with a column of its own for the values at the elevation, distance and height need a wider box, and that column one wider than a phone's: the
// value is written under the station's name there
const placeColumns = computed(() => correction.value ? 'hidden @2xl:table-cell' : 'hidden @md:table-cell')
const placeLine = computed(() => correction.value ? '@2xl:hidden' : '@md:hidden')
/** The header of the readings: beside those brought to the elevation they are the ones at the station, which of an observation are measured */
const readingHeader = computed(() => correction.value && !FORECASTS.includes(String(props.query.network)) ? t('estimateMap.measured') : t('estimateMap.value'))
const atText = (value: number | null) => `${t('estimateMap.atColumn', { height: heightText(height.value) })}${t('common.colon')} ${valueText(value)}`

const rows = computed(() => (shown.value?.stations ?? []).map((station, slot) => ({ station, slot, name: station.name || station.id, role: roleText(station), brought: atHeight(station) })))

/** The stations the map can place, as it takes them */
const mapStations = computed(() => (shown.value?.stations ?? []).flatMap((station): LiveStation[] => station.latitude === null || station.longitude === null
  ? []
  : [{ id: station.id, name: station.name || station.id, latitude: station.latitude, longitude: station.longitude, elevation: station.elevation, distance: station.distance! }]))

const view = computed((): Pick<DayView, 'rows' | 'shares'> => {
  const stations = shown.value?.stations ?? []
  const tableRows = mapStations.value.map((station): TableRow => {
    const slot = stations.findIndex(other => other.id === station.id)
    const of = stations[slot]!
    const role = of.taken && props.mode === 'interpolation' && of.weight !== null ? t('estimateMap.weightOf', { weight: weightText(of.weight) }) : roleText(of)
    return { station, slot, value: of.reading, role, used: of.taken, leftOut: false }
  })
  // the lines to the stations taken: as thick as the weight, and one width where there is none to draw by
  const shares = stations.filter(station => station.taken).map(station => ({ id: station.id, weight: props.mode === 'summary' ? 0.2 : station.weight ?? 0.1 }))
  return { rows: tableRows, shares }
})

/** Why there is no value, or what the value is beyond the weighted readings: only what the answer and the readings show */
const notes = computed(() => {
  const of = shown.value
  if (!of)
    return []
  const list: string[] = []
  const { row: at, stations } = of
  // the estimate's readings are gone from a forecast: the run they were of has been replaced, and the answer of no rows names no run
  const gone = at.value !== null && FORECASTS.includes(String(props.query.network)) && stations.some(station => station.taken && station.reading === null)
  if (gone)
    list.push(t('estimateMap.runGone'))
  else if (of.newerRun)
    list.push(t('estimateMap.newerRun'))
  if (at.value === null) {
    // where no station shown has a reading, nothing says that they fail to surround the point, or that the summary has one
    const why = !stations.length
      // no time of the answer took a station, so nothing here says why
      ? 'estimateMap.noValueAnywhere'
      : stations.every(station => station.reading === null)
        ? 'estimateMap.noValueShown'
        : props.mode === 'summary' ? 'estimateMap.noValueSummary' : 'estimateMap.noValueInterpolation'
    list.push(t(why))
    if (stations.length)
      list.push(t('estimateMap.otherStations'))
    return list
  }
  const taken = stations.filter(station => station.taken)
  if (props.mode === 'interpolation' && taken.length === 1)
    list.push(t('estimateMap.alone'))
  if (props.mode === 'interpolation' && taken.some(station => station.weight === null))
    list.push(t('estimateMap.noWeights'))
  if (zeroedByRule(props.mode, at, stations))
    list.push(t('estimateMap.zeroed'))
  if (corrected.value) {
    const at = heightText(height.value)
    const by = correction.value
    if (!by)
      list.push(t('estimateMap.atHeightUnshown', { height: at }))
    else if (by.kind === 'barometric')
      list.push(t('estimateMap.atHeightPressure', { height: at }))
    else
      list.push(t('estimateMap.atHeightRate', { height: at, rate: `${measureText(by.perMetre * 100)} ${unit.value}` }))
  }
  return list
})

const mapWords = computed(() => ({
  map: t('estimateMap.resultMap'),
  point: t('estimateMap.point'),
  weight: '',
  zoomIn: t('mapTool.zoomIn'),
  zoomOut: t('mapTool.zoomOut'),
}))
const marks = (slot: number) => stationMarkSvg(slot, isDark.value, 14)

/** What a screen reader hears once a time's stations are there */
const announced = computed(() => {
  const of = shown.value
  if (busy.value)
    return t('estimateMap.loading')
  if (!of)
    return ''
  return t('estimateMap.announce', { time: whenText(of.row), value: valueText(of.row.value), count: of.stations.filter(station => station.taken).length })
})
</script>

<template>
  <div class="space-y-3" data-testid="estimate-map">
    <UButton
      :label="open ? t('estimateMap.hideStations') : t('estimateMap.showStations')"
      icon="i-ph-map-trifold"
      :trailing-icon="open ? 'i-ph-caret-up' : 'i-ph-caret-down'"
      variant="subtle"
      color="neutral"
      block
      size="sm"
      :aria-expanded="open"
      :aria-controls="open ? `${id}-panel` : undefined"
      data-testid="estimate-map-toggle"
      @click="open = !open"
    />

    <UCard v-if="open && row" :id="`${id}-panel`" :ui="{ body: 'space-y-3 p-3 sm:p-4' }" role="region" :aria-label="t('estimateMap.showStations')">
      <div class="flex flex-wrap items-end gap-x-4 gap-y-2">
        <UFormField v-if="parameterItems.length > 1" :label="t('estimateMap.parameter')" class="min-w-0 grow">
          <USelect :model-value="key" :items="parameterItems" class="w-full" data-testid="estimate-map-parameter" @update:model-value="chosenKey = String($event)" />
        </UFormField>
        <UFormField :label="t('estimateMap.goTo')">
          <UInput
            type="date"
            :model-value="typedDay"
            :min="rowsOfKey[0]?.timestamp.slice(0, 10)"
            :max="rowsOfKey.at(-1)?.timestamp.slice(0, 10)"
            data-testid="estimate-map-day"
            @update:model-value="typedDay = String($event)"
            @focus="typing = true"
            @blur="leaveDay"
            @change="goToDay(($event.target as HTMLInputElement).value)"
          />
        </UFormField>
      </div>

      <div class="flex items-center gap-2">
        <UButton icon="i-ph-caret-left" :aria-label="t('estimateMap.previous')" color="neutral" variant="outline" :disabled="index === 0" data-testid="estimate-map-previous" @click="step(-1, $event)" />
        <div class="min-w-0 grow text-center">
          <p class="text-sm font-semibold tabular-nums break-words" data-testid="estimate-map-time">
            {{ whenText(row) }}
          </p>
          <input
            ref="slider"
            type="range"
            min="0"
            :max="rowsOfKey.length - 1"
            :value="index"
            class="w-full accent-primary-600"
            :aria-label="t('estimateMap.time')"
            :aria-valuetext="whenText(row)"
            data-testid="estimate-map-slider"
            @input="choose(Number(($event.target as HTMLInputElement).value))"
          >
        </div>
        <UButton icon="i-ph-caret-right" :aria-label="t('estimateMap.next')" color="neutral" variant="outline" :disabled="index >= rowsOfKey.length - 1" data-testid="estimate-map-next" @click="step(1, $event)" />
      </div>

      <p role="status" class="sr-only">
        {{ announced }}
      </p>
      <div v-if="failed" ref="notice" role="alert" class="flex flex-wrap items-center gap-3 text-sm text-error">
        <span>{{ t('estimateMap.failed') }}</span>
        <UButton :label="t('common.retry')" icon="i-ph-arrow-clockwise" size="sm" color="neutral" variant="outline" @click="load()" />
      </div>
      <p v-if="busy" class="flex items-center gap-2 text-sm text-muted" aria-hidden="true">
        <UIcon name="i-ph-circle-notch" class="motion-safe:animate-spin shrink-0" />
        {{ t('estimateMap.loading') }}
      </p>

      <div v-if="shown" class="@container" :class="{ 'opacity-60': busy }">
        <div class="grid gap-3 @3xl:grid-cols-2">
          <div class="h-72 @3xl:h-full @3xl:min-h-80 overflow-hidden rounded-lg border border-default">
            <LiveEstimateMap :request="{ mode, ...point }" :stations="mapStations" :view="view" :reach="false" :words="mapWords" read-only />
          </div>
          <div class="@container min-w-0 space-y-2">
            <table class="w-full text-sm" data-testid="estimate-map-table">
              <caption class="sr-only">
                {{ t('estimateMap.caption', { time: whenText(shown.row) }) }}
              </caption>
              <thead class="text-left text-muted">
                <tr class="border-b border-default">
                  <th scope="col" class="py-1 pe-2 font-medium">
                    {{ t('estimateMap.station') }}
                  </th>
                  <th scope="col" :class="placeColumns" class="py-1 pe-2 font-medium">
                    {{ t('estimateMap.distance') }}
                  </th>
                  <th scope="col" :class="placeColumns" class="py-1 pe-2 font-medium">
                    {{ t('estimateMap.height') }}
                  </th>
                  <th scope="col" class="py-1 pe-2 font-medium">
                    {{ readingHeader }}
                  </th>
                  <th v-if="correction" scope="col" class="hidden @md:table-cell py-1 pe-2 font-medium">
                    {{ t('estimateMap.atColumn', { height: heightText(height) }) }}
                  </th>
                  <th scope="col" class="py-1 font-medium break-words hyphens-auto">
                    {{ mode === 'summary' ? t('estimateMap.inSummary') : t('estimateMap.weight') }}
                  </th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="item in rows" :key="item.station.id" class="border-b border-default align-top" :class="{ 'text-muted': !item.station.taken }">
                  <th scope="row" class="py-1 pe-2 text-left font-normal break-words hyphens-auto">
                    <!-- eslint-disable-next-line vue/no-v-html -- a fixed shape and colour of the app -->
                    <span class="me-1 inline-block align-middle" v-html="marks(item.slot)" />{{ item.name }}
                    <span class="block text-xs text-muted" :class="placeLine">{{ distanceText(item.station.distance) }}, {{ heightText(item.station.elevation) }}</span>
                    <span v-if="correction" class="block text-xs tabular-nums @md:hidden">{{ atText(item.brought) }}</span>
                  </th>
                  <td :class="placeColumns" class="py-1 pe-2 whitespace-nowrap tabular-nums">
                    {{ distanceText(item.station.distance) }}
                  </td>
                  <td :class="placeColumns" class="py-1 pe-2 whitespace-nowrap tabular-nums">
                    {{ heightText(item.station.elevation) }}
                  </td>
                  <td class="py-1 pe-2 whitespace-nowrap tabular-nums">
                    {{ valueText(item.station.reading) }}
                  </td>
                  <td v-if="correction" class="hidden @md:table-cell py-1 pe-2 whitespace-nowrap tabular-nums" data-testid="estimate-map-brought">
                    {{ valueText(item.brought) }}
                  </td>
                  <td class="py-1 tabular-nums">
                    {{ item.role }}
                  </td>
                </tr>
                <tr class="font-semibold align-top">
                  <th scope="row" class="py-1 pe-2 text-left">
                    {{ mode === 'summary' ? t('explorer.modeSummary') : t('estimateMap.estimate') }}
                    <span v-if="correction" class="block text-xs tabular-nums @md:hidden">{{ atText(shown.row.value) }}</span>
                  </th>
                  <td :class="placeColumns" />
                  <td :class="placeColumns" />
                  <!-- the estimate is of the values at the elevation, not of those at the stations -->
                  <td class="py-1 pe-2 whitespace-nowrap tabular-nums" :data-testid="correction ? undefined : 'estimate-map-value'">
                    {{ correction ? '' : valueText(shown.row.value) }}
                  </td>
                  <td v-if="correction" class="hidden @md:table-cell py-1 pe-2 whitespace-nowrap tabular-nums" data-testid="estimate-map-value">
                    {{ valueText(shown.row.value) }}
                  </td>
                  <td />
                </tr>
              </tbody>
            </table>
            <ul v-if="notes.length" class="space-y-1 text-sm text-muted" data-testid="estimate-map-notes">
              <li v-for="note in notes" :key="note">
                {{ note }}
              </li>
            </ul>
            <p v-if="mode === 'interpolation'" class="text-sm">
              <NuxtLink :to="localePath(METHOD)" class="underline underline-offset-2 text-primary-700 dark:text-primary-400">
                {{ t('estimateMap.method') }}
              </NuxtLink>
            </p>
          </div>
        </div>
      </div>
    </UCard>
  </div>
</template>
