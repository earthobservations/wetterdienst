<script setup lang="ts">
import type StripesChart from '~/components/StripesChart.vue'
import type { DataRequest } from '~/utils/data-request'
import type { StripesView } from '~/utils/stripes-model'
import type { StripesDisplay } from '~/utils/stripes-option'
import LoadingProgress from '~/components/LoadingProgress.vue'
import SavePlace from '~/components/SavePlace.vue'
import ToolExamples from '~/components/ToolExamples.vue'
import TourStartButton from '~/components/TourStartButton.vue'
import { describeFetchError } from '~/utils/api-error'
import { downloadBlob } from '~/utils/chart-image'
import { comparePath } from '~/utils/compare-link'
import { formatNumber, formatSigned } from '~/utils/format'
import { ghcnCountryName } from '~/utils/ghcn-country'
import { climateLink, GHCN_NETWORK, GHCN_STATIONS_QUERY } from '~/utils/map-tool'
import { processingNote } from '~/utils/processing-note'
import { isOutage } from '~/utils/request-error'
import { draftOfStation, draftOfTown } from '~/utils/saved-places'
import { shareImage } from '~/utils/share'
import { stripesMethodNote, stripesMirrorNote, stripesReferenceShort, stripesReferenceText, stripesSummaryParams, stripeYears } from '~/utils/stripes'
import { isStripesDrawing, STRIPES_VIEW_QUERY, stripesViewFromQuery, stripesYearFromQuery } from '~/utils/stripes-model'
import { MENU_SCALE } from '~/utils/stripes-option'
import { MIN_RECORD_YEARS, StripesRefusedError } from '~/utils/stripes-scale'
import { DWD_STRIPES_PARAMETER, dwdStripesQuery, fetchStripes, fetchStripesStations, stripesFetch } from '~/utils/stripes-source'
import { stripesCsv, stripesTableColumns, stripesTableYears } from '~/utils/stripes-table'
import { TOUR_FETCH_SCOPE } from '~/utils/tour-scope'
import { stripesUnitTargets, unitSymbol } from '~/utils/unit-targets'
import { gaveUpWaiting, GHCN_LIST_TIMEOUT_MS, withinDeadline } from '~/utils/within-deadline'

// The tour's own copy of the tool (GH-5035): it starts from the example in place of the address, writes no address, and asks for its list under a key of its
// own, so that the reader's tool beside it keeps what it holds
const props = defineProps<{
  /** The query of the example the tour shows, as a shared link has it */
  example?: Record<string, string>
  /** What the list of this copy is asked for under */
  fetchScope?: string
}>()
const emit = defineEmits<{
  /** Whether there is a result where the empty area was */
  selection: [chosen: boolean]
  /** The reader presses "Show me how" */
  tour: []
}>()
provide(TOUR_FETCH_SCOPE, props.fetchScope)

const { t, locale } = useI18n()
const creditLine = useCreditLine()
const localePath = useAppLocalePath()

const toast = useToast()

// The kind and the source come from the link, read where they are made: the stations are asked for the ones chosen, and not for
// the defaults first (GH-4258)
const route = useRoute()
// the address, or for the tour's copy the example, which is read once
const initialQuery: Record<string, any> = props.example ?? route.query
// a kind that is none of the two is no choice: the temperature
const kind = ref<StripesKind>(initialQuery.kind?.toString() === 'precipitation' ? 'precipitation' : 'temperature')
// Where the stations and the years are from (GH-4078): DWD's annual values (the default), or NOAA's GHCN daily, whose years are built from
// the days. In the link as `provider` and `network`, as the REST API takes them, and left out for DWD's
type StripesSource = 'dwd' | 'ghcn'
const source = ref<StripesSource>(initialQuery.provider?.toString() === GHCN_NETWORK.provider && initialQuery.network?.toString() === GHCN_NETWORK.network ? 'ghcn' : 'dwd')
const sourceItems = computed(() => [
  { label: t('stripes.sourceDwd'), value: 'dwd' },
  { label: t('stripes.sourceGhcn'), value: 'ghcn' },
])

const kindItems = computed(() => [
  { label: t('stripes.typeTemperature'), value: 'temperature' },
  { label: t('stripes.typePrecipitation'), value: 'precipitation' },
])

function kindLabel(k: StripesKind) {
  return k === 'precipitation' ? t('stripes.typePrecipitation') : t('stripes.typeTemperature')
}
// What is shown of the years (GH-4156, GH-4233): in the link as `variant` (`stripes`, `bars`, `bars_scale`, `table`), not in the saved settings
const variant = ref<StripesView>('stripes')
const showsTable = computed(() => !isStripesDrawing(variant.value))
const selectedStation = ref<StripesStation | null>(null)
const startYear = ref<number | null>(null)
const endYear = ref<number | null>(null)
// Display toggles default to the user's saved stripes preferences; an explicit
// URL query (e.g. from a shared link) still overrides these below.
const { settings } = useSettings()
const showTitle = ref(settings.value.stripes.showTitle)
const showYears = ref(settings.value.stripes.showYears)
const showDataAvailability = ref(settings.value.stripes.showDataAvailability)
const showSource = ref(settings.value.stripes.showSource)

// The stations the stripes are made for (GH-4258): DWD's from the generic API, GHCN's from the app's own server, each as a read of
// the source and kind chosen, which the key says so that a change of either is a new list and not the one before
const { data: stationsData, pending: stationsPending, error: stationsError, refresh: refreshStations } = useAsyncData(
  computed(() => `stripes-stations-${source.value}-${kind.value}-${props.fetchScope ?? ''}`),
  // a list that no answer comes to is given up, and is a failure like any other (GH-5094)
  () => withinDeadline(signal => fetchStripesStations((url, options) => stripesFetch(url, { ...options, signal }), source.value, kind.value), source.value === 'ghcn' ? GHCN_LIST_TIMEOUT_MS : undefined),
)
// what failed for want of an answer is offered again by the picker's Retry, as the explorer's list is
const stationsOutage = computed(() => !!stationsError.value && isOutage(stationsError.value))
const { busy: stationsRetrying, retry: retryStations } = useRetry(() => refreshStations())

