<script setup lang="ts">
import type { Comparison } from '~/utils/live-compare'
import type { EstimateAnswer, LiveData, LiveMode, LiveParameter, LivePlace, LiveRequest, LiveStation, ValuesAnswer } from '~/utils/live-estimate'
import { useIntersectionObserver } from '@vueuse/core'
import LiveEstimateNotLoaded from '~/components/LiveEstimateNotLoaded.vue'
import recorded from '~/data/live-estimate-example.json'
import { API_FETCH } from '~/utils/api-answer'
import { compare, compareRequest, differenceText, meanDifference } from '~/utils/live-compare'
import {
  dayText,
  dayView,
  distanceText,
  estimateRequest,
  firstDayOf,
  formOf,
  heightText,
  LIVE_PARAMETERS,
  LIVE_PLACES,
  liveData,
  liveExplorerAddress,
  MAX_DAYS,
  PARAMETER_LABELS,
  PLACE_DAYS,
  readForm,
  takenIds,
  valuesRequest,
  valueText,
} from '~/utils/live-estimate'
import { stationMarkSvg } from '~/utils/live-estimate-marks'
import { safeHref } from '~/utils/provider-credit'
import { failureOfRead } from '~/utils/request-error'
import { withinDeadline } from '~/utils/within-deadline'

// The live example of interpolation and summary on a page of the documentation (GH-5175), which `<!-- live-estimate <mode> -->` of a page
// becomes (`modules/docs/convert.ts`; the table between the marks is what GitHub and the served Markdown show). It opens with a recorded answer
// (`app/data/live-estimate-example.json`, `scripts/record-live-estimate.mjs`) and asks the API only when the reader changes something: two requests
// for each change, the estimate and the stations' readings (a third where a summary took a station beyond the nearest five). The server draws it
// with its table, so it is read without JavaScript; the map and the chart, with Leaflet and ECharts, are fetched when they come into view, into
// boxes of their own height. A station of an interpolation, clicked on the map or in the table, is compared with an estimate made without it
// (GH-5196): one request for the readings of every station within reach of it, and the rest in the browser (`live-compare.ts`).

const props = defineProps<{ mode: string }>()

const LiveEstimateMap = defineAsyncComponent({ loader: () => import('~/components/LiveEstimateMap.vue'), errorComponent: LiveEstimateNotLoaded })
const LiveEstimateChart = defineAsyncComponent({ loader: () => import('~/components/LiveEstimateChart.vue'), errorComponent: LiveEstimateNotLoaded })

// the documentation is English, so the words are here, not in `t()`
const initialMode: LiveMode = props.mode === 'summary' ? 'summary' : 'interpolation'
const MODES = [{ value: 'interpolation' as const, label: 'Interpolation' }, { value: 'summary' as const, label: 'Summary' }]
const PARAMETERS = LIVE_PARAMETERS.map(value => ({ value, label: PARAMETER_LABELS[value] }))
const WORDS = {
  section: 'Live example of interpolation and summary',
  hint: 'Pick a place, or click anywhere on the map in Germany.',
  places: 'Places',
  own: 'Your own point',
  weights: 'How the weights are made',
  mode: 'Method',
  settings: 'Change the example',
  update: 'Update',
  centre: 'Use the centre of the map',
  explorer: 'Open in Explorer',
  retry: 'Retry',
  compare: 'Click a station, here or on the map, to compare it with an estimate made without it.',
  incomplete: 'Not all readings around the station could be loaded, so there is no estimate.',
  legend: 'Legend of the chart',
}
const MAP_WORDS = { map: 'Map of the point and the stations. Arrow keys move it, plus and minus zoom.', point: 'The point asked for', weight: 'weight' }
/** The height a point is given where station pressure needs one and the reader has named none */
const PRESSURE_HEIGHT = '120'
const METHOD = '/docs/usage/interpolation/method#which-stations-are-used'
const COUNTS = ['Three', 'Four', 'Five', 'Six', 'Seven', 'Eight', 'Nine', 'Ten', 'Eleven', 'Twelve']

type Filled = { height: string, at: string, by: 'pressure' | 'place' } | null
/** A height the page filled in: for pressure, which goes when pressure does, or for a place. Either is of the point it was filled in at */
let filled: Filled = null

interface Shown {
  request: LiveRequest
  data: LiveData
  recorded?: boolean
  /** Set where the answer compares a station: the comparison, and what it was made of */
  comparison?: Comparison
  answer?: ValuesAnswer
  /**
   * The height's box when this was asked for, which the request does not tell: precipitation takes no height, but the box keeps one, hidden,
   * for the next quantity. None for a recorded answer, whose request says it
   */
  box?: HeightBox
}
interface HeightBox { elevation: string, filled: Filled }

const examples = recorded as unknown as Record<LiveMode, { request: LiveRequest, estimate: EstimateAnswer, values: ValuesAnswer }>
function exampleOf(mode: LiveMode): Shown {
  const example = examples[mode]
  return { request: example.request, data: liveData(example.estimate, example.values), recorded: true }
}

