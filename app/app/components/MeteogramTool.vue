<script setup lang="ts">
import type { Station, Value, ValuesResponse } from '#shared/types/api'
import type { PlaceMatch } from '#shared/utils/places'
import type { PlaceInLink } from '~/utils/place-link'
import type { NearStation } from '~/utils/place-stations'
import type { RequestError } from '~/utils/request-error'
import { nextTick } from 'vue'
import Meteogram from '~/components/Meteogram.vue'
import PlaceStations from '~/components/PlaceStations.vue'
import SavePlace from '~/components/SavePlace.vue'
import StationPicker from '~/components/StationPicker.vue'
import ToolExamples from '~/components/ToolExamples.vue'
import TourStartButton from '~/components/TourStartButton.vue'
import UvPollenPanel from '~/components/UvPollenPanel.vue'
import { fetchRetrying } from '~/utils/fetch-retry'
import { formatRunTime } from '~/utils/format'
import { distanceKm, formatDistance } from '~/utils/map-tool'
import { meteogramSnowQuery, meteogramUnitsKey, meteogramValuesQuery, MOSMIX_METEOGRAM, snowStationsQuery } from '~/utils/meteogram'
import { placeOfQuery, queryOfPlace } from '~/utils/place-link'
import { NEAR_STATIONS_COUNT, stationForPlace, stationsNear, withinReach } from '~/utils/place-stations'
import { clockSkew } from '~/utils/provider-credit'
import { backendFailure, describeRequestError, failureOfFetch, isOutage } from '~/utils/request-error'
import { draftOfStation, draftOfTown, originOf } from '~/utils/saved-places'
import { shareImage } from '~/utils/share'
import { snowStationIds } from '~/utils/snow-stations'
import { zoneOfPosition } from '~/utils/station-zone'
import { TOUR_FETCH_SCOPE } from '~/utils/tour-scope'
import { unitsOfAnswer } from '~/utils/units'
import { withinDeadline } from '~/utils/within-deadline'

// The tour's own copy of the tool (GH-5035): it starts from the example in place of the address and writes no address
const props = defineProps<{
  /** The query of the example the tour shows, as a shared link has it */
  example?: Record<string, string>
  /** As the other tools' copies have it */
  fetchScope?: string
}>()
const emit = defineEmits<{
  /** Whether there is something where the empty area was */
  selection: [chosen: boolean]
  /** The reader presses "Show me how" */
  tour: []
}>()
provide(TOUR_FETCH_SCOPE, props.fetchScope)

// Auto-composed MOSMIX parameters – user never configures these; the map's panel asks for the same
const MOSMIX = MOSMIX_METEOGRAM

const { t, locale, localeProperties } = useI18n()
const localePath = useAppLocalePath()

const route = useRoute()
const router = useRouter()

// opened on the reader's default place, where the address names nothing (GH-4877)
const defaultView = useDefaultPlaceView(MOSMIX, !!props.example, () => takeAddress())
// the address, or for the tour's copy a query of its own that holds the example and does not change, or what a link to the default place would say
const query = computed<Record<string, any>>(() => props.example ?? (defaultView.query.value ? { ...route.query, ...defaultView.query.value } : route.query))
// nothing is written while the default place is shown: the saved places are in no address
function replaceQuery(next: Record<string, any>) {
  if (!props.example && !defaultView.entry.value)
    void router.replace({ query: next }).catch(() => {})
}

const selectedStation = ref<Station | null>(null)
// the place found by its name that the station shown is the closest to (GH-3791), and the stations near it
const place = ref<PlaceInLink | null>(null)
const stationsNearPlace = ref<NearStation<Station>[]>([])
const nearState = ref<'loading' | 'failed' | 'ready'>('ready')
let nearTicket = 0
/** The station a link named that could not be found, where the page fell back to the place's closest: told beside the place, never silently */
const stationMissing = ref('')
/** The lookup of the stations near the place of the link, which the link's own station waits for where it has to fall back to the closest */
let placeLookup: Promise<void> | null = null
const values = ref<any[]>([])
// the unit of each parameter of the values, as the answer says (GH-3980)
const units = ref<Record<string, string>>({})
// when DWD issued the run of the values on screen (the answer's `data_updated_at`), and whether they are answered
const issuedAt = ref<string | null>(null)
// how far the server's clock is from this device's, so that the run's age holds on a device whose clock is wrong
const skew = ref(0)
const answered = ref(false)
// The snow forecast (MOSMIX-SNOW, GH-4091) of a station that has one: its own request, which the forecast does not wait for
// and whose failure it does not show. The units are those of its answer, which the chart reads with the forecast's
// `null` while the request is under way (or the station is not known to have a snow forecast yet), `[]` where there is none
const snowValues = ref<Value[] | null>(null)
const snowUnits = ref<Record<string, string>>({})
const unitsOfForecast = computed(() => ({ ...units.value, ...snowUnits.value }))
// The UV index and the pollen load (GH-4501), under the chart: DWD's, for a station in Germany, each its own request that the forecast
// does not wait for and whose failure hides only its own part (`useUvPollen`). They follow the station, not the run or the units
const forecastPoint = computed(() => selectedStation.value
  ? { stationId: selectedStation.value.station_id, latitude: selectedStation.value.latitude, longitude: selectedStation.value.longitude }
  : null)
const { uv: uvAnswer, pollen: pollenAnswer } = useUvPollen(forecastPoint)
const stationZone = computed(() => zoneOfPosition(selectedStation.value?.latitude, selectedStation.value?.longitude))