// A station of GHCN daily that a link names and the list has not: the list is the stations that still report and span ten years (which the
// 133,041 of the layer would be too many for a picker without), and a link from the map may be to one that has
// stopped. Asked for by its id, and added to the list (GH-4078)
const linkedStation = shallowRef<StripesStation | null>(null)
const stations = computed(() => {
  const list = stationsData.value ?? []
  const linked = linkedStation.value
  return linked && !list.some(station => station.station_id === linked.station_id) ? [...list, linked] : list
})

/** The years of the station chosen, as the list gives them; a station of GHCN daily that has no end is still reporting, and its record is "since" its first year (GH-4078) */
const availableYears = computed(() => {
  const station = selectedStation.value
  const from = station?.start_timestamp?.slice(0, 4)
  if (station && source.value === 'ghcn' && !station.end_timestamp && from)
    return t('mapTool.since', { year: from })
  return `${from ?? ''} - ${station?.end_timestamp?.slice(0, 4) ?? ''}`
})

/** The station of the link that could not be asked for (an outage): told with Retry, and never taken for a station that is not there */
const linkedFailure = ref<{ id: string, message: string } | null>(null)
/** The station of the link that is being asked for by its id: still the address's (GH-4909) */
const linkedAsked = ref<string | null>(null)

/** Whether the reader has picked a station that is not the one of the link: its answer, late, is not taken in place of the pick */
const pickedOtherThan = (id: string) => selectedStation.value !== null && selectedStation.value.station_id !== id

async function takeLinkedStation(id: string) {
  linkedFailure.value = null
  linkedAsked.value = id
  try {
    const answer = await withinDeadline(signal => $fetch<StationsResponse>('/api/stations', { query: { ...GHCN_NETWORK, parameters: 'daily/data', stations: id }, ...API_FETCH, signal }))
    const found = answer.stations?.[0]
    // the page has moved to another source or kind, or the reader has picked another station, while the station was asked for
    if (found && source.value === 'ghcn' && !pickedOtherThan(id)) {
      linkedStation.value = found
      selectedStation.value = found
    }
  }
  catch (failure) {
    if (source.value === 'ghcn' && !pickedOtherThan(id))
      // a read that was given up has no words of the server's, and the browser's are English
      linkedFailure.value = { id, message: gaveUpWaiting(failure) ? '' : describeFetchError(failure) }
  }
  finally {
    if (linkedAsked.value === id)
      linkedAsked.value = null
  }
}

// what of the stations failed is asked for again when the connection returns (GH-4866)
useRetryWhenOnline(() => !!stationsError.value && !stationsPending.value, retryStations)
useRetryWhenOnline(() => !!linkedFailure.value, () => takeLinkedStation(linkedFailure.value!.id))

// what the list is of, for the backend to look up other names of a place in it (GH-5108)
const nameQuery = computed(() => source.value === 'ghcn'
  ? GHCN_STATIONS_QUERY
  : { provider: 'dwd', network: 'observation', parameters: DWD_STRIPES_PARAMETER[kind.value] })

// The station picker's selection, one array per chosen station: a new array on every render read to the map
// as a new selection, which turned centring on it back on.
const pickedStations = computed(() => selectedStation.value ? [selectedStation.value] : [])

function onPick(picked: StripesStation[]) {
  selectedStation.value = picked[0] ?? null
  linkedAsked.value = null
  // a station picked is not the one of the link, whose failure (and Retry) are no longer about this page's choice
  linkedFailure.value = null
}

const showSettings = ref(true)
// the chart, drawn by its component once the stripes are fetched: the page asks it for the image
const chart = useTemplateRef<InstanceType<typeof StripesChart>>('chart')
const isLoading = ref(false)
const hasPlot = ref(false)
const lastFetchedData = ref<StripesValuesResponse | null>(null)
// the stripes' title: the kind and the station of the values. A kind changed clears the stripes, so
// the kind chosen is theirs
function plotTitle(data: StripesValuesResponse) {
  const station = data.series.station
  const params = { kind: kindLabel(kind.value), name: station.name, id: station.station_id }
  // a station of GHCN daily is in the country its id says (not Germany, as DWD's stations all are); one with no country the table knows is written without one
  if (source.value === 'ghcn') {
    const country = ghcnCountryName(station.station_id, locale.value)
    return country ? t('stripes.plotTitleCountry', { ...params, country }) : t('stripes.plotTitlePlain', params)
  }
  return t('stripes.plotTitle', params)
}
/**
 * The station of the stripes shown, for the Save control beside its name (GH-4793): the station of the answer, with the position and the region of the list's
 * (the answer has neither), of the network the source says
 */
const shownStation = computed(() => {
  const id = lastFetchedData.value?.series.station.station_id
  const found = id ? stations.value.find(station => station.station_id === id) : undefined
  if (!found)
    return null
  // the precipitation stripes' stations are those of the annual precipitation (`annual/precipitation_more`), which need not have the daily climate summary that Ask the weather
  // reads at a DWD station: kept as a place by position, as the map's and Heavy rainfall's are (#4881)
  if (source.value === 'dwd' && kind.value === 'precipitation')
    return found.latitude == null || found.longitude == null ? null : draftOfTown({ name: found.name ?? found.station_id, region: found.region ?? null, latitude: found.latitude, longitude: found.longitude })
  return draftOfStation(found, source.value === 'ghcn' ? GHCN_NETWORK : { provider: 'dwd', network: 'observation' })
})
// the stripes' accessible name, their title
const plotLabel = computed(() => lastFetchedData.value ? plotTitle(lastFetchedData.value) : undefined)