const shown = shallowRef<Shown>(exampleOf(initialMode))
/** True until the reader has changed the request: the recorded answers are shown, and switching between them asks nothing */
const pristine = ref(true)
const mode = ref<LiveMode>(initialMode)
const parameter = ref<LiveParameter>(shown.value.request.parameter)
const form = reactive(formOf(shown.value.request))
const date = ref(firstDayOf(shown.value.data, shown.value.request))
const invalid = ref('')
const busy = ref(false)
const failure = ref('')
/** The request that failed, which Retry asks again */
let failed: (() => void) | null = null
let controller: AbortController | undefined

/** The station being compared, from the click on it: an answer for it may still be on its way */
const target = shallowRef<LiveStation | null>(null)
/** The last answer of a point shown before a comparison, and its day, which the way back restores */
let before: { shown: Shown, date: string } | null = null
/** True once the page runs: a station's name is a button only where a click on it does something */
const interactive = ref(false)
onMounted(() => interactive.value = true)

/** True where a station of what is shown can be compared: an interpolation, and the method chosen is still it */
const comparable = computed(() => interactive.value && mode.value === 'interpolation' && shown.value.request.mode === 'interpolation')

/** The station compared whose comparison is drawn, is the one chosen and has no failed request: a click on it has nothing to do */
const current = computed(() => {
  const id = shown.value.comparison?.station.id
  return id !== undefined && target.value?.id === id && !failure.value ? id : undefined
})

const view = computed(() => dayView(shown.value.data, shown.value.request, date.value))
const dates = computed(() => shown.value.data.estimates.map(row => row.date))
const dayIndex = computed(() => Math.max(0, dates.value.indexOf(date.value)))
function slide(event: Event) {
  date.value = dates.value[Number((event.target as HTMLInputElement).value)] ?? date.value
}
const hasValues = computed(() => shown.value.data.estimates.some(row => row.value !== null))
/** True where there is something to show beside the map: an answer with a value, or the stations within reach of a point without one */
const hasStations = computed(() => hasValues.value || shown.value.data.stations.length > 0)
/** Why there is no value, in the words of the example where it knows the reason; `summary` offers the other method */
const whyNothing = computed(() => {
  const { warningCodes, warnings } = shown.value.data
  if (warningCodes.includes('point-not-surrounded'))
    return { text: 'No value: the weather stations within reach that have a value do not surround this point, so there is nothing to interpolate between.', summary: shown.value.request.mode === 'interpolation' }
  if (warningCodes.includes('no-station-within-distance'))
    return { text: 'No value: no station of the German Weather Service with data for these days is near enough to this point. Pick a place, or click inside Germany.', summary: false }
  return { text: `The API gave no value for this request. ${warnings.join(' ')}`, summary: false }
})
const license = computed(() => shown.value.data.license)

function show(next: Shown) {
  const keep = next.data.estimates.some(row => row.date === date.value) && shown.value.request.mode === next.request.mode
  shown.value = next
  if (!keep)
    date.value = firstDayOf(next.data, next.request)
}

function give(error: unknown): string {
  const read = failureOfRead(error)
  if (read.kind === 'backendDetail')
    return `The request failed (${read.status}): ${read.detail}`
  if (read.kind === 'backend')
    return `The request failed (${read.status} ${read.statusText}).`
  return 'The API did not answer.'
}

const heightBox = (): HeightBox => ({ elevation: String(form.elevation), filled })
/** The boxes as they were for an answer */
function boxesOf({ request, box }: Shown) {
  filled = box?.filled ?? null
  Object.assign(form, formOf(request), box && { elevation: box.elevation })
}

/** Ask for `request`, or with a station for the comparison of it, which `request` is the interpolation at */
async function ask(request: LiveRequest, station: LiveStation | null = null, box = heightBox()) {
  controller?.abort()
  const own = new AbortController()
  controller = own
  busy.value = true
  function get<T>({ path, query }: { path: string, query: Record<string, string> }): Promise<T> {
    return withinDeadline((deadline) => {
      // given up by the reader's next change, or by the wait (`AbortSignal.any` is too young for some browsers still in use)
      const either = new AbortController()
      for (const signal of [own.signal, deadline])
        signal.addEventListener('abort', () => either.abort(), { once: true })
      return $fetch<T>(path, { query, signal: either.signal, ...API_FETCH })
    }) as Promise<T>
  }
  try {
    let next: Shown
    let estimate: EstimateAnswer
    let values: ValuesAnswer | null = null
    if (station) {
      values = await get<ValuesAnswer>(compareRequest(request))
      if (own.signal.aborted)
        return
      const comparison = compare(request, station, values)
      if (!comparison) {
        failed = () => ask(request, station, box)
        failure.value = WORDS.incomplete
        return
      }
      next = { request, data: comparison.data, comparison, answer: values }
    }
    else if (request.mode === 'summary') {
      // the nearest stations are not the answer's to say, so they are asked for beside it
      ;[estimate, values] = await Promise.all([get<EstimateAnswer>(estimateRequest(request)), get<ValuesAnswer>(valuesRequest(request, []))])
      // where the nearest all had gaps, the summary took one farther off, whose readings are asked for by its id
      const read = new Set((values.stations ?? []).map(station => station.station_id))
      const missing = takenIds(estimate).filter(id => !read.has(id))
      if (missing.length && !own.signal.aborted) {
        const more = await get<ValuesAnswer>(valuesRequest({ ...request, mode: 'interpolation' }, missing))
        values = { ...values, values: [...values.values, ...more.values] }
      }
    }
    else {
      estimate = await get<EstimateAnswer>(estimateRequest(request))
      const ids = takenIds(estimate)
      // where no day has a value, the stations within reach are shown, unless the answer says there is none
      const inReach = !ids.length && estimate.values.every(row => row.value === null)
        && !estimate.metadata?.warnings?.some(warning => warning.code === 'no-station-within-distance')
      if ((ids.length || inReach) && !own.signal.aborted)
        values = await get<ValuesAnswer>(valuesRequest(request, ids))
    }
    if (own.signal.aborted)
      return
    next ??= { request, data: liveData(estimate!, values) }
    show({ ...next, box })
    failed = null
    failure.value = ''
  }
  catch (error) {
    // one that was overtaken says nothing: its successor does
    if (own.signal.aborted)
      return
    failed = () => ask(request, station, box)
    failure.value = give(error)
  }
  finally {
    if (controller === own)
      busy.value = false
  }
}