// The units the app settings choose (GH-3980), read at each request. Where they change while a forecast is shown (in
// the header's settings, or in another tab) the forecast is fetched again in them, as the charts and the table say the
// unit the answer reports
const { settings: appSettings } = useSettings()
const unitSettings = computed(() => ({ units: appSettings.value.units, convertUnits: appSettings.value.convertUnits }))
const unitsAsked = computed(() => meteogramUnitsKey(unitSettings.value))
const pending = ref(false)
// why the request failed, as data: the message is written at render, in the language of the moment
const failure = ref<RequestError | null>(null)
// What a link to what is on the screen says: the address, and beside it the default place, which the address leaves out
const linkOfDefault = computed<Record<string, string>>(() => {
  if (!defaultView.query.value)
    return {}
  return selectedStation.value ? { ...(place.value ? queryOfPlace(place.value) : {}), station: selectedStation.value.station_id } : defaultView.query.value
})
const linkQuery = computed(() => ({ ...route.query, ...linkOfDefault.value }))
// The address of the forecast's picture (`/meteogram.svg`, GH-4786), offered beside the widget once the forecast is on the screen: for a station whose forecast is
// not there (or failed) it would answer an error picture. The forecast on the screen is the address's: a link to another station (the header's search) is not shown
// until that station's forecast is. The tour's copy has none: the address is the reader's
const image = computed(() => {
  const shown = !props.example && Boolean(selectedStation.value) && linkQuery.value.station === selectedStation.value?.station_id && values.value.length > 0 && !pending.value && !failure.value
  return shown ? shareImage('forecast', linkQuery.value, locale.value) : null
})
const copyAddress = useCopyAddress()
function copyImageAddress() {
  if (image.value)
    void copyAddress(new URL(image.value.path, window.location.origin).href, 'image')
}
const error = computed(() => failure.value ? describeRequestError(failure.value, t) : null)

// '' = latest (auto), iso string = a specific run
const selectedIssue = ref<string>('')

// Prevents watch(selectedStation) from resetting selectedIssue when restoring from URL
const isRestoringFromUrl = ref(false)
// the moment the run and the station of the URL are set together: the watchers below leave them to each other
let applyingUrl = false

// Real list of available runs fetched from the backend — populated when a station is selected.
const availableIssues = ref<string[]>([])

function formatIssueLabel(iso: string): string {
  return formatRunTime(iso, localeProperties.value.language ?? locale.value)
}

const runItems = computed(() => [
  { label: t('meteogram.runLatest'), value: '' },
  ...availableIssues.value.slice().reverse().map(iso => ({
    label: formatIssueLabel(iso),
    value: iso.slice(0, 19),
  })),
])

// The request of the run list that is the latest, and that of the values: the answer of an earlier one, which a
// newer pick has left behind, is not applied (GH-3732)
let issuesTicket = 0
let valuesTicket = 0
// What the requests of the values (the forecast's and the snow's) of the newest pick are aborted with: a pick, a change of the run or
// the units, the page being emptied or left ends the ones before, which would keep a place under the server's cap on a client's
// requests in flight (GH-4901, GH-4943). Only that place is given back: the backend finishes a request whose client has gone before
// it frees its own (GH-4936)
let valuesController: AbortController | null = null
function endValueRequests() {
  valuesController?.abort()
  valuesController = null
}
onBeforeUnmount(endValueRequests)

// The list of runs stays silent where it fails (GH-4964): the forecast of the latest run is shown without it, and the picker offers only that run
async function loadAvailableIssues(stationId: string) {
  const ticket = ++issuesTicket
  try {
    const res = await $fetch<{ issues: string[] }>('/api/issues', {
      query: { provider: MOSMIX.provider, network: MOSMIX.network, station: stationId },
      ...API_FETCH,
    })
    if (ticket === issuesTicket)
      availableIssues.value = res.issues ?? []
  }
  catch {
    if (ticket === issuesTicket)
      availableIssues.value = []
  }
}

// The station picker's list. The full MOSMIX station list is large, so it is only fetched the first time the
// reader opens the search or shows the map; a failed request is asked for again by the next of either.
const stations = ref<Station[]>([])
const stationsLoading = ref(false)
const stationsFailed = ref(false)

// "Use my location" asks for the MOSMIX station nearest to the reader, as the list is asked
const locateNearest = { provider: MOSMIX.provider, network: MOSMIX.network, parameters: `${MOSMIX.resolution}/${MOSMIX.dataset}` }

const selectedStationsArray = computed(() => (selectedStation.value ? [selectedStation.value] : []))

// What the Save control keeps (GH-4793): the place where the page shows one (the name beside the control is then the place's), else the station of the forecast
const MOSMIX_NETWORK = { provider: MOSMIX.provider, network: MOSMIX.network }
const placeDraft = computed(() => place.value ? draftOfTown(place.value) : null)
const stationDraft = computed(() => selectedStation.value ? draftOfStation(selectedStation.value, MOSMIX_NETWORK) : null)

async function loadStations() {
  if (stations.value.length || stationsLoading.value)
    return
  stationsLoading.value = true
  stationsFailed.value = false
  try {
    const res = await withinDeadline(signal => $fetch<{ stations: Station[] }>('/api/stations', {
      query: {
        provider: MOSMIX.provider,
        network: MOSMIX.network,
        parameters: `${MOSMIX.resolution}/${MOSMIX.dataset}`,
        all: 'true',
      },
      ...API_FETCH,
      signal,
    }))
    stations.value = res.stations ?? []
  }
  catch {
    stationsFailed.value = true
  }
  finally {
    stationsLoading.value = false
  }
}

// the list that failed is asked for again when the connection returns (GH-4866), and the stations near a place further down
useRetryWhenOnline(() => stationsFailed.value, () => loadStations())
// the search opened, or the map shown (by the reader, or remembered from the last visit)
function onPickerWants(wanted: boolean) {
  if (wanted)
    void loadStations()
}