// What the stripes say, for a reader who does not see their colours (WCAG 1.1.1, 1.3.1): a sentence the figure
// is described by, and every year with its value and class in a table
const summaryId = useId()
// read defensively: an answer that lacks its values or its unit still draws what it can, and a table that
// cannot be made must not take the page down with it
const stripeRows = computed(() => stripeYears(lastFetchedData.value?.values ?? []))
const valueUnit = computed(() => {
  const unit = lastFetchedData.value?.series.unit
  return unit ? unitSymbol(unit) : ''
})
function formatValue(value: number) {
  return `${formatNumber(value, locale.value, 2)} ${valueUnit.value}`.trim()
}
// what the colours are relative to, as the app calculated it for the station's whole record (GH-4157): in full in the file, and as
// a short line under the chart (GH-4233), the method being the About text's
const referenceFull = computed(() => lastFetchedData.value
  ? stripesReferenceText(lastFetchedData.value.reference, t, value => formatNumber(value, locale.value, 1))
  : '')
// how a day's temperature was made where the years were built from the days (GHCN daily): the midrange of the daily maximum and minimum,
// no 24-hour mean (GH-4222, GH-4078). DWD's own annual values and the precipitation have none
const methodNote = computed(() => stripesMethodNote(lastFetchedData.value?.series.method, t))
// the days were read from the mirror of NOAA's data on AWS, because NCEI did not give the station's file, and its file may end early (GH-4390): said wherever the
// stripes are, and in the saved files with the credit
const mirrorNote = computed(() => stripesMirrorNote(lastFetchedData.value?.mirror, t))
/** The line of a saved image on how the day's temperature was made: GHCN daily's temperature only (the answer's `method`) */
const methodLine = computed(() => {
  const method = lastFetchedData.value?.series.method
  return method === 'midrange' ? t('stripes.plotMethodMidrange') : method === 'tavg' ? t('stripes.plotMethodTavg') : undefined
})
const referenceText = computed(() => lastFetchedData.value
  ? stripesReferenceShort(lastFetchedData.value.reference, t, variant.value === 'bars' || variant.value === 'barsScale' ? 'bars' : 'stripes')
  : '')
// said of the image views; the table says all of it itself, and a reader who is in it needs no hint to it
const plotSummary = computed(() => {
  const years = stripeRows.value
  if (!years.length || showsTable.value)
    return undefined
  return `${t('stripes.summary', stripesSummaryParams(years, formatValue))} ${referenceText.value}. ${t('stripes.tableHint', { style: t('stripes.variant.label'), table: t('stripes.variant.table') })}`
})
const tableColumns = computed(() => stripesTableColumns(valueUnit.value, t))
const tableRows = computed(() => stripesTableYears(stripeRows.value).map(year => [
  String(year.year),
  formatNumber(year.value, locale.value, 2),
  formatSigned(year.anomaly, locale.value, 2),
  t(`stripes.table.classes.${kind.value}.${year.class}`),
]))
// the stripes could not be drawn: the chart says so itself, with its Retry, and the table and the image are not offered
const plotFailed = computed(() => chart.value?.renderFailed ?? false)
// the options the page offers, as the chart draws them
const display = computed<StripesDisplay>(() => ({
  showTitle: showTitle.value,
  showYears: showYears.value,
  showSource: showSource.value,
  showDataAvailability: showDataAvailability.value,
}))
// the name of the camera's file: the kind and the station of the stripes shown
const cameraFile = computed(() => `climate_stripes_${kind.value}_${lastFetchedData.value?.series.station.station_id ?? ''}`)
// The values' fetches, numbered as they start, so that only the newest, not stopped by a Reset, shows
// what it fetched. Failed: why the newest could not fetch the values, told in the chart area
let fetchesStarted = 0
const fetching = shallowRef<AbortController | null>(null)
// what a load took off the screen, which Cancel puts back
let settled: (() => void) | null = null
const fetchError = ref<string | null>(null)
// the fetch failed because the station has no record long enough, which is no failure of the request but the answer (told in words of the page's own)
const fetchRefused = ref(false)
// where that refusal's record was read from the mirror of NOAA's data on AWS, whose file may be the reason it is too short (GH-4390): the line that says so
const fetchMirrorNote = ref('')

// What the stripes shown are of, as it was asked: the station and the years of the fetch, not what the form says now
// (GH-3980). A unit changed in the settings fetches this again, so that no selection the user has not confirmed is drawn
interface ShownStripes { station: string, startYear: number | null, endYear: number | null }
let shown: ShownStripes | null = null
// the same, as a state the picture's address reads: the stripes on the screen are the form's only while the station and the years are those they were fetched for
const shownState = ref<ShownStripes | null>(null)
// The address of the stripes' picture (`/stripes.svg`, GH-4786), offered beside the download once there are stripes on the screen: for a station that is chosen and
// not drawn (or has no record the stripes can be made of) it would answer an error picture. The tour's copy has none: the address is the reader's
const image = computed(() => {
  const drawn = !props.example && hasPlot.value && !plotFailed.value && Boolean(lastFetchedData.value) && shownState.value !== null
    && selectedStation.value?.station_id === shownState.value.station
    // and the address says the same (the tool reads it once: a step back in the history, or a link to the page itself, changes the address and not the stripes)
    && route.query.station?.toString() === shownState.value.station && (route.query.kind?.toString() === 'precipitation' ? 'precipitation' : 'temperature') === kind.value
    && stripesYearFromQuery(route.query.start_year) === shownState.value.startYear && stripesYearFromQuery(route.query.end_year) === shownState.value.endYear
    && (startYear.value || null) === (shownState.value.startYear || null) && (endYear.value || null) === (shownState.value.endYear || null)
  return drawn ? shareImage('stripes', route.query, locale.value) : null
})
// the picture is the stripes: where the chart shows bars, which the downloads save, the entry says which picture it means
const copyImageLabel = computed(() => t(variant.value === 'stripes' ? 'share.copyImage' : 'share.copyStripesImage'))
const copyAddress = useCopyAddress()
function copyImageAddress() {
  if (image.value)
    void copyAddress(new URL(image.value.path, window.location.origin).href, 'image')
}
// the unit changed while a fetch was under way: fetched again once it ends
let refetchShownAfter = false