const settings = useTemplateRef<HTMLDetailsElement>('settings')

/** The reader changed the request: ask for it, or say why the boxes name none */
function submit() {
  pristine.value = false
  leaveHeight()
  const read = readForm(form, mode.value, parameter.value)
  // another point than the station's ends the comparison of it
  if (target.value && !('error' in read) && (read.request.latitude !== target.value.latitude || read.request.longitude !== target.value.longitude))
    target.value = null
  if ('error' in read) {
    invalid.value = read.error
    // the message stands with the boxes, which may be folded: a click on the map or the switch of the method gets here too
    if (settings.value)
      settings.value.open = true
    // nothing older is to arrive, or be retried, under controls that now say something else
    controller?.abort()
    busy.value = false
    failure.value = ''
    return
  }
  invalid.value = ''
  // another request than the one that failed
  failure.value = ''
  const { comparison, answer, request } = shown.value
  // another height alone is worked out from the readings at hand
  if (comparison && answer && comparison.station.id === target.value?.id && request.elevation !== read.request.elevation
    && JSON.stringify(compareRequest(request)) === JSON.stringify(compareRequest(read.request))) {
    const next = compare(read.request, comparison.station, answer)
    if (next) {
      controller?.abort()
      busy.value = false
      // the answer at hand is the one asked for: a failure of another is moot
      show({ request: read.request, data: next.data, comparison: next, answer, box: heightBox() })
      return
    }
  }
  void ask(read.request, target.value)
}

/** Whether the boxes still say what is shown: nothing typed that switching would throw away */
function untouched(): boolean {
  const said = formOf(shown.value.request)
  return (Object.keys(said) as (keyof typeof said)[]).every(key => String(form[key]) === said[key])
}

function chooseMode(value: LiveMode) {
  // the control also tells a press of the choice already made
  if (value === mode.value)
    return
  // the comparison is of an interpolation: the other method starts from the point the reader had
  if (target.value)
    goBack()
  mode.value = value
  invalid.value = ''
  if (pristine.value && untouched()) {
    show(exampleOf(value))
    Object.assign(form, formOf(shown.value.request))
    return
  }
  submit()
}

/** The place the point is at, which is marked as pressed until the point is moved */
const place = computed(() => LIVE_PLACES.find(p => Number(form.latitude) === p.latitude && Number(form.longitude) === p.longitude))
/** Where the way back leads, by the name of its button */
const backName = computed(() => {
  if (!target.value && !shown.value.comparison)
    return ''
  const request = before?.shown.request
  const from = request && LIVE_PLACES.find(p => p.latitude === request.latitude && p.longitude === request.longitude)
  return `Back to ${from?.name ?? 'your point'}`
})

const pointText = () => `${form.latitude} ${form.longitude}`
/** Take back the height of the place left behind, which is not the new point's */
function leaveHeight() {
  if (!filled || form.elevation !== filled.height || pointText() === filled.at)
    return
  form.elevation = parameter.value === 'pressure_air_site_mean' ? PRESSURE_HEIGHT : ''
  filled = form.elevation ? { height: form.elevation, at: pointText(), by: 'pressure' } : null
}
function chooseParameter(value: LiveParameter) {
  parameter.value = value
  if (value === 'pressure_air_site_mean' && form.elevation === '') {
    form.elevation = String(place.value?.ground ?? PRESSURE_HEIGHT)
    filled = { height: form.elevation, at: pointText(), by: 'pressure' }
  }
  else if (value !== 'pressure_air_site_mean' && filled?.by === 'pressure') {
    // a height the reader has typed over the page's stays
    if (form.elevation === filled.height)
      form.elevation = ''
    filled = null
  }
  submit()
}