// ---- the picker folded into one line (GH-4877) ----------------------------------------------------------------------
// Once a station is shown, the picker is a line with its name, "Change" and Save, so that the forecast is not a screen away. It stays open where something under it
// has to be read: the stations of a place just chosen, what the picker says of a pick it made by itself, a station that is not the place's.

const picker = useTemplateRef<{ choseByHand: () => void, told: () => string, focusContent: () => void }>('picker')

/** The reader opened the picker, or has something to do or read in it */
const expanded = ref(false)
// a page that opened by itself loads no map tiles, which would tell where the reader's place is: the picker starts as the list, and takes the view
// remembered for it when the reader asks for the picker
const mapHeld = ref(!!defaultView.entry.value)
/** How far the station shown is from the place, in kilometres; null without a place or positions */
const placeDistance = computed(() => {
  const here = place.value
  const station = selectedStation.value
  if (!here || !station || station.latitude == null || station.longitude == null)
    return null
  return distanceKm(here, { latitude: station.latitude, longitude: station.longitude })
})
/** What must not be folded away: a link's station that was not found, stations near the place that could not be read, a station out of the place's reach */
const pinnedOpen = computed(() => !!place.value && (!!stationMissing.value || nearState.value === 'failed' || (placeDistance.value !== null && !withinReach(placeDistance.value))))
/** The default place is being looked up: its line stands where the station's will, so that the page does not first show itself empty */
// also between the answer of the stations near it and the pick that follows, which is a tick later
const opening = computed(() => !!defaultView.entry.value && !selectedStation.value
  && (isRestoringFromUrl.value || (!!place.value && (nearState.value === 'loading' || (nearState.value === 'ready' && !!stationForPlace(stationsNearPlace.value))))))
const folded = computed(() => (opening.value || (!!selectedStation.value && !pinnedOpen.value)) && !expanded.value)
/** What the line names: the station, after the place it stands for where there is one */
const lineName = computed(() => {
  if (opening.value)
    return originOf(defaultView.entry.value!)
  const name = selectedStation.value ? selectedStation.value.name ?? selectedStation.value.station_id : ''
  if (!place.value)
    return name
  return `${place.value.name} (${name}${placeDistance.value === null ? '' : `, ${formatDistance(placeDistance.value, locale.value)}`})`
})
const lineNameId = useId()
const pickerId = useId()
const foldButton = useTemplateRef<{ $el: HTMLElement }>('foldButton')

/** Opens the picker or folds it, and takes the keyboard focus along: into the search (or the map) it opens, and to the button that opens it again */
async function setExpanded(open: boolean) {
  expanded.value = open
  if (open)
    mapHeld.value = false
  await nextTick()
  if (open)
    picker.value?.focusContent()
  else
    foldButton.value?.$el.focus()
}

// folded by something else than "Done" or a pick (a link, the browser's back) with the focus in it: the focus goes to the line, not with what is folded away
const pickerBox = useTemplateRef<HTMLElement>('pickerBox')
watch(folded, (now) => {
  if (now && pickerBox.value?.contains(document.activeElement))
    void nextTick(() => foldButton.value?.$el.focus())
})

/** After a pick in the picker: folded, unless the picker has something new to say of it (it tells of a position or a saved place only after the pick) */
function foldAfterPick(before: string | undefined) {
  expanded.value = true
  void nextTick(() => {
    const after = picker.value?.told()
    if (after && after !== before)
      return
    // a pick the picker says nothing of is the reader's own, in the search or on the map, which fold away with their focus: it goes to the line
    void setExpanded(false)
  })
}

// Single-station picker: the picker hands over the one station picked; a pick replaces the one before, and none is
// only handed over by code (the picker has no way to clear a single station)
function onPick(picked: Station[]) {
  leaveDefaultPlace()
  if (picked.length)
    foldAfterPick(picker.value?.told())
  stationMissing.value = ''
  leaveStationOutage(picked[0])
  // a station the reader picked (by name, on the map, by position) is no longer the place's: the place goes
  place.value = null
  stationsNearPlace.value = []
  nearTicket++
  selectedStation.value = picked[0] ?? null
}

// ---- a place found by its name (GH-3791) ---------------------------------------------------------------------------
// The station search also finds places. A place has no forecast of its own: the closest forecast station (MOSMIX) within reach (`PLACE_REACH_KM`) is shown,
// with the others near it and how far each is; where none is within reach the page says so, names the nearest and shows no forecast as the place's. The
// place is in the link (`lat`, `lon`, `placeName`, `placeRegion`) so that a shared link shows it without asking OpenStreetMap's search again.

/** The forecast stations nearest to the place: the closest `NEAR_STATIONS_COUNT`, with their distances */
async function loadNear(): Promise<void> {
  const here = place.value
  if (!here)
    return
  const ticket = ++nearTicket
  nearState.value = 'loading'
  stationsNearPlace.value = []
  try {
    const res = await withinDeadline(signal => $fetch<{ stations: Station[] }>('/api/stations', {
      query: { ...locateNearest, latitude: here.latitude, longitude: here.longitude, rank: NEAR_STATIONS_COUNT },
      ...API_FETCH,
      signal,
    }))
    if (ticket !== nearTicket)
      return
    stationsNearPlace.value = stationsNear(here, res.stations ?? [])
    nearState.value = 'ready'
  }
  catch {
    if (ticket === nearTicket)
      nearState.value = 'failed'
  }
}