// the unit the stripes on screen were fetched in, which "Get this data" (GH-4801) writes its request with: not the one the settings have now
const lastUnitTargets = ref<Record<string, string> | null>(null)

/** `target`: the stripes shown, fetched again; without it the form's selection, as Show asks for it */
async function fetchAndPlotStripes(target?: ShownStripes) {
  const asked: ShownStripes | null = target ?? (selectedStation.value
    ? { station: selectedStation.value.station_id, startYear: startYear.value, endYear: endYear.value }
    : null)
  if (!asked)
    return

  // Cleared as the fetch starts: another station's stripes, so they do not stand under this one,
  // and stripes that could not be drawn, with their Retry of the earlier values. This station's
  // drawn stripes stay while they are fetched anew, as for other years; a drawing of them under way,
  // as of a display option changed, still draws, and tells its own failure
  // not taken anew where a load is still under way, which has taken it off already
  const before = isLoading.value ? settled : keepStripes()
  if (plotFailed.value || lastFetchedData.value?.series.station.station_id !== asked.station)
    clearStripes()
  settled = before
  const started = ++fetchesStarted
  isLoading.value = true
  const controller = fetching.value = new AbortController()
  fetchError.value = null
  fetchRefused.value = false
  fetchMirrorNote.value = ''
  // this fetch reads the unit as it is now
  const fetchedUnits = stripesUnitTargets(kind.value, settings.value.units)
  refetchShownAfter = false
  // the station of the stripes, as the list has it: the answer is made of its years and names it as the page does
  const askedStation = [selectedStation.value, ...stations.value].find(station => station?.station_id === asked.station) ?? { station_id: asked.station, name: asked.station }

  try {
    const response = await fetchStripes((url, options) => stripesFetch(url, { ...options, signal: controller.signal }), {
      source: source.value,
      kind: kind.value,
      station: askedStation,
      startYear: asked.startYear || null,
      endYear: asked.endYear || null,
      // the unit the app settings choose, read at each request (GH-3980): the numbers come back in it, and the
      // colours, which are relative, do not change with it
      unitTargets: fetchedUnits,
    })
    // a newer fetch, a Reset or another station chosen came while this one was under way: it shows
    // nothing
    if (started !== fetchesStarted)
      return

    // the stripes are drawn from the answer by their component, which mounts with it
    hasPlot.value = true
    lastFetchedData.value = response
    lastUnitTargets.value = fetchedUnits
    shown = asked
    shownState.value = asked
  }
  catch (error) {
    if (started !== fetchesStarted)
      return
    console.error('Failed to fetch stripes data:', error)
    // told above any stripes shown, which are this station's
    fetchRefused.value = error instanceof StripesRefusedError && error.reason === 'record-too-short'
    fetchError.value = fetchRefused.value ? t('stripes.noRecord', { years: MIN_RECORD_YEARS }) : describeFetchError(error)
    fetchMirrorNote.value = fetchRefused.value && error instanceof StripesRefusedError ? stripesMirrorNote(error.mirror, t) : ''
  }
  finally {
    if (started === fetchesStarted) {
      isLoading.value = false
      // the unit changed under way: what was shown is fetched in the new one
      if (refetchShownAfter && shown && hasPlot.value)
        void fetchAndPlotStripes(shown)
    }
  }
}

/** What is on the screen, as a way to put it back */
function keepStripes(): () => void {
  const kept = { hasPlot: hasPlot.value, data: lastFetchedData.value, units: lastUnitTargets.value, shown, error: fetchError.value, refused: fetchRefused.value, mirror: fetchMirrorNote.value }
  return () => {
    hasPlot.value = kept.hasPlot
    lastFetchedData.value = kept.data
    lastUnitTargets.value = kept.units
    shown = kept.shown
    shownState.value = kept.shown
    fetchError.value = kept.error
    fetchRefused.value = kept.refused
    fetchMirrorNote.value = kept.mirror
  }
}

/** Stops the load under way: nobody is shown its answer, and the server would read on for it (GH-5213) */
function dropFetch() {
  fetchesStarted++
  fetching.value?.abort()
  isLoading.value = false
}

/** Gives up the values under way (GH-5211): the request stops, its answer is not shown, and the form and what was on the screen are as they were */
const showRow = ref<HTMLElement | null>(null)
async function cancelStripes() {
  dropFetch()
  settled?.()
  settled = null
  refetchShownAfter = false
  // the button that gave the load up goes with it: the focus goes to Show, which started it and can again
  await nextTick()
  focusShow()
}

/** Show, or the result's heading where another load has Show off */
const resultHeading = ref<HTMLElement | null>(null)
function focusShow() {
  const show = showRow.value?.querySelector('button')
  if (show && !show.disabled)
    show.focus()
  else
    resultHeading.value?.focus()
}