function choosePlace(chosen: LivePlace) {
  target.value = null
  const recordedPlace = chosen.id === 'frankfurt'
  const days = recordedPlace ? examples[mode.value].request : PLACE_DAYS
  Object.assign(form, { latitude: String(chosen.latitude), longitude: String(chosen.longitude), start: days.start, end: days.end })
  const pressure = parameter.value === 'pressure_air_site_mean'
  const height = chosen.elevation ?? (pressure ? chosen.ground : null)
  form.elevation = height === null ? '' : String(height)
  filled = height === null ? null : { height: form.elevation, at: pointText(), by: chosen.elevation === null ? 'pressure' : 'place' }
  // the recorded answer is at hand, and asked for nothing
  if (recordedPlace && parameter.value === examples[mode.value].request.parameter) {
    controller?.abort()
    busy.value = false
    failure.value = ''
    invalid.value = ''
    pristine.value = true
    show(exampleOf(mode.value))
    return
  }
  submit()
}

const latitudeBox = useTemplateRef<HTMLInputElement>('latitudeBox')
/** Open the boxes at the latitude, which is where a point of one's own is typed */
async function ownPoint() {
  if (settings.value)
    settings.value.open = true
  await nextTick()
  latitudeBox.value?.focus()
}

function pick(latitude: number, longitude: number) {
  form.latitude = String(latitude)
  form.longitude = String(longitude)
  submit()
}

const map = shallowRef<{ centre: () => [number, number] | null }>()
function pickCentre() {
  const centre = map.value?.centre()
  if (centre)
    pick(...centre)
}

onBeforeUnmount(() => controller?.abort())

// the map's box and not the whole example, whose caption and controls stand above the figures
const figures = useTemplateRef<HTMLElement>('figures')
const near = ref(false)
const { stop } = useIntersectionObserver(figures, ([entry]) => {
  if (entry?.isIntersecting) {
    near.value = true
    stop()
  }
}, { rootMargin: '200px' })

// a Retry that works takes its button away: the focus goes on to the line that says what is shown
const notice = useTemplateRef<HTMLElement>('notice')
const status = useTemplateRef<HTMLElement>('status')
useFocusAfterRetry(() => Boolean(failure.value), notice, status)

/** The button in the sentence that says why there is no value goes with that sentence: the focus moves on to the line that says what is shown */
function takeSummary() {
  chooseMode('summary')
  status.value?.focus()
}

/** Compare a station of what is shown with an estimate from the stations around it, at its height, over the days shown */
function compareStation(stationId: string, onMap = false) {
  const { data, request, comparison } = shown.value
  const station = data.stations.find(s => s.id === stationId)
  // one shown or on its way is not asked for again; one whose request failed is
  if (!comparable.value || !station || station.id === current.value || (station.id === target.value?.id && busy.value))
    return
  if (!comparison)
    before = { shown: shown.value, date: date.value }
  // back to the station whose comparison is still drawn, after another's request failed or while it is on its way: nothing to ask
  const drawn = comparison?.station.id === station.id
  target.value = station
  // the boxes say what will be shown: of the comparison drawn what it was asked with, which may be a height the reader typed
  if (drawn) {
    boxesOf(shown.value)
  }
  else {
    Object.assign(form, formOf({ ...request, latitude: station.latitude, longitude: station.longitude, elevation: station.elevation }))
    filled = form.elevation ? { height: form.elevation, at: pointText(), by: 'place' } : null
  }
  parameter.value = request.parameter
  // the name clicked goes with the answer: the focus moves to the line that says what is shown, without a jump away from a map clicked
  status.value?.focus({ preventScroll: onMap })
  if (!drawn)
    return submit()
  controller?.abort()
  busy.value = false
  failure.value = ''
  invalid.value = ''
}

/** Back to the point and the answer the reader had before the first station, which asks nothing */
function goBack() {
  if (!before || !(target.value || shown.value.comparison))
    return
  const { request, recorded: isRecorded } = before.shown
  controller?.abort()
  busy.value = false
  failure.value = ''
  invalid.value = ''
  target.value = null
  mode.value = request.mode
  parameter.value = request.parameter
  boxesOf(before.shown)
  pristine.value = Boolean(isRecorded)
  shown.value = before.shown
  date.value = before.date
  status.value?.focus()
}

const { isDark } = useChartTheme()
const marks = (slot: number) => stationMarkSvg(slot, isDark.value, 14)
const id = useId()

