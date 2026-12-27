<script setup lang="ts">
import type { EstimateAnswer, LiveData, LiveMode, LiveParameter, LivePlace, LiveRequest, ValuesAnswer } from '~/utils/live-estimate'
import { useIntersectionObserver } from '@vueuse/core'
import LiveEstimateNotLoaded from '~/components/LiveEstimateNotLoaded.vue'
import recorded from '~/data/live-estimate-example.json'
import { API_FETCH } from '~/utils/api-answer'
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
// boxes of their own height.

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
  legend: 'Legend of the chart',
}
/** The height a point is given where station pressure needs one and the reader has named none */
const PRESSURE_HEIGHT = '120'
const METHOD = '/docs/usage/interpolation/method#which-stations-are-used'
const COUNTS = ['Three', 'Four', 'Five', 'Six', 'Seven', 'Eight', 'Nine', 'Ten', 'Eleven', 'Twelve']

interface Shown { request: LiveRequest, data: LiveData, recorded?: boolean }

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
let failed: LiveRequest | null = null
let controller: AbortController | undefined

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

async function ask(request: LiveRequest) {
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
    let estimate: EstimateAnswer
    let values: ValuesAnswer | null = null
    if (request.mode === 'summary') {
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
    show({ request, data: liveData(estimate, values) })
    failed = null
    failure.value = ''
  }
  catch (error) {
    // one that was overtaken says nothing: its successor does
    if (own.signal.aborted)
      return
    failed = request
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
  void ask(read.request)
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

/** A height the page filled in: for pressure, which goes when pressure does, or for a place. Either is of the point it was filled in at */
let filled: { height: string, at: string, by: 'pressure' | 'place' } | null = null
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

const { isDark } = useChartTheme()
const marks = (slot: number) => stationMarkSvg(slot, isDark.value, 14)
const id = useId()

const summaryText = computed(() => {
  const { request } = shown.value
  const height = request.elevation === null ? '' : `, ${request.elevation} m`
  return `${request.mode === 'interpolation' ? 'Interpolation' : 'Summary'} of ${PARAMETER_LABELS[request.parameter].toLowerCase()} at ${request.latitude}° N, ${request.longitude}° E${height}, ${dayText(request.start)} to ${dayText(request.end)}.`
})

const notes = computed(() => {
  const { request } = shown.value
  const list: string[] = []
  if (request.mode === 'interpolation' && view.value.taken.length === 1)
    list.push('A station within 1 km of the point answers alone.')
  else if (request.mode === 'interpolation' && view.value.taken.length === 2)
    list.push('The point lies on the line between two stations. The nearer it is to one, the more that station counts.')
  else if (request.mode === 'interpolation' && view.value.taken.length)
    list.push(`${COUNTS[view.value.taken.length - 3] ?? view.value.taken.length} stations surround the point directly. The more of the point's surroundings would otherwise be nearest to a station, the more that station counts.`)
  else if (request.mode === 'summary')
    list.push('The value of each day is that of the nearest station the summary read that has a usable value on it. The stations nearest to the point are shown.')
  if (request.elevation !== null && hasValues.value)
    list.push(`The stations' readings are as measured; the ${request.mode === 'summary' ? 'summary' : 'estimate'} is brought to ${request.elevation} m.`)
  if (request.parameter === 'precipitation_amount' && request.mode === 'interpolation')
    list.push('Where the stations that recorded something have less than half of the weight, the estimate is 0.')
  return list
})

const totalName = computed(() => shown.value.request.mode === 'summary' ? 'Summary' : 'Estimate')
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
          :color="place?.id === item.id ? 'primary' : 'neutral'"
          :variant="place?.id === item.id ? 'solid' : 'outline'"
          :aria-pressed="place?.id === item.id"
          @click="choosePlace(item)"
        />
        <UButton
          :label="WORDS.own"
          icon="i-ph-map-pin"
          size="sm"
          :color="place ? 'neutral' : 'primary'"
          :variant="place ? 'outline' : 'solid'"
          :aria-pressed="!place"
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
      <UButton :label="WORDS.retry" icon="i-ph-arrow-clockwise" size="sm" color="neutral" variant="outline" @click="failed && ask(failed)" />
    </div>

    <p ref="status" class="live-estimate-status" :class="{ 'live-estimate-status-tight': !hasValues }" tabindex="-1" role="status" data-testid="live-estimate-status">
      <!-- the sentence keeps its lines while it is asked anew, so that nothing below moves -->
      <span :class="{ invisible: busy }">{{ shown.recorded ? 'Recorded example. ' : '' }}{{ summaryText }}</span>
      <span v-if="busy">Asking the API …</span>
    </p>
    <p v-if="!hasValues" class="live-estimate-nothing text-sm" data-testid="live-estimate-empty">
      {{ whyNothing.text }}
      <template v-if="whyNothing.summary">
        <button type="button" class="live-estimate-inline" @click="takeSummary">
          Summary
        </button> takes the nearest station instead.
      </template>
    </p>

    <div class="live-estimate-figures" :class="{ 'opacity-60': busy }">
      <div ref="figures" class="live-estimate-mapbox">
        <LiveEstimateMap v-if="near" ref="map" :request="shown.request" :stations="shown.data.stations" :view="view" :reach="!hasValues" @pick="pick" />
      </div>
      <ul v-if="hasStations" class="live-estimate-legend" :aria-label="WORDS.legend" data-testid="live-estimate-legend">
        <li v-for="row in view.rows" :key="row.station.id">
          <!-- eslint-disable-next-line vue/no-v-html -- a fixed shape and colour of the app -->
          <span class="live-estimate-swatch" v-html="marks(row.slot)" />{{ row.station.name }}
        </li>
        <li v-if="hasValues">
          <span class="live-estimate-line" aria-hidden="true" />{{ shown.request.mode === 'summary' ? 'Summary, marked as the station taken' : 'Estimate' }}
        </li>
      </ul>
      <div v-if="hasStations" class="live-estimate-chartbox">
        <LiveEstimateChart v-if="near && dates.length" :request="shown.request" :data="shown.data" :date="date" @select="date = $event" />
      </div>
    </div>

    <label v-if="dates.length && hasStations" :for="`${id}-day`" class="live-estimate-day">
      <span>Day shown: <strong data-testid="live-estimate-date">{{ dayText(date) }}</strong></span>
      <input :id="`${id}-day`" type="range" min="0" :max="dates.length - 1" :value="dayIndex" :aria-valuetext="dayText(date)" @input="slide">
    </label>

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
              <span class="live-estimate-swatch" v-html="marks(row.slot)" />{{ row.station.name }}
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
    <p class="live-estimate-more">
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