/** Saves the stripes as a file: the size of the chart on the page, at a scale for a sharp raster image */
async function downloadStripes(format: 'png' | 'jpeg' | 'svg' = 'png') {
  const shownChart = chart.value
  const data = lastFetchedData.value
  if (!shownChart || !data)
    return
  const station = data.series.station
  try {
    await shownChart.save({
      format,
      filename: `climate_stripes_${kind.value}_${station.station_id}_${station.name}`,
      width: shownChart.width,
      height: shownChart.height,
      // a scale of 3 for high-quality raster images, which keep the proportions and scale the text with them
      scale: format === 'svg' ? 1 : MENU_SCALE,
    })
  }
  catch (error) {
    console.error('The chart image could not be saved', error)
    toast.add({ title: t('dataViewer.chartImageNotSaved'), color: 'error' })
  }
}

/** Saves the table as a CSV file: the columns of the table, the numbers plain, and the reference, the credit and the licence as comment lines */
function downloadTable() {
  const data = lastFetchedData.value
  if (!data)
    return
  const csv = stripesCsv(
    tableColumns.value,
    stripeRows.value,
    stripeClass => t(`stripes.table.classes.${kind.value}.${stripeClass}`),
    csvComments(data),
  )
  if (!csv)
    return
  const station = data.series.station
  downloadBlob(new Blob([csv], { type: 'text/csv;charset=utf-8' }), `climate_stripes_${kind.value}_${station.station_id}_${station.name}.csv`)
}

/** The lines before the table's header: what it is, what the colours are relative to, who the data is from and under which licence, and what wetterdienst did to it (GH-3799) */
function csvComments(data: StripesValuesResponse): string[] {
  const provider = data.metadata?.provider
  const licence = provider?.license
  return [
    plotTitle(data),
    referenceFull.value,
    methodNote.value,
    mirrorNote.value,
    creditLine(provider?.attribution) || t('stripes.plotSource'),
    licence ? t('credit.licence', { name: licence.name, url: licence.url }) : '',
    processingNote(t),
  ]
}

function clearStripes() {
  settled = null
  hasPlot.value = false
  lastFetchedData.value = null
  shown = null
  shownState.value = null
  refetchShownAfter = false
  // a fetch still under way is stopped: it shows nothing, and its failure is not told
  dropFetch()
  fetchError.value = null
  fetchRefused.value = false
  fetchMirrorNote.value = ''
}

const router = useRouter()

// Preserve initial station id from URL so we can apply it once stations have loaded
const initialStationId = ref<string | null>(initialQuery.station?.toString() ?? null)
// an example pressed is drawn once its station is here (GH-4789)
let drawExample = !props.example && useExampleRun().take('stripes')

// Initialize simple options from URL if present
// a name that is none of the four is no choice: the stripes
variant.value = stripesViewFromQuery(initialQuery.variant)
if (initialQuery.show_title !== undefined && initialQuery.show_title !== null)
  showTitle.value = initialQuery.show_title?.toString() === 'true'
if (initialQuery.show_years !== undefined && initialQuery.show_years !== null)
  showYears.value = initialQuery.show_years?.toString() === 'true'
if (initialQuery.show_data_availability !== undefined && initialQuery.show_data_availability !== null)
  showDataAvailability.value = initialQuery.show_data_availability?.toString() === 'true'
if (initialQuery.show_source !== undefined && initialQuery.show_source !== null)
  showSource.value = initialQuery.show_source?.toString() === 'true'
startYear.value = stripesYearFromQuery(initialQuery.start_year)
endYear.value = stripesYearFromQuery(initialQuery.end_year)

// not where the reader has chosen otherwise while the list was slow or failed: "Show" is theirs to press then
if (drawExample) {
  const stop = watch([kind, source, startYear, endYear], () => {
    drawExample = false
    stop()
  })
}

// a fetch under way is for the station chosen before: it is stopped, and its answer shows nothing
watch(() => selectedStation.value?.station_id, () => {
  if (isLoading.value)
    dropFetch()
})

watch([kind, source], (_, [, sourceBefore]) => {
  // a station of the link that is still awaited is one of the source it was named for
  if (source.value !== sourceBefore)
    initialStationId.value = null
  linkedStation.value = null
  linkedFailure.value = null
  linkedAsked.value = null
  selectedStation.value = null
  clearStripes()
})

// The unit the settings choose for the kind changed while stripes are shown (the settings changed in another tab): what
// is shown is fetched again in it, as the table and the sentence say the unit of the answer (GH-3980). A fetch under way
// is followed by one
watch(() => stripesUnitTargets(kind.value, settings.value.units), (now, before) => {
  if (JSON.stringify(now) === JSON.stringify(before))
    return
  if (isLoading.value)
    refetchShownAfter = true
  else if (shown && hasPlot.value)
    void fetchAndPlotStripes(shown)
})

// The station list arrived or changed: a station chosen that is not in it is dropped, one named by the link is taken
watch(stations, () => {
  // If the selectedStation is not in the stations array, clear it
  if (selectedStation.value) {
    const selId = selectedStation.value.station_id
    if (!stations.value.some(s => s.station_id === selId))
      selectedStation.value = null
  }
  // If an initial station id was provided in the URL, apply it when stations are available
  if (initialStationId.value) {
    const found = stations.value.find(s => s.station_id === initialStationId.value)
    if (found) {
      selectedStation.value = found
      // after the watchers of the choice, which would drop a fetch under way
      if (drawExample)
        void nextTick(() => fetchAndPlotStripes())
      drawExample = false
    }
    else if (source.value === 'ghcn' && stationsData.value) {
      void takeLinkedStation(initialStationId.value)
    }
    initialStationId.value = null
  }
  // If there is only one station in the list, preselect it
  if (!selectedStation.value && stations.value.length === 1) {
    const only = stations.value[0]
    if (only)
      selectedStation.value = only
  }
})