/** The mean absolute difference of a comparison, in words */
const difference = computed(() => {
  const { comparison, data } = shown.value
  const found = comparison && meanDifference(comparison)
  if (!found)
    return null
  const days = data.estimates.length
  // why days are missing is said only where they are
  const over = found.days === days
    ? `over ${days} ${days === 1 ? 'day' : 'days'}`
    : `over the ${found.days === 1 ? 'one' : found.days} of ${days} days that ${found.days === 1 ? 'has' : 'have'} ${comparison.suspect.length ? 'a usable' : 'a'} reading and an estimate`
  return { amount: differenceText(found, data.unit), over }
})
/** What a comparison cannot show, and why */
const gaps = computed(() => {
  const { comparison, data } = shown.value
  if (!comparison)
    return ''
  const { name, id } = comparison.station
  const measured = data.readings[id] ?? {}
  if (!data.estimates.some(row => (measured[row.date] ?? null) !== null))
    return `${name} has no reading of this quantity on these days, so there is nothing to compare with.`
  const { suspect } = comparison
  const doubted = suspect.length
    ? ` A quality check doubts ${name}'s reading on ${suspect.length === 1 ? 'one day' : `${suspect.length} days`}, which the difference leaves out.`
    : ''
  const without = data.estimates.filter(row => row.value === null).length
  if (without === data.estimates.length)
    return `No estimate: the other stations within reach that have a usable reading do not surround ${name}.`
  return `${without ? `No estimate on ${without} of ${data.estimates.length} days: the other stations with a usable reading then do not surround ${name}.` : ''}${doubted}`.trim()
})

const summaryText = computed(() => {
  const { request, comparison } = shown.value
  if (comparison)
    return `${PARAMETER_LABELS[request.parameter]} at ${comparison.station.name}, measured and estimated without it, ${dayText(request.start)} to ${dayText(request.end)}.`
  const height = request.elevation === null ? '' : `, ${request.elevation} m`
  return `${request.mode === 'interpolation' ? 'Interpolation' : 'Summary'} of ${PARAMETER_LABELS[request.parameter].toLowerCase()} at ${request.latitude}° N, ${request.longitude}° E${height}, ${dayText(request.start)} to ${dayText(request.end)}.`
})

const notes = computed(() => {
  const { request, comparison } = shown.value
  const list: string[] = []
  if (comparison) {
    const also = comparison.alsoLeftOut.map(station => station.name)
    list.push(`${comparison.station.name} is left out: ${hasValues.value ? 'the estimate is made from the other stations' : 'only the other stations are used'}.${also.length ? ` Left out as well, as ${also.length === 1 ? 'it' : 'they'} would answer for it: ${also.join(', ')}.` : ''}`)
    if (request.parameter !== 'precipitation_amount' && hasValues.value) {
      list.push(request.elevation === null
        ? 'No height is given: the readings of the other stations are blended as measured.'
        : `The readings of the other stations are as measured; the estimate is brought to ${request.elevation} m.`)
    }
  }
  if (request.mode === 'interpolation' && view.value.taken.length === 1)
    list.push('A station within 1 km of the point answers alone.')
  else if (request.mode === 'interpolation' && view.value.taken.length === 2)
    list.push('The point lies on the line between two stations. The nearer it is to one, the more that station counts.')
  else if (request.mode === 'interpolation' && view.value.taken.length)
    list.push(`${COUNTS[view.value.taken.length - 3] ?? view.value.taken.length} stations surround the point directly. The more of the point's surroundings would otherwise be nearest to a station, the more that station counts.`)
  else if (request.mode === 'summary')
    list.push('The value of each day is that of the nearest station the summary read that has a usable value on it. The stations nearest to the point are shown.')
  if (request.elevation !== null && hasValues.value && !comparison)
    list.push(`The stations' readings are as measured; the ${request.mode === 'summary' ? 'summary' : 'estimate'} is brought to ${request.elevation} m.`)
  if (request.parameter === 'precipitation_amount' && request.mode === 'interpolation')
    list.push('Where the stations that recorded something have less than half of the weight, the estimate is 0.')
  return list
})

const estimateName = computed(() => shown.value.comparison ? 'Estimate without it' : 'Estimate')
const totalName = computed(() => shown.value.request.mode === 'summary' ? 'Summary' : estimateName.value)
const explorer = computed(() => liveExplorerAddress(shown.value.request))
const localePath = useAppLocalePath()
</script>