/** A place chosen in the search: its closest forecast station is picked, or none where none is within reach (the one before is not the place's) */
async function onPlace(match: PlaceMatch) {
  leaveDefaultPlace()
  cancelRestore()
  stationMissing.value = ''
  // the stations near the place are chosen from under it
  expanded.value = true
  // the position to four decimals (about 10 m), as a link keeps it and as it is sent to the backend: Photon's full precision goes nowhere
  place.value = { name: match.name, region: match.region, latitude: Number(match.latitude.toFixed(4)), longitude: Number(match.longitude.toFixed(4)) }
  selectedStation.value = null
  const lookup = loadNear()
  const ticket = nearTicket
  await lookup
  // another place or station may have been picked meanwhile: one given up long after (GH-5137) changes nothing
  if (ticket === nearTicket && nearState.value === 'ready')
    selectedStation.value = stationForPlace(stationsNearPlace.value)?.station ?? null
}

/** A station of the list under the place, chosen by the reader: the place stays, as the weather shown is still the one near it */
function onPickNear(station: Station) {
  leaveDefaultPlace()
  // chosen outside the picker: its lookups that are out are dropped all the same (GH-5200)
  picker.value?.choseByHand()
  expanded.value = true
  // the reader has chosen: what was said of the link's station is over, as with a pick in the picker
  stationMissing.value = ''
  leaveStationOutage(station)
  selectedStation.value = station
}

/** The place the link names, shown without asking the search of places; its closest station is picked where the link names no station */
async function applyPlaceFromUrl() {
  const named = placeOfQuery(query.value)
  place.value = named
  if (!named) {
    nearTicket++
    stationsNearPlace.value = []
    return
  }
  placeLookup = loadNear()
  const ticket = nearTicket
  await placeLookup
  if (ticket === nearTicket && nearState.value === 'ready' && !query.value.station && !selectedStation.value)
    selectedStation.value = stationForPlace(stationsNearPlace.value)?.station ?? null
}

/** The keys of the link that name the place, where there is one */
const placeQuery = () => place.value ? queryOfPlace(place.value) : {}

/**
 * The snow forecast of a station, for the stations that have one (the list is asked for once, `snow-stations.ts`). Out of
 * season the backend answers a 404 (`ProductOutOfSeasonError`: DWD publishes it from November to April only), and then, as
 * for any other failure of this request, there is no snow panel and nothing is said of it: the forecast is not the snow's to
 * break, and a station with no snow forecast in summer is no fault.
 */
async function fetchSnow(station: Station, ticket: number, signal: AbortSignal) {
  // what the request comes to: none, until its answer says otherwise
  let found: Value[] = []
  let units: Record<string, string> = {}
  try {
    const ids = await snowStationIds(() => withinDeadline(signal => $fetch<{ stations: Station[] }>('/api/stations', { query: snowStationsQuery(), ...API_FETCH, signal })))
    if (ticket === valuesTicket && ids.has(station.station_id)) {
      const rawParams = meteogramSnowQuery(station.station_id, unitSettings.value)
      if (selectedIssue.value)
        rawParams.issue = selectedIssue.value
      const res = await fetchRetrying(`/api/values?${new URLSearchParams(rawParams)}`, { signal, wanted: () => ticket === valuesTicket })
      if (ticket === valuesTicket && res.ok) {
        const json = await readJsonAnswer<ValuesResponse>('/api/values', res)
        units = unitsOfAnswer(json)
        found = json.values ?? []
      }
    }
  }
  catch {
    // no snow panel: the rest of the forecast stands
  }
  // answered, with none or with the snow: the chart stops expecting it (`null` is a request under way). The answer of a station
  // that was left meanwhile is not applied
  if (ticket === valuesTicket) {
    snowUnits.value = units
    snowValues.value = found
  }
}

async function fetchMeteogram(station: Station) {
  const ticket = ++valuesTicket
  // the requests of the pick before are given up: nobody reads their answers
  endValueRequests()
  const controller = valuesController = new AbortController()
  pending.value = true
  failure.value = null
  values.value = []
  issuedAt.value = null
  answered.value = false
  snowValues.value = null
  snowUnits.value = {}
  void fetchSnow(station, ticket, controller.signal)

  const rawParams = meteogramValuesQuery(station.station_id, unitSettings.value)
  if (selectedIssue.value)
    rawParams.issue = selectedIssue.value
  const params = new URLSearchParams(rawParams)

  try {
    const res = await fetchRetrying(`/api/values?${params}`, { signal: controller.signal, wanted: () => ticket === valuesTicket })
    if (ticket !== valuesTicket)
      return
    if (!res.ok) {
      const body = await res.json().catch(() => null)
      if (ticket === valuesTicket)
        failure.value = backendFailure(res.status, res.statusText, body)
      return
    }
    const json = await readJsonAnswer<ValuesResponse>('/api/values', res)
    if (ticket === valuesTicket) {
      units.value = unitsOfAnswer(json)
      values.value = json.values ?? []
      issuedAt.value = json.metadata?.data_updated_at ?? null
      skew.value = clockSkew(json.metadata)
      answered.value = true
    }
  }
  catch (e: any) {
    // a request that was given up is no failure: it was not asked for any more
    if (ticket === valuesTicket && !controller.signal.aborted)
      failure.value = failureOfFetch(e)
  }
  finally {
    if (ticket === valuesTicket)
      pending.value = false
  }
}