// Persist the display toggles to the settings store; the chart draws what they say as they change
watch([showTitle, showYears, showDataAvailability, showSource], () => {
  // the tour's copy remembers nothing
  if (props.example)
    return
  settings.value.stripes.showTitle = showTitle.value
  settings.value.stripes.showYears = showYears.value
  settings.value.stripes.showDataAvailability = showDataAvailability.value
  settings.value.stripes.showSource = showSource.value
})

// "Get this data" (GH-4801): the request the annual values of the stripes on screen were read with (the unit they were fetched in, not the one the settings have now), for DWD's stations
const dataRequest = computed<DataRequest | null>(() => {
  const shownStripes = lastFetchedData.value
  if (!shownStripes || source.value !== 'dwd')
    return null
  return lastUnitTargets.value ? { operation: 'values', query: dwdStripesQuery(kind.value, shownStripes.series.station.station_id, lastUnitTargets.value) } : null
})
const dataRequestStations = computed(() => lastFetchedData.value ? [{ id: lastFetchedData.value.series.station.station_id, name: lastFetchedData.value.series.station.name ?? null }] : [])

// Update URL query when relevant options change
function stripesToQuery(): Record<string, string> {
  const q: Record<string, string> = {}
  if (kind.value)
    q.kind = kind.value
  if (source.value === 'ghcn') {
    q.provider = GHCN_NETWORK.provider
    q.network = GHCN_NETWORK.network
  }
  q.variant = STRIPES_VIEW_QUERY[variant.value]
  // the link's station is written as it came until it is chosen (the list is on its way, or the station is asked for by its id), as the Explorer and the History do (GH-4909)
  const station = selectedStation.value?.station_id ?? initialStationId.value ?? linkedAsked.value ?? linkedFailure.value?.id
  if (station)
    q.station = station
  if (showTitle.value !== undefined)
    q.show_title = String(showTitle.value)
  if (showYears.value !== undefined)
    q.show_years = String(showYears.value)
  if (showDataAvailability.value !== undefined)
    q.show_data_availability = String(showDataAvailability.value)
  if (showSource.value !== undefined)
    q.show_source = String(showSource.value)
  if (startYear.value !== null && startYear.value !== undefined)
    q.start_year = String(startYear.value)
  if (endYear.value !== null && endYear.value !== undefined)
    q.end_year = String(endYear.value)
  return q
}

watch([
  () => selectedStation?.value?.station_id,
  () => kind.value,
  () => source.value,
  () => variant.value,
  () => showTitle.value,
  () => showYears.value,
  () => showDataAvailability.value,
  () => showSource.value,
  () => startYear.value,
  () => endYear.value,
], () => {
  // Use replace to avoid polluting history while keeping URL in sync. A
  // rejected navigation (e.g. superseded by a subsequent replace() before
  // this one resolves) would otherwise be an unhandled promise rejection.
  if (!props.example)
    router.replace({ query: stripesToQuery() }).catch(() => {})
})

watch(() => hasPlot.value || isLoading.value || !!fetchError.value, chosen => emit('selection', chosen), { immediate: true })

// what the tour waits for, step by step, and what it does (GH-5035)
defineExpose({
  tourStatus: computed(() => ({
    stationReady: !!selectedStation.value,
    listFailed: !!stationsError.value,
    drawn: hasPlot.value && !isLoading.value && !plotFailed.value,
    pending: isLoading.value,
    failure: fetchError.value ?? (plotFailed.value ? t('dataViewer.fetchError') : null),
  })),
  drawStripes: () => fetchAndPlotStripes(),
  tourRetry: () => {
    // a list that failed or is slow is asked for by a new copy, which takes the station of the example again
    if (!selectedStation.value || (!isLoading.value && !fetchError.value))
      return false
    clearStripes()
    void fetchAndPlotStripes()
    return true
  },
})
</script>