<template>
  <section class="live-estimate not-prose" :aria-label="WORDS.section" data-testid="live-estimate">
    <form class="live-estimate-controls" novalidate @submit.prevent="submit">
      <SegmentedControl :model-value="mode" :options="MODES" :label="WORDS.mode" @update:model-value="chooseMode" />
      <p class="live-estimate-hint">
        {{ WORDS.hint }}
      </p>
      <div class="live-estimate-buttons" role="group" :aria-label="WORDS.places" data-testid="live-estimate-places">
        <UButton
          v-for="item in LIVE_PLACES"
          :key="item.id"
          :label="item.name"
          size="sm"
          :color="!target && place?.id === item.id ? 'primary' : 'neutral'"
          :variant="!target && place?.id === item.id ? 'solid' : 'outline'"
          :aria-pressed="!target && place?.id === item.id"
          @click="choosePlace(item)"
        />
        <UButton
          :label="WORDS.own"
          icon="i-ph-map-pin"
          size="sm"
          :color="target || place ? 'neutral' : 'primary'"
          :variant="target || place ? 'outline' : 'solid'"
          :aria-pressed="!target && !place"
          @click="ownPoint"
        />
      </div>
      <details ref="settings" class="live-estimate-settings" data-testid="live-estimate-settings">
        <summary>{{ WORDS.settings }}</summary>
        <div class="live-estimate-settings-body">
          <div class="live-estimate-fields">
            <label class="live-estimate-wide" :for="`${id}-parameter`">
              <span>Quantity</span>
              <select :id="`${id}-parameter`" :value="parameter" @change="chooseParameter(($event.target as HTMLSelectElement).value as LiveParameter)">
                <option v-for="item in PARAMETERS" :key="item.value" :value="item.value">{{ item.label }}</option>
              </select>
            </label>
            <label :for="`${id}-latitude`">
              <span>Latitude</span>
              <input :id="`${id}-latitude`" ref="latitudeBox" v-model="form.latitude" inputmode="decimal" autocomplete="off">
            </label>
            <label :for="`${id}-longitude`">
              <span>Longitude</span>
              <input :id="`${id}-longitude`" v-model="form.longitude" inputmode="decimal" autocomplete="off">
            </label>
            <label v-show="parameter !== 'precipitation_amount'" class="live-estimate-wide" :for="`${id}-elevation`">
              <span>Height (m){{ parameter === 'pressure_air_site_mean' ? '' : ', optional' }}</span>
              <input :id="`${id}-elevation`" v-model="form.elevation" inputmode="decimal" autocomplete="off">
            </label>
            <label :for="`${id}-start`">
              <span>First day</span>
              <input :id="`${id}-start`" v-model="form.start" type="date">
            </label>
            <label :for="`${id}-end`">
              <span>Last day</span>
              <input :id="`${id}-end`" v-model="form.end" type="date">
            </label>
          </div>
          <p class="text-muted m-0 text-xs">
            At most {{ MAX_DAYS }} days.
          </p>
          <div class="live-estimate-buttons">
            <UButton type="submit" :label="WORDS.update" icon="i-ph-arrow-clockwise" size="sm" data-testid="live-estimate-update" />
            <UButton :label="WORDS.centre" icon="i-ph-crosshair" size="sm" color="neutral" variant="outline" data-testid="live-estimate-centre" :disabled="!map" @click="pickCentre" />
          </div>
          <p v-if="invalid" class="text-error text-sm" role="alert" data-testid="live-estimate-invalid">
            {{ invalid }}
          </p>
        </div>
      </details>
    </form>

    <div v-if="failure" ref="notice" class="live-estimate-failure" role="alert" data-testid="live-estimate-error">
      <p>{{ failure }} The last answer stays below.</p>
      <UButton :label="WORDS.retry" icon="i-ph-arrow-clockwise" size="sm" color="neutral" variant="outline" @click="failed?.()" />
    </div>

    <UButton
      v-if="backName"
      :label="backName"
      icon="i-ph-arrow-left"
      size="sm"
      color="neutral"
      variant="outline"
      class="self-start"
      data-testid="live-estimate-back"
      @click="goBack"
    />

    <p ref="status" class="live-estimate-status" :class="{ 'live-estimate-status-tight': !hasValues }" tabindex="-1" role="status" data-testid="live-estimate-status">
      <!-- the sentence keeps its lines while it is asked anew, so that nothing below moves -->
      <span :class="{ invisible: busy }">{{ shown.recorded ? 'Recorded example. ' : '' }}{{ summaryText }}</span>
      <span v-if="busy">Asking the API …</span>
      <!-- the difference and the gaps stand below the chart: said here as well, so that a screen reader hears them with the answer -->
      <span v-if="!busy && shown.comparison" class="sr-only">{{ difference ? `The estimate is ${difference.amount}, ${difference.over}.` : '' }} {{ gaps }}</span>
    </p>
    <p v-if="!hasValues && !shown.comparison" class="live-estimate-nothing text-sm" data-testid="live-estimate-empty">
      {{ whyNothing.text }}
      <template v-if="whyNothing.summary">
        <button type="button" class="live-estimate-inline" @click="takeSummary">
          Summary
        </button> takes the nearest station instead.
      </template>
    </p>

    <div class="live-estimate-figures" :class="{ 'opacity-60': busy }">
      <div ref="figures" class="live-estimate-mapbox">
        <LiveEstimateMap v-if="near" ref="map" :request="shown.request" :stations="shown.data.stations" :view="view" :reach="!hasValues" :compared="shown.comparison?.station.id" :comparable="comparable" :current="current" :words="MAP_WORDS" @pick="pick" @compare="compareStation($event, true)" />
      </div>
      <ul v-if="hasStations" class="live-estimate-legend" :aria-label="WORDS.legend" data-testid="live-estimate-legend">
        <!-- a comparison's chart has two lines, the measured and the estimated -->
        <li v-for="row in shown.comparison ? view.rows.slice(0, 1) : view.rows" :key="row.station.id">
          <!-- eslint-disable-next-line vue/no-v-html -- a fixed shape and colour of the app -->
          <span class="live-estimate-swatch" v-html="marks(row.slot)" />{{ shown.comparison ? `Measured at ${row.station.name}` : row.station.name }}
        </li>
        <li v-if="hasValues">
          <span class="live-estimate-line" aria-hidden="true" />{{ shown.request.mode === 'summary' ? 'Summary, marked as the station taken' : estimateName }}
        </li>
      </ul>
      <div v-if="hasStations" class="live-estimate-chartbox">
        <LiveEstimateChart v-if="near && dates.length" :request="shown.request" :data="shown.data" :date="date" :compared="shown.comparison?.station.id" @select="date = $event" />
      </div>
      <div v-if="shown.comparison" class="live-estimate-difference" data-testid="live-estimate-difference">
        <p v-if="difference">
          The estimate is <strong>{{ difference.amount }}</strong>, {{ difference.over }}.
        </p>
        <p v-if="gaps">
          {{ gaps }}
        </p>
      </div>
    </div>

    <label v-if="dates.length && hasStations" :for="`${id}-day`" class="live-estimate-day">
      <span>Day shown: <strong data-testid="live-estimate-date">{{ dayText(date) }}</strong></span>
      <input :id="`${id}-day`" type="range" min="0" :max="dates.length - 1" :value="dayIndex" :aria-valuetext="dayText(date)" @input="slide">
    </label>

    <p v-if="comparable && hasStations" class="live-estimate-hint" data-testid="live-estimate-compare-hint">
      {{ WORDS.compare }}
    </p>

    <div v-if="hasStations" class="live-estimate-tablebox">
      <table data-testid="live-estimate-table">
        <caption class="sr-only">
          Stations on {{ dayText(date) }}
        </caption>
        <thead>
          <tr>
            <th scope="col">
              Station
            </th>
            <th scope="col" class="live-estimate-aside">
              Distance
            </th>
            <th scope="col" class="live-estimate-aside">
              Height
            </th>
            <th scope="col">
              Value
            </th>
            <th scope="col">
              {{ shown.request.mode === 'interpolation' ? 'Weight' : 'In the summary' }}
            </th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in view.rows" :key="row.station.id" :class="{ 'live-estimate-used': row.used }">
            <th scope="row">
              <!-- eslint-disable-next-line vue/no-v-html -- a fixed shape and colour of the app -->
              <span class="live-estimate-swatch" v-html="marks(row.slot)" /><button
                v-if="comparable && row.station.id !== current"
                type="button"
                class="live-estimate-station"
                :aria-label="`${row.station.name}: compare with an estimate made without it`"
                @click="compareStation(row.station.id)"
              >
                {{ row.station.name }}
              </button><template v-else>
                {{ row.station.name }}
              </template>
              <span class="live-estimate-under">{{ distanceText(row.station.distance) }}, {{ heightText(row.station.elevation) }}</span>
            </th>
            <td class="live-estimate-aside">
              {{ distanceText(row.station.distance) }}
            </td>
            <td class="live-estimate-aside">
              {{ heightText(row.station.elevation) }}
            </td>
            <td class="live-estimate-number">
              {{ valueText(row.value, shown.data.unit) }}
            </td>
            <td>{{ row.role }}</td>
          </tr>
          <tr class="live-estimate-total">
            <th scope="row">
              <span class="live-estimate-swatch live-estimate-ink" aria-hidden="true" />{{ totalName }}
            </th>
            <td class="live-estimate-aside" />
            <td class="live-estimate-aside" />
            <td class="live-estimate-number" data-testid="live-estimate-value">
              {{ valueText(view.estimate, shown.data.unit) }}
            </td>
            <td />
          </tr>
        </tbody>
      </table>
    </div>

    <ul class="live-estimate-notes">
      <li v-for="note in notes" :key="note">
        {{ note }}
      </li>
      <li v-if="shown.request.mode === 'interpolation' && view.taken.length > 1">
        <ULink :to="localePath(METHOD)" class="underline underline-offset-2">
          {{ WORDS.weights }}
        </ULink>
      </li>
    </ul>
    <p class="text-muted text-xs" data-testid="live-estimate-credit">
      {{ shown.data.attribution }}<template v-if="license">
        {{ ', ' }}<a v-if="safeHref(license.url)" :href="license.url" target="_blank" rel="noopener" class="underline underline-offset-2">{{ license.name }}</a><span v-else>{{ license.name }}</span>
      </template>. {{ shown.data.processingNote }}
    </p>
    <!-- the Explorer cannot leave a station out, so a comparison has no address there -->
    <p v-if="!shown.comparison" class="live-estimate-more">
      <ULink :to="localePath(explorer)" class="underline underline-offset-2" data-testid="live-estimate-explorer">
        {{ WORDS.explorer }}
      </ULink>
    </p>
  </section>