// the station the URL asked for last, whether it is answered, still coming or failed: asked for once, not again
// until the reader has chosen (or cleared) another
let requestedFromUrl: string | undefined
// The lookup of the link's station that no answer came to (GH-4964: nobody answered, a 429 or a 5xx, or an answer that is not the API's): it says nothing of whether
// the station is there, so the page does not start fresh and does not fall back to the place's closest station, which would be another station in the place of the
// one the link names. It says what happened, leaves the link as it is, and a Retry asks again and then loads the forecast. "Not found" (an empty list) keeps its way.
const stationOutage = ref(false)
// the text of the notice is mounted anew for each failure, so that a Retry that fails too is announced again
const stationOutages = ref(0)
// whether the Retry under way is still the latest action: a station the reader picks meanwhile (`cancelRestore`) takes its notice away at once, not when its request has answered
const stationRetryCurrent = ref(false)
const { busy: stationRetryBusy, retry: retryStation } = useRetry(() => {
  stationRetryCurrent.value = true
  return restoreFromUrl()
}, () => stationRetryCurrent.value)
const stationRetrying = computed(() => stationRetryBusy.value && stationRetryCurrent.value)
const stationNoticeShown = computed(() => stationOutage.value || stationRetrying.value)
const stationNotice = useTemplateRef<HTMLElement>('stationNotice')
// the stations near a place that could not be asked for, likewise; registered before the station's, which waits for this lookup where it has to fall back to the closest
useRetryWhenOnline(() => nearState.value === 'failed', async () => {
  // the link's station lookup, asked again meanwhile, waits for this one where it has to fall back to the closest
  placeLookup = loadNear()
  await placeLookup
  // a station of the link whose lookup is under way, or failed, is `restoreFromUrl`'s; one that was answered "not found" while there was no list to fall back to is fallen back from now
  if (nearState.value !== 'ready' || selectedStation.value || isRestoringFromUrl.value || stationOutage.value)
    return
  stationMissing.value = typeof query.value.station === 'string' ? query.value.station : ''
  selectedStation.value = stationForPlace(stationsNearPlace.value)?.station ?? null
})
// asked again when the connection returns (GH-4866), as the Retry would
useRetryWhenOnline(() => stationOutage.value, retryStation)
// the forecast's values could not be read: the Retry asks for them again, for the station that is shown
const { busy: valuesRetryBusy, retry: retryValues } = useRetry(async () => {
  if (selectedStation.value)
    await fetchMeteogram(selectedStation.value)
})
const valuesNotice = useTemplateRef<HTMLElement>('valuesNotice')
useRetryWhenOnline(() => !!failure.value && !pending.value, retryValues)
// a Retry that works takes its notice, and the focus in it, away: the focus goes on to the result, where the forecast comes
const resultRegion = useTemplateRef<HTMLElement>('resultRegion')
useFocusAfterRetry(() => stationNoticeShown.value, stationNotice, resultRegion)
useFocusAfterRetry(() => !!failure.value, valuesNotice, resultRegion, { retrying: () => valuesRetryBusy.value })
// the request of the URL's station that is the latest: the answer of an earlier one, which a later search or the
// reader's own choice has left behind, is not applied
let restoreTicket = 0
function cancelRestore() {
  restoreTicket++
  applyingUrl = false
  isRestoringFromUrl.value = false
  stationOutage.value = false
  stationRetryCurrent.value = false
}

/**
 * The reader picks a station while the notice of a lookup that failed is shown: the notice is no longer the page's, also where the pick is the station that is
 * shown (no change of it fires the watcher that does the same), and the address names the station again.
 */
function leaveStationOutage(picked: Station | undefined) {
  if (!stationOutage.value && !stationRetrying.value)
    return
  cancelRestore()
  requestedFromUrl = undefined
  if (picked && query.value.station !== picked.station_id)
    replaceQuery({ ...query.value, station: picked.station_id })
}

/**
 * The station a link names could not be found (it is not a forecast station, or the lookup failed): where the link names a place too, the page shows the
 * place's closest station as a link without a station would, and says that the station of the link was not found. Without a place there is nothing to fall back to.
 */
async function fallBackToPlace(stationId: string, ticket: number) {
  // a saved station the forecast no longer has is read at its position, as a town is
  if (defaultView.entry.value) {
    defaultView.asPosition()
    await applyPlaceFromUrl()
    return
  }
  if (!placeOfQuery(query.value))
    return
  await placeLookup
  if (ticket !== restoreTicket || selectedStation.value || nearState.value !== 'ready')
    return
  stationMissing.value = stationId
  selectedStation.value = stationForPlace(stationsNearPlace.value)?.station ?? null
}

// Auto-fetch and sync URL whenever a station is chosen or cleared
watch(selectedStation, (station) => {
  if (!applyingUrl) {
    // a lookup of the URL's station that is under way is the reader's no longer
    cancelRestore()
    selectedIssue.value = ''
    // the reader's own choice, or none, ends the memory of what the URL asked for: a station it named before may be
    // asked for again (the header's search for the station that was shown, chosen away from and searched again)
    requestedFromUrl = undefined
  }
  if (station) {
    void loadAvailableIssues(station.station_id)
  }
  else {
    // no answer of an earlier request is applied to the empty page
    issuesTicket++
    values.value = []
    snowValues.value = []
    snowUnits.value = {}
    failure.value = null
    availableIssues.value = []
    // A rejected navigation (e.g. superseded by a subsequent replace() before
    // this one resolves) would otherwise be an unhandled promise rejection.
    // not while the station of the link is being looked up: the link's station, its run and the display of the chart are still to come, and a link written now would take them away
    if (!isRestoringFromUrl.value)
      replaceQuery(placeQuery())
  }
})

// The values of the station and the run, and of the units: one request for a change of any of them, or of several together. For a station the
// reader chose, the watcher above resets the run, and as it is queued first it does so before this one runs, so the
// new station is fetched once, for the latest run. Where the URL sets the run first (`restoreFromUrl`) the flag
// `applyingUrl` keeps that watcher from resetting it. Should two requests go out anyway, the ticket keeps the latest
// answer (GH-3732)
watch([selectedStation, selectedIssue, unitsAsked], ([station]) => {
  if (station) {
    void fetchMeteogram(station)
    return
  }
  // a request that is under way answers a station that is no longer there
  valuesTicket++
  endValueRequests()
  pending.value = false
})