<template>
  <div class="page-body">
    <ToolExamples v-if="!example && !selectedStation && !initialStationId && !linkedAsked && !linkedFailure && !hasPlot" tool="stripes" />
    <ToolWorkbench>
      <template #setup>
        <UCard>
          <template #header>
            <div class="flex items-center gap-2">
              <UIcon name="i-ph-map-pin" class="text-primary-600 dark:text-primary-500 shrink-0" />
              <h2 class="text-lg font-bold">
                {{ t('cardTitle.stationAndPeriod') }}
              </h2>
            </div>
          </template>
          <div class="space-y-4">
            <UFormField :label="t('stripes.type')">
              <USelect v-model="kind" :items="kindItems" class="w-full" />
            </UFormField>

            <UFormField :label="t('stripes.source')">
              <USelect v-model="source" :items="sourceItems" class="w-full" data-testid="stripes-source" />
            </UFormField>

            <StationPicker
              data-tour="stripes-station"
              tool="stripes"
              :label="t('stripes.station')"
              :stations="stations"
              :selected="pickedStations"
              :loading="stationsPending"
              :error="!!stationsError"
              :retryable="stationsOutage"
              :retrying="stationsRetrying"
              locate="list"
              :name-query="nameQuery"
              :network="source === 'ghcn' ? GHCN_NETWORK : { provider: 'dwd', network: 'observation' }"
              @update:selected="onPick"
              @retry="retryStations"
            />

            <!-- the station of the link could not be asked for: said as the failure it is, not as a station that is not there -->
            <div v-if="linkedFailure" class="flex flex-col items-start gap-2" data-testid="stripes-linked-failure">
              <p role="alert" class="text-sm text-red-600 dark:text-red-400">
                {{ t('mapTool.stationsFailed') }} ({{ linkedFailure.id }}){{ linkedFailure.message ? `: ${linkedFailure.message}` : '' }}
              </p>
              <UButton :label="t('common.retry')" icon="i-ph-arrow-clockwise" size="sm" color="neutral" variant="outline" data-testid="stripes-linked-retry" @click="takeLinkedStation(linkedFailure.id)" />
            </div>

            <div v-if="selectedStation" class="text-sm text-gray-600 dark:text-gray-400 space-y-1">
              <p v-if="selectedStation.region">
                <strong>{{ t('stripes.region') }}{{ t('common.colon') }}</strong> {{ selectedStation.region }}
              </p>
              <p>
                <strong>{{ t('stripes.available') }}{{ t('common.colon') }}</strong> {{ availableYears }}
              </p>
            </div>

            <USeparator />

            <div class="grid grid-cols-2 gap-4" data-tour="stripes-years">
              <UFormField :label="t('stripes.startYear')">
                <UInput v-model.number.nullable="startYear" type="number" :placeholder="t('stripes.auto')" class="w-full" />
              </UFormField>
              <UFormField :label="t('stripes.endYear')">
                <UInput v-model.number.nullable="endYear" type="number" :placeholder="t('stripes.auto')" class="w-full" />
              </UFormField>
            </div>

            <USeparator />

            <!-- the progress is in one box with its buttons, whose gap it takes only while something is shown -->
            <div class="flex flex-col gap-4">
              <div ref="showRow" class="flex flex-col sm:flex-row gap-2">
                <UButton
                  :label="t('common.fetch')" icon="i-ph-play" color="primary" :disabled="!selectedStation || isLoading"
                  :loading="isLoading" class="w-full" @click="fetchAndPlotStripes()"
                />
                <UButton :label="t('common.clear')" icon="i-ph-x" variant="outline" class="w-full" :disabled="!hasPlot && !isLoading && !fetchError" @click="clearStripes" />
              </div>

              <LoadingProgress :active="isLoading" :label="t('loadingProgress.stations', { count: 1 }, 1)" :run="fetching" @cancel="cancelStripes" @focus-lost="focusShow" />
            </div>
          </div>
        </UCard>

        <UCollapsible v-model="showSettings">
          <UButton
            :label="t('stripes.settingsTitle')"
            icon="i-ph-gear-six"
            variant="subtle"
            color="neutral"
            trailing-icon="i-ph-caret-down"
            block
            size="sm"
          />
          <template #content>
            <div
              class="flex flex-col gap-3 p-4 mt-3 rounded-lg border-2 border-gray-200 dark:border-gray-700 bg-gray-50 dark:bg-gray-800/50"
            >
              <UCheckbox v-model="showTitle" :label="t('stripes.showTitleOption')" />
              <UCheckbox v-model="showYears" :label="t('stripes.showYears')" />
              <UCheckbox v-model="showSource" :label="t('stripes.showSource')" />
              <UCheckbox v-model="showDataAvailability" :label="t('stripes.showDataAvailability')" />
            </div>
          </template>
        </UCollapsible>
      </template>
      <template #result>
        <!-- the card is for what there is to put in it: the loading, the error and the stripes; before that, the
             placeholder every tool shows (GH-3850). The chart's container is in the card, and is there before
             anything is drawn, since the card is shown while the fetch is under way -->
        <ToolPlaceholder v-if="!isLoading && !fetchError && !hasPlot" tool="stripes">
          <TourStartButton v-if="!example" place="empty" @press="emit('tour')" />
        </ToolPlaceholder>
        <UCard v-else>
          <template #header>
            <div class="flex flex-wrap items-center gap-2">
              <UIcon name="i-ph-chart-bar" class="text-primary-600 dark:text-primary-500 shrink-0" />
              <h2 ref="resultHeading" tabindex="-1" class="text-lg font-bold" data-example-result>
                {{ t('stripes.visualizationTitle') }}
              </h2>
              <!-- the station of the stripes shown, with the control that keeps it as a place (GH-4793) -->
              <template v-if="hasPlot && shownStation">
                <span class="min-w-0 break-words text-sm text-muted" data-testid="stripes-shown-station">{{ shownStation.name }}</span>
                <SavePlace :draft="shownStation" class="ms-auto" />
              </template>
            </div>
          </template>

          <div data-tour="stripes-chart">
            <div v-if="isLoading" class="flex items-center justify-center h-64">
              <div class="flex items-center gap-2 text-gray-500 dark:text-gray-400">
                <UIcon name="i-ph-circle-notch" class="animate-spin" />
                {{ t('stripes.loadingViz') }}
              </div>
            </div>
            <div
              v-else-if="fetchError" role="alert"
              class="flex flex-col items-center justify-center gap-1 text-center text-red-600 dark:text-red-400"
              :class="hasPlot ? 'pb-4' : 'h-64'"
            >
              <!-- a station with no record long enough is not a failure: the sentence alone, which is the answer -->
              <template v-if="fetchRefused">
                <span class="font-medium" data-testid="stripes-no-record">{{ fetchError }}</span>
                <!-- the record may be short because NCEI did not give the station's file and the mirror's file ends early (GH-4390) -->
                <span v-if="fetchMirrorNote" class="text-sm text-muted" data-testid="stripes-no-record-mirror">{{ fetchMirrorNote }}</span>
              </template>
              <template v-else>
                <span class="font-medium">{{ t('dataViewer.fetchError') }}</span>
                <span class="text-sm">{{ fetchError }}</span>
              </template>
            </div>
            <!-- the chart tells its own failure, with its Retry -->
            <StripesChart
              v-if="hasPlot && lastFetchedData"
              ref="chart"
              v-model:variant="variant"
              :values="lastFetchedData.values"
              :reference="lastFetchedData.reference"
              :kind="kind"
              :unit="valueUnit"
              :title="plotLabel ?? ''"
              :display="display"
              :label="plotLabel"
              :described-by="plotSummary ? summaryId : undefined"
              :camera-file="cameraFile"
              :source-text="source === 'ghcn' ? t('stripes.plotSourceGhcn') : undefined"
              :method-line="methodLine"
              :notice-line="mirrorNote || undefined"
            />
            <!-- under the source line the chart draws, and with it: where the source is not shown, no more is this (GH-3799) -->
            <ProcessingNote v-if="hasPlot && !plotFailed && showSource && !showsTable" class="mt-1 text-center" data-testid="stripes-processing-note" />
            <p v-if="hasPlot && plotSummary" :id="summaryId" class="sr-only">
              {{ plotSummary }}
            </p>
            <p v-if="hasPlot && !plotFailed && referenceText" data-testid="stripes-reference" class="mt-2 text-sm text-muted">
              {{ referenceText }}
            </p>
            <!-- how the temperature of a day was made, for the years of GHCN daily: said wherever its stripes are shown -->
            <p v-if="hasPlot && !plotFailed && methodNote" data-testid="stripes-method" class="mt-2 text-sm text-muted">
              {{ methodNote }}
            </p>
            <!-- the days came from the mirror of NOAA's data on AWS (NCEI did not give the station's file): the most recent may be missing, and the record may end early (GH-4390) -->
            <p v-if="hasPlot && !plotFailed && mirrorNote" data-testid="stripes-mirror" class="mt-2 text-sm text-muted">
              {{ mirrorNote }}
            </p>
            <!-- the table is a view of its own (GH-4233), as the forecast's is: the same switch, the whole width -->
            <ValuesTable
              v-if="hasPlot && showsTable && tableRows.length"
              full :caption="plotLabel ?? ''" :columns="tableColumns" :rows="tableRows"
            />
            <!-- the table has no source line to carry the credit, as the chart does: it is here, under the table, with the note (GH-4255) -->
            <ProviderCredit
              v-if="hasPlot && !plotFailed && showsTable && lastFetchedData"
              :terms="lastFetchedData.metadata?.provider"
              :fallback="source === 'ghcn' ? t('stripes.plotSourceGhcn') : t('stripes.plotSource')"
              class="mt-3" data-testid="stripes-table-credit"
            />
            <!-- the ways on from the station drawn, side by side where there is room -->
            <div v-if="hasPlot && !plotFailed" class="mt-2 flex flex-wrap gap-x-6">
              <!-- the stations of the temperature stripes are those of the climate summary, most of which have monthly values to compare (GH-4826): the page says where one has none -->
              <UButton
                v-if="hasPlot && !plotFailed && source === 'dwd' && kind === 'temperature' && lastFetchedData"
                :to="localePath(comparePath([lastFetchedData.series.station.station_id]))"
                :label="t('compare.compareWith')" trailing-icon="i-ph-arrow-right" variant="link" class="px-0" data-testid="stripes-open-compare"
              />
              <!-- the climate page reads daily data: every station of GHCN daily has them, and of DWD those of the temperature stripes (GH-4791), while a rain gauge of the precipitation stripes may not -->
              <UButton
                v-if="hasPlot && !plotFailed && (source === 'ghcn' || kind === 'temperature') && lastFetchedData"
                :to="localePath(climateLink(lastFetchedData.series.station.station_id, source === 'ghcn'))"
                :label="t('stripes.openClimate')" trailing-icon="i-ph-arrow-right" variant="link" class="px-0" data-testid="stripes-open-climate"
              />
            </div>
            <div v-if="hasPlot && !plotFailed" class="mt-4 flex flex-col gap-2">
              <!-- not modal: a modal menu hides the page from assistive technology (aria-hidden) while its
             own trigger is still focusable in it -->
              <!-- the entries wrap, and the menu stays in the window: a picture's address has a long name, and text can be large (WCAG 1.4.4) -->
              <UDropdownMenu
                :modal="false"
                :ui="{ content: 'max-w-[calc(100vw-1rem)]', itemLabel: 'overflow-visible whitespace-normal text-clip' }"
                :items="showsTable
                  ? [[{ label: t('stripes.downloadCsv'), onSelect: () => downloadTable() }]]
                  : [
                    [
                      { label: t('stripes.downloadPng'), onSelect: () => downloadStripes('png') },
                      { label: t('stripes.downloadJpg'), onSelect: () => downloadStripes('jpeg') },
                      { label: t('stripes.downloadSvg'), onSelect: () => downloadStripes('svg') },
                    ],
                    ...(image ? [[{ label: copyImageLabel, onSelect: () => copyImageAddress() }]] : []),
                  ]"
              >
                <UButton
                  data-tour="stripes-take"
                  :label="showsTable ? t('stripes.downloadTable') : t('stripes.downloadImage')" color="primary" variant="outline"
                  icon="i-ph-download-simple" class="w-full justify-center"
                />
              </UDropdownMenu>
              <!-- the request of the annual values on screen (GH-4801); the stripes of GHCN daily are worked out by the app's own server from the days, which has no request of the API -->
              <GetDataButton v-if="dataRequest" :request="dataRequest" :stations="dataRequestStations" :disabled="isLoading" size="sm" block />
            </div>
          </div>
        </UCard>
      </template>
    </ToolWorkbench>
  </div>
</template>