</template>

<style>
.live-estimate {
  margin: 1.5rem 0;
  padding: 1rem;
  border: 1px solid var(--ui-border);
  border-radius: 0.75rem;
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
}
.live-estimate-controls,
.live-estimate-day {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  font-size: 0.875rem;
}
.live-estimate-settings summary {
  cursor: pointer;
  width: fit-content;
  padding: 0.25rem 0;
  font-weight: 600;
}
.live-estimate-settings-body {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  padding-top: 0.5rem;
}
/* what belongs together, the two coordinates and the two days, stands side by side at every width */
.live-estimate-fields {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 0.5rem;
}
.live-estimate-fields label {
  display: flex;
  flex-direction: column;
  justify-content: flex-end;
  gap: 0.25rem;
}
.live-estimate-fields input,
.live-estimate-fields select {
  min-height: 2.25rem;
  min-width: 0;
  width: 100%;
  padding: 0.25rem 0.5rem;
  border-radius: 0.5rem;
  border: 1px solid var(--ui-border-accented);
  background: var(--ui-bg);
  color: var(--ui-text-highlighted);
  font-size: 1rem;
}
.live-estimate-buttons {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
}
.live-estimate-failure {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.5rem;
  padding: 0.5rem 0.75rem;
  border: 1px solid var(--ui-error);
  border-radius: 0.5rem;
  font-size: 0.875rem;
}
.live-estimate-failure p {
  flex: 1 1 16rem;
  margin: 0;
}
.live-estimate-status {
  margin: 0;
  font-size: 0.875rem;
  font-weight: 600;
  display: grid;
  align-content: start;
  min-height: 3rem;
}
/* no value: the sentence that says why stands right under the line */
.live-estimate-status.live-estimate-status-tight {
  min-height: 0;
}
.live-estimate-status > * {
  grid-area: 1 / 1;
}
.live-estimate-hint,
.live-estimate-more {
  margin: 0;
  font-size: 0.875rem;
}
.live-estimate-hint {
  color: var(--ui-text-muted);
}
.live-estimate-nothing {
  margin: 0;
}
.live-estimate-inline {
  cursor: pointer;
  font-weight: 600;
  text-decoration: underline;
  text-underline-offset: 2px;
  color: var(--ui-primary);
}
.live-estimate-figures {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 0.75rem;
}
.live-estimate-wide {
  grid-column: span 2;
}
@media (max-width: 40rem) {
  .live-estimate-fields {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .live-estimate-status {
    min-height: 4.5rem;
  }
}
.live-estimate-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 0.25rem 1rem;
  margin: 0;
  padding: 0;
  list-style: none;
  font-size: 0.8125rem;
}
.live-estimate-line {
  display: inline-block;
  width: 1rem;
  height: 3px;
  margin-right: 0.375rem;
  vertical-align: middle;
  background: var(--ui-text-highlighted);
}
.live-estimate-under {
  display: none;
}
.live-estimate-station {
  cursor: pointer;
  min-height: 1.5rem;
  text-align: left;
  font-weight: inherit;
  text-decoration: underline;
  text-decoration-color: var(--ui-primary);
  text-underline-offset: 3px;
}
.live-estimate-difference {
  font-size: 0.875rem;
}
.live-estimate-difference p {
  margin: 0;
}
.live-estimate-mapbox {
  height: 20rem;
  border-radius: 0.5rem;
  overflow: hidden;
  background: var(--ui-bg-muted);
}
.live-estimate-chartbox {
  height: 18rem;
}
.live-estimate-day input {
  width: 100%;
  min-height: 1.75rem;
  accent-color: var(--ui-primary);
}
.live-estimate-tablebox {
  overflow-x: auto;
}
.live-estimate table {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.875rem;
}
.live-estimate th,
.live-estimate td {
  padding: 0.375rem 0.5rem;
  text-align: left;
  border-bottom: 1px solid var(--ui-border);
  white-space: nowrap;
}
.live-estimate thead th,
.live-estimate-total {
  font-weight: 700;
}
.live-estimate tbody th {
  font-weight: 400;
}
.live-estimate tbody .live-estimate-used th,
.live-estimate tbody .live-estimate-total th {
  font-weight: 700;
}
.live-estimate-swatch {
  display: inline-block;
  width: 14px;
  height: 14px;
  margin-right: 0.375rem;
  vertical-align: -2px;
}
.live-estimate-ink {
  border-radius: 50%;
  background: var(--ui-text-highlighted);
  width: 10px;
  height: 10px;
  margin-left: 2px;
  margin-right: 0.5rem;
  vertical-align: 0;
}
.live-estimate-notes {
  margin: 0;
  padding: 0;
  list-style: none;
  font-size: 0.875rem;
  color: var(--ui-text-muted);
}
/* on a phone the distance and the height stand under the name, so that the value is on the screen */
@media (max-width: 40rem) {
  .live-estimate-aside {
    display: none;
  }
  .live-estimate th,
  .live-estimate td {
    white-space: normal;
    padding-inline: 0.25rem;
  }
  .live-estimate td.live-estimate-number {
    white-space: nowrap;
  }
  .live-estimate-under {
    display: block;
    font-size: 0.75rem;
    font-weight: 400;
    color: var(--ui-text-muted);
  }
}
/* without a script only the table and what it says of itself are of use */
@media (scripting: none) {
  .live-estimate-controls,
  .live-estimate-figures,
  .live-estimate-day {
    display: none;
  }
}
</style>