// Sync station + issue to URL (fires once when both change together)
watch([selectedStation, selectedIssue, place], ([station, issue, here], [before, run, was]) => {
  // not while the link's station is being looked up either: the station still shown is the one before, and writing it would take the link's away (the header's search
  // from a place view to another station: the place goes at once, the new station is still on its way)
  // (the reader's own change of the station or the run while it is looked up is written all the same: it ends the lookup, as the route watcher below sees)
  if (station && isRestoringFromUrl.value && station === before && issue === run && here !== was)
    return
  writeAddress()
})

/** The station, the run and the place shown, as the address says them */
function writeAddress() {
  const station = selectedStation.value
  const issue = selectedIssue.value
  if (!station) {
    // a place with no station within reach is in the link all the same; but not while the link's own station is being looked up (see above)
    if (place.value && !isRestoringFromUrl.value)
      replaceQuery(placeQuery())
    return
  }
  const q: Record<string, string> = { station: station.station_id, ...placeQuery() }
  if (issue)
    q.issue = issue
  // Preserve display params managed by the Meteogram component
  for (const k of ['horizon', 'panels', 'view', 'compact'] as const) {
    const v = query.value[k]
    if (v)
      q[k] = v.toString()
  }
  // A rejected navigation (e.g. superseded by a subsequent replace() before
  // this one resolves) would otherwise be an unhandled promise rejection.
  replaceQuery(q)
}

/** The reader picks something: what is shown is theirs from here, and the address says it, also where it is what was shown already */
function leaveDefaultPlace() {
  if (!defaultView.entry.value)
    return
  defaultView.end()
  void nextTick(writeAddress)
}

// the tool is set aside, not gone, while the tour shows its copy (`KeepAlive`): it adds nothing to a link made then
const aside = ref(false)
onDeactivated(() => aside.value = true)
onActivated(() => aside.value = false)
if (!props.example) {
  provideShareAddition({
    query: () => aside.value ? {} : linkOfDefault.value,
    holdsPlace: () => !aside.value && !!defaultView.entry.value,
  })
}

// Restore selected station and issue from URL query params on page load, and when the URL names another station
// while the page is shown (the search of the header goes to `/meteogram?station=…`, GH-3518)
async function restoreFromUrl() {
  const stationId = query.value.station as string | undefined
  const issueFromUrl = query.value.issue?.toString()
  if (!stationId)
    return
  requestedFromUrl = stationId
  const ticket = ++restoreTicket
  isRestoringFromUrl.value = true
  stationOutage.value = false
  try {
    const res = await withinDeadline(signal => $fetch<{ stations: Station[] }>('/api/stations', {
      query: {
        provider: MOSMIX.provider,
        network: MOSMIX.network,
        parameters: `${MOSMIX.resolution}/${MOSMIX.dataset}`,
        stations: stationId,
      },
      ...API_FETCH,
      signal,
    }))
    if (ticket !== restoreTicket)
      return
    const station = (res.stations ?? [])[0]
    if (!station)
      await fallBackToPlace(stationId, ticket)
    if (station) {
      stationMissing.value = ''
      // a link without a run is the latest one, not the run chosen for the station before
      applyingUrl = true
      // the run of the URL as it is now: a link to the same station may have taken the run away while it was looked up
      selectedIssue.value = (query.value.station === stationId ? query.value.issue?.toString() : issueFromUrl) ?? ''
      selectedStation.value = station
      // the watchers run before this resolves, and see the flag
      try {
        await nextTick()
      }
      finally {
        applyingUrl = false
      }
    }
  }
  catch (error) {
    // a lookup that was overtaken by a later one says nothing
    if (ticket !== restoreTicket)
      return
    if (isOutage(error)) {
      stationOutage.value = true
      stationOutages.value++
    }
    else {
      // the station ID in the URL may be invalid, just start fresh; with a place in the link, its closest station is shown instead
      await fallBackToPlace(stationId, ticket)
    }
  }
  finally {
    // an earlier request leaves the flags to the later one that is still under way
    if (ticket === restoreTicket) {
      applyingUrl = false
      await nextTick()
      isRestoringFromUrl.value = false
    }
  }
}
onMounted(() => {
  void restoreFromUrl()
  void applyPlaceFromUrl()
})
// the page's own choice is written to the URL as well (the watch above): only a station it did not choose is loaded
// and a station asked for already (whose answer may still be coming, or was a failure) is not asked for again
watch(() => query.value.station, (stationId) => {
  // a link without a station (the tab bar's) while the lookup of one is under way: the lookup is not wanted any
  // more, and the station it names may be asked for again
  if (!stationId) {
    // (and the notice of a lookup that failed goes with the link that named the station: its Retry would have nothing to ask for)
    if (isRestoringFromUrl.value || stationOutage.value) {
      cancelRestore()
      requestedFromUrl = undefined
    }
  }
  // the URL is back at the station that is shown (the page wrote it): what it asked for before is no longer pending
  if (stationId && stationId === selectedStation.value?.station_id) {
    requestedFromUrl = undefined
    // a search back to the station that is shown, while one for another is still being looked up, is the later one
    cancelRestore()
  }
  if (stationId && stationId !== selectedStation.value?.station_id && stationId !== requestedFromUrl) {
    // a link from elsewhere (the header's search) names a station and no place: the place of before is not this station's
    if (!placeOfQuery(query.value) && place.value)
      void applyPlaceFromUrl()
    // nor is a lookup of the station picker that is still out: the address is the later choice (GH-5229)
    picker.value?.choseByHand()
    // the station of the link is read, not chosen: its line is enough
    expanded.value = false
    // this lookup overtakes a Retry that is under way: the notice of the Retry is not the page's any more
    stationRetryCurrent.value = false
    void restoreFromUrl()
  }
})
// a link to the station that is shown, without a run (the header's search), is the latest run, as for any other
// station: the run follows the URL whenever the URL is at the station that is shown (also where its station changed
// back to it, a lookup of another having left the run alone)
watch([() => query.value.station, () => query.value.issue?.toString() ?? ''], ([station, issue]) => {
  if (issue === selectedIssue.value || isRestoringFromUrl.value || !selectedStation.value || station !== selectedStation.value.station_id)
    return
  selectedIssue.value = issue
})
/**
 * The address took over from the default place (a step forward in the history, a link): the place of the page is the one it names, or none, also where it
 * names the station that is shown or none at all
 */
// counted up to have the chart made anew, which reads the hours, panels and view of the address once, as it is made
const chartReads = ref(0)
function takeAddress() {
  chartReads.value++
  // the default's station was not looked up: the link to it is asked for on its own
  if (stationOutage.value && query.value.station)
    void restoreFromUrl()
  const named = placeOfQuery(query.value)
  if (JSON.stringify(named) === JSON.stringify(place.value))
    return
  picker.value?.choseByHand()
  expanded.value = false
  void applyPlaceFromUrl()
  // a place alone: the station still shown is not its own, and the closest one is picked where one is within reach
  if (named && !query.value.station)
    selectedStation.value = null
}
// whether the empty area, and the button in it, has made way for something else
watch(() => !!selectedStation.value || opening.value || stationNoticeShown.value || pending.value || !!error.value, chosen => emit('selection', chosen), { immediate: true })

// what the tour waits for, step by step, and what it does (GH-5035)
defineExpose({
  tourStatus: computed(() => ({
    stationReady: !!selectedStation.value,
    ready: values.value.length > 0 && !pending.value,
    failure: stationOutage.value
      ? t('meteogram.stationLookupFailed')
      : error.value ?? (answered.value && !values.value.length ? t('meteogram.chart.noData') : null),
    issuedAt: issuedAt.value,
    clockSkew: skew.value,
    earlierRuns: availableIssues.value.length > 1,
  })),
  tourRetry: () => {
    if (stationOutage.value) {
      void retryStation()
      return true
    }
    if (selectedStation.value && (pending.value || failure.value)) {
      // not `retryValues`, which does nothing while the Retry before it still waits: this gives that request up
      void fetchMeteogram(selectedStation.value)
      return true
    }
    return false
  },
})
</script>

<template>
  <div class="page-body">
    <ToolExamples v-if="!example && !selectedStation && !place && !query.station && !query.lat" tool="forecast" />
    <ToolWorkbench>
      <template #setup>
        <!-- Station search -->
        <UCard data-tour="forecast-station">
          <template #header>
            <div class="flex items-center gap-2 flex-wrap">
              <UIcon name="i-ph-map-pin" class="text-primary-600 dark:text-primary-500 shrink-0" />
              <h2 class="text-lg font-bold">
                {{ t('cardTitle.station') }}
              </h2>
              <div class="ml-auto flex items-center gap-2" data-tour="forecast-run">
                <label for="meteogram-run" class="text-xs text-gray-500 dark:text-gray-400 shrink-0">{{ t('meteogram.runLabel') }}</label>
                <select
                  id="meteogram-run"
                  v-model="selectedIssue"
                  class="text-xs rounded-md border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-900 text-gray-900 dark:text-white px-2 py-1 cursor-pointer focus:outline-none focus:ring-2 focus:ring-primary-500 dark:focus:ring-primary-400 w-48"
                  @change="leaveDefaultPlace"
                >
                  <option v-for="item in runItems" :key="item.value" :value="item.value">
                    {{ item.label }}
                  </option>
                </select>
              </div>
            </div>
          </template>
          <div class="flex flex-col gap-3">
            <div v-if="selectedStation || opening" class="flex flex-wrap items-center gap-2" data-testid="forecast-station-line">
              <p :id="lineNameId" class="min-w-0 flex-1 basis-28 break-words font-medium">
                {{ lineName }}
              </p>
              <UButton
                v-if="(selectedStation || opening) && !pinnedOpen"
                ref="foldButton"
                :label="folded ? t('compare.change') : t('compare.done')"
                size="md"
                color="neutral"
                variant="outline"
                class="min-h-11 min-w-11"
                data-print="hide"
                :aria-describedby="lineNameId"
                :aria-expanded="!folded"
                :aria-controls="pickerId"
                data-testid="forecast-station-change"
                @click="setExpanded(folded)"
              />
              <!-- the place is what is kept where there is one, the station is how it is read -->
              <SavePlace v-if="selectedStation" :draft="place ? placeDraft : stationDraft" icon-on-phone />
            </div>
            <!-- why a place is shown that the reader did not pick in this visit (GH-4877) -->
            <p v-if="defaultView.isDefault.value" class="-mt-2 flex flex-wrap items-center gap-x-2 text-sm text-muted" data-testid="forecast-default-place">
              <span>{{ t('meteogram.defaultPlace') }}</span>
              <span aria-hidden="true">·</span>
              <NuxtLink :to="localePath('/places')" class="inline-flex min-h-6 items-center underline">
                {{ t('places.title') }}
              </NuxtLink>
            </p>
            <!-- folded away by height and visibility, not `display`: a map made while it is folded is laid out at its size, and nothing in it takes the focus -->
            <!-- a reader who has gone into it (the focus, or a click, which a scroll does not make) keeps it open: a station that arrives by itself does not fold it from under
                 them. The click is captured, so that it comes before the pick it may make, which folds -->
            <div
              :id="pickerId"
              ref="pickerBox"
              class="flex flex-col gap-3"
              :class="folded ? 'invisible -mt-3 h-0 overflow-hidden' : ''"
              data-testid="forecast-picker"
              @focusin="expanded = true"
              @click.capture="expanded = true"
            >
              <StationPicker
                ref="picker"
                tool="forecast"
                :hold-map="mapHeld"
                :stations="stations"
                :selected="selectedStationsArray"
                :loading="stationsLoading"
                :error="stationsFailed"
                :locate="locateNearest"
                :name-query="locateNearest"
                :network="MOSMIX_NETWORK"
                places
                @update:selected="onPick"
                @picked-again="leaveDefaultPlace"
                @update:place="onPlace"
                @update:open="onPickerWants"
                @update:mode="onPickerWants($event === 'map')"
              />
              <PlaceStations
                v-if="place"
                class="mt-3"
                :place="place"
                :near="stationsNearPlace"
                :state="nearState"
                :selected-id="selectedStation?.station_id"
                :missing-station="stationMissing"
                @pick="onPickNear"
              >
                <template #actions>
                  <!-- with a station shown, the line above keeps the place; while the stations are looked up there is none, as it would go again with the station -->
                  <SavePlace v-if="!selectedStation && nearState !== 'loading'" :draft="placeDraft" />
                </template>
              </PlaceStations>
            </div>
          </div>
        </UCard>
      </template>
      <template #result>
        <div ref="resultRegion" tabindex="-1" class="outline-none">
          <!-- the station of the link could not be looked up (GH-4964): told as that, with the link as it is and no other station in its place; the notice stays while its Retry is under way -->
          <div v-if="stationNoticeShown" ref="stationNotice" data-testid="forecast-station-outage" data-example-result>
            <UAlert color="error" variant="subtle" icon="i-ph-warning-circle">
              <template #title>
                <span :key="stationOutages" role="alert" data-testid="forecast-station-outage-text">{{ t(defaultView.entry.value ? 'meteogram.defaultLookupFailed' : 'meteogram.stationLookupFailed') }}</span>
              </template>
              <template #actions>
                <RetryButton :busy="stationRetrying" data-testid="forecast-station-retry" @retry="retryStation" />
              </template>
            </UAlert>
          </div>

          <!-- Loading state -->
          <div v-else-if="pending || opening" data-example-result class="flex items-center justify-center gap-3 py-12 text-gray-500 dark:text-gray-400">
            <UIcon name="i-ph-circle-notch" class="w-6 h-6 animate-spin text-primary-600 dark:text-primary-500" />
            <span>{{ t('meteogram.loading') }}</span>
          </div>

          <!-- Error state: the forecast's values could not be read; a Retry asks for them again (GH-4964) -->
          <div v-else-if="error" ref="valuesNotice" data-testid="forecast-values-failed" data-example-result>
            <UAlert color="error" variant="subtle" icon="i-ph-warning-circle">
              <template #title>
                <span role="alert">{{ error }}</span>
              </template>
              <template #actions>
                <RetryButton data-testid="forecast-values-retry" @retry="retryValues" />
              </template>
            </UAlert>
          </div>

          <!-- Meteogram chart -->
          <UCard v-else-if="selectedStation && values.length > 0">
            <template #header>
              <div class="flex flex-wrap items-center gap-2">
                <UIcon name="i-ph-cloud-sun" class="text-primary-600 dark:text-primary-500" />
                <h2 class="min-w-0 break-words text-lg font-bold" data-example-result>
                  {{ selectedStation.name }}
                </h2>
                <span class="text-gray-500 dark:text-gray-400 text-sm">({{ selectedStation.station_id }})</span>
                <!-- one item of the row, so that the two wrap together -->
                <div class="ml-auto flex items-center gap-2">
                  <UButton
                    :to="`/widget?station=${selectedStation.station_id}`"
                    target="_blank"
                    icon="i-ph-picture-in-picture"
                    size="xs"
                    variant="ghost"
                    color="neutral"
                    :title="t('meteogram.openWidget')"
                  />
                  <UButton
                    v-if="image"
                    type="button"
                    icon="i-ph-image"
                    size="xs"
                    variant="ghost"
                    color="neutral"
                    :title="t('share.copyForecastImage')"
                    :aria-label="t('share.copyForecastImage')"
                    data-testid="copy-image-address"
                    @click="copyImageAddress"
                  />
                </div>
              </div>
            </template>
            <!-- DWD's warnings whose polygon contains the forecast point (GH-4295), over the chart: a polite status, and rows that open to DWD's own words -->
            <WarningsBanner
              v-if="selectedStation.latitude != null && selectedStation.longitude != null"
              :point="{ latitude: selectedStation.latitude, longitude: selectedStation.longitude }"
              map-link
              id-prefix="forecast-banner"
              class="mb-4"
            />
            <Meteogram
              :key="chartReads"
              :values="values"
              :snow-values="snowValues"
              :station-name="selectedStation.name"
              :station-coords="{ latitude: selectedStation.latitude, longitude: selectedStation.longitude }"
              :units="unitsOfForecast"
            />
            <!-- the warnings are DWD's and cover Germany (GH-4328): a station elsewhere has no banner, and this line, with the credits, says why, so that a
               forecast without a warning is never read as a day without one -->
            <p class="mt-1 px-1 text-sm text-muted" data-testid="meteogram-warnings-note">
              {{ t('meteogram.warningsNote') }}
            </p>
            <!-- DWD's UV index and pollen load for today, tomorrow and the day after: after the credits and their note, Germany only, and only for the parts that were answered -->
            <UvPollenPanel :uv="uvAnswer" :pollen="pollenAnswer" :zone="stationZone" class="mt-5" />
          </UCard>

          <!-- Empty state before selection -->
          <ToolPlaceholder v-else-if="!selectedStation" tool="forecast">
            <TourStartButton v-if="!example" place="empty" still @press="emit('tour')" />
          </ToolPlaceholder>
        </div>
      </template>
    </ToolWorkbench>
  </div>
</template>
