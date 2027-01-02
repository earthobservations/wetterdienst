<script setup lang="ts">
import type { Station } from '#shared/types/api'
import type { GhcnStationColumns } from '#shared/types/ghcn-stations'
import type { PlaceMatch } from '#shared/utils/places'
import type { GhcnStep } from '~/utils/compare-ghcn'
import type { CompareLink, CompareSideLink, CompareSource, CompareView, SideLetter } from '~/utils/compare-link'
import type { PlaceResolution } from '~/utils/compare-place'
import type { SideFacts } from '~/utils/compare-report'
import type { CompareFetch, CompareRecords } from '~/utils/compare-source'
import type { Point } from '~/utils/map-tool'
import type { PlaceInLink } from '~/utils/place-link'
import LoadingProgress from '~/components/LoadingProgress.vue'
import ToolExamples from '~/components/ToolExamples.vue'
import { API_FETCH } from '~/utils/api-answer'
import { describeFetchError } from '~/utils/api-error'
import { downloadBlob } from '~/utils/chart-image'
import { ESTIMATE, estimateId, fetchSideRecords, isEstimateId, nearbyStation } from '~/utils/compare-estimate'
import { fetchGhcnRecords } from '~/utils/compare-ghcn'
import { compareLinkOfQuery, DEFAULT_PERIOD, MAX_SIDES, MIN_SIDES, queryOfCompareLink, SIDE_LETTERS } from '~/utils/compare-link'
import { COMPARE_MEASURES } from '~/utils/compare-measures'
import { listedNear, placeNote, resolvePlace, resolveWeatherPlace } from '~/utils/compare-place'
import { briefLine, compareCsv, compareFilename, honestyLines, measureLabel, monthNames, monthRows, summaryRows, unitOf } from '~/utils/compare-report'
import { differencePairs, ghcnYearsNeeded, MAX_PERIOD_YEARS, MIN_SHARED_YEARS, overlapOf, periodLength, rollUpAll } from '~/utils/compare-rollup'
import { fetchCompareStations } from '~/utils/compare-source'
import { GHCN_STATIONS_ROUTE, stationsOfColumns } from '~/utils/ghcn-stations'
import { distanceKm } from '~/utils/map-tool'
import { isReporting } from '~/utils/place-stations'
import { processingNote } from '~/utils/processing-note'
import { GHCN_LIST_TIMEOUT_MS, withinDeadline } from '~/utils/within-deadline'

// The comparison of two to four stations or places (GH-4826, GH-4871): the climate summary of each side over the years all have. A side is a station of DWD's observations that has the
// monthly values, or a place found by its name, which stands for the closest such station within 50 km (named, with its distance and height). One request for all
// (`statistics`, by year and month) is rolled up here (`compare-rollup.ts`) to the figures of a year and of the twelve months, over the years in which every side has all
// twelve months; the differences, each side's from the reference (B - A unless another is chosen), are made over those years only. What is compared, over what, what was left out and what differs besides the weather is said above
// the result in every state, and in the file. The page is a tool (`utils/sections.ts`), and the Explorer, the map, the stripes and the search link to it.

const { t } = useI18n()
const localePath = useAppLocalePath()
const formatLanguage = useFormatLanguage()
const creditLine = useCreditLine()
const route = useRoute()
const router = useRouter()

const MAX_YEAR = new Date().getUTCFullYear()

// ---- the link ---------------------------------------------------------------------------------------------------------------

const initial: CompareLink = compareLinkOfQuery(route.query)

/** A side as the page holds it: the station's id once there is one, and the place it stands for where the reader chose a place */
interface SideChoice {
  /** What the side's chooser is keyed by, so that taking one away takes its own state with it */
  key: number
  id: string | null
  place: PlaceInLink | null
  /** Whether the station was found for the place by the page and not chosen by the reader or named by a link: only such a station follows a change of the years */
  auto?: boolean
  /** Of a side that is an estimate: the station the reader had picked for the place before, which the way back returns to */
  before?: string | null
}

let lastKey = 0
const choiceOf = (side: CompareSideLink | null): SideChoice => ({ key: ++lastKey, id: side?.id ?? null, place: side?.place ?? null })
const sides = ref<SideChoice[]>(initial.sides.map(choiceOf))
/** What was said when a side was taken away for its short record, read out before the next state, until the sides change again */
const removed = ref('')

/** The slot of the side the differences are taken from */
const reference = ref(initial.reference)
const view = ref<CompareView>(initial.view)
const source = ref<CompareSource>(initial.source ?? 'dwd')
/** What was said when the source was changed, which empties the sides, until one is chosen */
const switched = ref(false)
const sourceItems = computed(() => [
  { value: 'dwd' as const, label: t('compare.ghcn.sourceDwd'), icon: 'i-ph-map-pin' },
  { value: 'ghcn' as const, label: t('compare.ghcn.sourceGhcn'), icon: 'i-ph-globe-hemisphere-west' },
])
function changeSource(next: CompareSource) {
  if (next === source.value)
    return
  switched.value = sides.value.some(side => side.id !== null || side.place !== null)
  removed.value = switched.value ? t('compare.ghcn.switched') : ''
  source.value = next
  reference.value = 0
  sides.value = [choiceOf(null), choiceOf(null)]
}
const firstYear = ref<number | null>(initial.period.from)
const lastYear = ref<number | null>(initial.period.to)

/** The period the years of the fields make, or null where they are none: the request is not sent for it */
const period = computed(() => {
  const from = firstYear.value
  const to = lastYear.value
  if (from === null || to === null || !Number.isInteger(from) || !Number.isInteger(to))
    return null
  const length = to - from + 1
  return from >= 1800 && to <= MAX_YEAR && length >= MIN_SHARED_YEARS && length <= MAX_PERIOD_YEARS ? { from, to } : null
})
/** The years of the fields once they have rested: each step of a spinner is a valid period, and each is a request of two stations' seven parameters */
const askedPeriod = ref(period.value)
watchDebounced(period, (now) => {
  askedPeriod.value = now
}, { debounce: 400 })
const isStandardPeriod = computed(() => firstYear.value === DEFAULT_PERIOD.from && lastYear.value === DEFAULT_PERIOD.to)
function resetPeriod() {
  firstYear.value = DEFAULT_PERIOD.from
  lastYear.value = DEFAULT_PERIOD.to
  // the button goes with the standard years: the focus goes to the first field, not to the page
  void nextTick(() => document.querySelector<HTMLElement>('[data-testid="compare-first-year"]')?.focus())
}

function linkOf(): CompareLink {
  const sideOf = (side: SideChoice): CompareSideLink | null => side.id !== null ? { id: side.id, place: side.place } : null
  return { source: source.value, sides: sides.value.map(sideOf), reference: reference.value, view: view.value, period: period.value ?? DEFAULT_PERIOD }
}

// A link that arrives while the page is open (the search's "Compare", the back button) is the comparison the page shows now: what the page wrote itself is the
// state it holds, so only an address that says something else changes it
watch(() => route.query, (query) => {
  const link = compareLinkOfQuery(query)
  if (JSON.stringify(queryOfCompareLink(link)) === JSON.stringify(queryOfCompareLink(linkOf())))
    return
  removed.value = ''
  switched.value = false
  // a side that stands for the same station and place keeps its chooser; another is a new one
  sides.value = link.sides.map((side, index) => {
    const next = choiceOf(side)
    const before = sides.value[index]
    return before && before.id === next.id && before.place?.name === next.place?.name ? { ...next, key: before.key } : next
  })
  reference.value = link.reference
  view.value = link.view
  source.value = link.source ?? 'dwd'
  firstYear.value = link.period.from
  lastYear.value = link.period.to
  // a link is no edit of a field: its years are asked for at once, with its stations
  askedPeriod.value = link.period
})

/** The writes of the address that are on their way: the address does not say yet what an earlier write will make it say */
let writing = 0
watch([sides, reference, view, period, source], () => {
  const query = queryOfCompareLink(linkOf())
  // an address that says it already is not written again: a navigation the reader has started is cancelled by a write, even by one that changes nothing
  if (!writing && JSON.stringify(query) === JSON.stringify(queryOfCompareLink(compareLinkOfQuery(route.query))))
    return
  writing++
  void router.replace({ query }).catch(() => {}).finally(() => {
    writing--
  })
}, { deep: true })

// ---- the stations -----------------------------------------------------------------------------------------------------------

const compareFetch: CompareFetch = (url, options) => $fetch<never>(url, { ...options, ...API_FETCH })
/** The source whose list failed: the error and the list of the one before stand until the new one is in */
const failedSource = ref<CompareSource | null>(null)
const { data: stationsData, pending: stationsPending, error: stationsError, refresh: refreshStations } = useAsyncData(
  'compare-stations',
  // a list that no answer comes to is given up, and is a failure like any other (GH-5094)
  async () => {
    const of = source.value
    const list = await withinDeadline(async signal => of === 'dwd'
      ? await fetchCompareStations((url, options) => compareFetch(url, { ...options, signal }))
      : { stations: stationsOfColumns(await $fetch<GhcnStationColumns>(GHCN_STATIONS_ROUTE, { ...API_FETCH, signal })) as Station[], outage: false }, of === 'dwd' ? undefined : GHCN_LIST_TIMEOUT_MS).catch((error: unknown) => {
      // a late failure of the list of the source left behind takes no notice away from the one chosen
      if (of === source.value)
        failedSource.value = of
      throw error
    })
    return { ...list, source: of }
  },
  { watch: [source] },
)
/** The list could not be had, or DWD did not deliver all of it: no station is then said not to be in it, and none is said to be missing near a place */
const listFailed = computed(() => (!!stationsError.value && failedSource.value === source.value) || (!!stationsData.value?.outage && stationsData.value.source === source.value))
// asked again when the connection returns, as the Retry would (GH-4866)
useRetryWhenOnline(() => listFailed.value && !stationsPending.value, () => refreshStations())
/** The last whole list: a list that may be partial is no list (a place would take a station of the part there is, and keep it), and a failed Retry does not take away the one the page has */
const wholeList = shallowRef<{ source: CompareSource, stations: Station[] }>({ source: initial.source ?? 'dwd', stations: [] })
watch(stationsData, (list) => {
  if (list && !list.outage)
    wholeList.value = { source: list.source, stations: list.stations }
}, { immediate: true })
const everyStation = computed<Station[]>(() => wholeList.value.source === source.value ? wholeList.value.stations : [])
/** The years a place's station has to cover: the last whole ones asked for, which stay while a field is being written anew */
const lastPeriod = ref(askedPeriod.value ?? DEFAULT_PERIOD)
watch(askedPeriod, (now) => {
  // what was said of a side taken away was said of the years before
  removed.value = ''
  // the same years in a new object (a field written again, a link) are no change: the list of the stations, and what was told of a position, stay
  if (now && (now.from !== lastPeriod.value.from || now.to !== lastPeriod.value.to))
    lastPeriod.value = now
})
const placePeriod = () => lastPeriod.value
/** The stations offered: of GHCN's 133,000 those with data in the period (of any element: the list says no more). Whether a record is long enough is the place's to judge */
const stations = computed<Station[]>(() => {
  if (source.value === 'dwd')
    return everyStation.value
  const years = lastPeriod.value
  return everyStation.value.filter((station) => {
    const first = station.start_timestamp ? Number(station.start_timestamp.slice(0, 4)) : null
    const last = station.end_timestamp ? Number(station.end_timestamp.slice(0, 4)) : years.to
    return first !== null && first <= years.to && last >= years.from
  })
})
const stationsById = computed(() => new Map(everyStation.value.map(station => [station.station_id, station])))
/** The stations a place may stand for: the ones that still report (a closed one has no weather now) */
const candidates = computed(() => stations.value.filter(station => isReporting(station)))

/** An estimate for a place stands in a side like a station, at the place, with no height (GH-5424) */
const estimateStation = (place: PlaceInLink): Station => ({ station_id: estimateId(place), name: t('compare.estimate.name', { place: place.name }), latitude: place.latitude, longitude: place.longitude, elevation: null, region: place.region } as Station)
function stationOf(side: SideChoice): Station | null {
  if (side.id === ESTIMATE)
    return side.place ? estimateStation(side.place) : null
  return side.id ? stationsById.value.get(side.id) ?? null : null
}
/** A station of a link that the list has not: told beside its side, once the list is in */
const unknownIds = computed(() => sides.value.map(side => stationsData.value?.source === source.value && !listFailed.value && side.id && side.id !== ESTIMATE && !stationsById.value.has(side.id) ? side.id : null))

/** The station that stands for a place, or the reader's position */
function stationForPlaceOf(place: Point) {
  const years = placePeriod()
  if (source.value === 'dwd')
    return resolvePlace(place, candidates.value, years)
  // a record is long enough as a month's average needs it: 80 % of the years
  return resolveWeatherPlace(place, candidates.value, years, Date.now(), ghcnYearsNeeded(years))
}
/** Why a place or a position takes the station it takes */
function noteOf(place: Point, found: PlaceResolution) {
  const years = placePeriod()
  return placeNote(found, source.value === 'ghcn' ? resolvePlace(place, candidates.value, years, Date.now(), ghcnYearsNeeded(years)) : null)
}
/** A position takes the station a town there would take, and is told what a town is told of it */
function atPosition(point: Point) {
  const found = stationForPlaceOf(point)
  if (!found)
    return null
  const note = noteOf(point, found)
  return {
    station: found.station.station,
    closer: note && note.kind !== 'short' ? { station: note.closer.station, why: note.kind === 'wmo' ? 'wmo' as const : 'record' as const } : undefined,
    short: note?.kind === 'short' ? { from: placePeriod().from, to: placePeriod().to } : undefined,
  }
}
/** Made anew with the years: what the picker told of a position was said of the years before */
const stationAtPosition = computed(() => {
  void lastPeriod.value
  return (point: Point) => atPosition(point)
})
const resolutionOf = (side: SideChoice) => side.place ? stationForPlaceOf(side.place) : null

// A place chosen before the list of stations was in has no station yet: it gets its station as soon as the list is (also after a Retry)
watch(candidates, () => {
  let changed = false
  const next = sides.value.map((side) => {
    if (!side.place || side.id !== null)
      return side
    const found = resolutionOf(side)
    if (!found)
      return side
    changed = true
    return { ...side, id: found.station.station.station_id, auto: true }
  })
  if (changed)
    sides.value = next
})

// A change of the years moves the station of a place that the page found, and only of such a place: a station the reader chose, or a link names, stays
watch(askedPeriod, (now) => {
  // a field that is empty or half typed is no period: the station of a place stays where it is until there is one
  if (!now)
    return
  let changed = false
  const next = sides.value.map((side) => {
    if (!side.place || !side.auto)
      return side
    const found = resolutionOf(side)
    if (!found || found.station.station.station_id === side.id)
      return side
    changed = true
    return { ...side, id: found.station.station.station_id }
  })
  if (changed)
    sides.value = next
})

/** The stations under a place: the nearest five, and the one in use and the one the page would choose where they are farther */
const near = computed(() => sides.value.map(side => side.place ? listedNear(side.place, candidates.value, [side.id, resolutionOf(side)?.station.station.station_id]) : []))
/** What the page made of each place: the closer station it passed over for its short record, or that none has a record long enough (only where the station in use is the one it found) */
const placeNotes = computed(() => sides.value.map((side) => {
  const found = resolutionOf(side)
  const years = placePeriod()
  if (!found || found.station.station.station_id !== side.id)
    return null
  const note = noteOf(side.place!, found)
  if (!note)
    return null
  return note.kind === 'wmo' ? { kind: note.kind, closer: note.closer } : { ...note, from: years.from, to: years.to }
}))

function setSide(index: number, choice: Omit<SideChoice, 'key'>) {
  removed.value = ''
  switched.value = false
  sides.value = sides.value.map((side, at) => at === index ? { ...choice, key: side.key } : side)
}

function onPickStation(index: number, station: Station | null) {
  setSide(index, { id: station?.station_id ?? null, place: null })
}

function onPickNear(index: number, station: Station) {
  setSide(index, { id: station.station_id, place: sides.value[index]!.place, auto: false })
}

function onPickPlace(index: number, match: PlaceMatch) {
  const place: PlaceInLink = { name: match.name, region: match.region, latitude: Number(match.latitude.toFixed(4)), longitude: Number(match.longitude.toFixed(4)) }
  const found = stationForPlaceOf(place)
  setSide(index, { id: found?.station.station.station_id ?? null, place, auto: true })
}

/** Whether a place is compared by a station or by an estimate; `closest` asks for the closest station, whatever was picked before */
function onMethod(index: number, method: 'station' | 'estimate', closest = false) {
  const side = sides.value[index]!
  // the control also tells of a click on what is already chosen: that keeps the station the reader or a link chose
  if (method === (side.id === ESTIMATE ? 'estimate' : 'station'))
    return
  const place = side.place!
  if (method === 'estimate')
    setSide(index, { id: ESTIMATE, place, before: side.auto ? null : side.id })
  else if (side.before && !closest)
    setSide(index, { id: side.before, place, auto: false })
  else
    setSide(index, { id: stationForPlaceOf(place)?.station.station.station_id ?? null, place, auto: true })
}

/** The sides as they are shown, by their key: the way back to the closest station is offered beside the result too, and is the side's own */
const sideViews = new Map<number, { useClosest: () => void }>()
function keepSide(key: number, view: unknown) {
  if (view)
    sideViews.set(key, view as { useClosest: () => void })
  else
    sideViews.delete(key)
}
function swap() {
  removed.value = ''
  sides.value = [sides.value[1]!, sides.value[0]!]
}

const setupCard = ref<HTMLElement | null>(null)
async function addSide() {
  removed.value = ''
  sides.value = [...sides.value, choiceOf(null)]
  const letter = SIDE_LETTERS[sides.value.length - 1]!.toLowerCase()
  await nextTick()
  setupCard.value?.querySelector<HTMLElement>(`[data-testid="compare-side-${letter}"] button[aria-haspopup="listbox"]`)?.focus()
}
/** Takes a side away: the ones after it move up a letter, and the reference stays the station it was (the first one, where it was taken) */
function dropSide(index: number) {
  removed.value = ''
  reference.value = reference.value === index ? 0 : reference.value > index ? reference.value - 1 : reference.value
  sides.value = sides.value.filter((_, at) => at !== index)
}
async function removeSide(index: number) {
  dropSide(index)
  await nextTick()
  setupCard.value?.querySelector<HTMLElement>('[data-testid="compare-add"]')?.focus()
}

// ---- the places of a link, once the list is in --------------------------------------------------------------------------------

// A link names the station of a place and the place's position: the list says nothing of the place, so it is shown as the link has it. Nothing to look up.

// ---- the answer -------------------------------------------------------------------------------------------------------------

type Status = 'idle' | 'loading' | 'failed' | 'cancelled' | 'done'

/** The slots that have a station of the list, and their stations */
const chosen = computed(() => sides.value.map((side, slot) => ({ slot, station: stationOf(side) })).filter((entry): entry is { slot: number, station: Station } => entry.station !== null))
/** The stations asked for, once two sides or more have one and no two have the same, in the order of the sides. A third or fourth side still to be chosen is waited for by nobody */
const asked = computed(() => {
  // an estimate needs no list: until the list is in, the other sides are waited for and not left out of the comparison
  // a list DWD did not deliver whole is no list, and a place may not have its station yet
  const listIn = stationsData.value?.source === source.value && !listFailed.value
  if (!listIn && sides.value.some(side => (side.id !== null || side.place) && !stationOf(side)))
    return null
  const ids = chosen.value.map(entry => entry.station.station_id)
  return ids.length >= MIN_SIDES && new Set(ids).size === ids.length ? ids : null
})

/** Whether DWD did not deliver every file or station of the answer: an outage, which is no gap in the record and is asked for again, not kept */
const hasOutage = (read: CompareRecords) => read.warnings.some(warning => warning.code === 'file-skipped')

const hasLeftOut = (read: CompareRecords) => [...read.estimates?.values() ?? []].some(estimate => estimate.leftOut)

const records = shallowRef<CompareRecords | null>(null)
const status = ref<Status>('idle')
const failure = ref('')
/** What of a GHCN comparison is being read */
const step = ref<GhcnStep>('temperatures')
const loadingLabel = computed(() => {
  if (source.value === 'dwd')
    return t('compare.loading')
  const names = chosen.value.map(entry => entry.station.name ?? entry.station.station_id).join(', ')
  return t(step.value === 'temperatures' ? 'compare.ghcn.loadingTemperatures' : 'compare.ghcn.loadingRest', { stations: names })
})
/** The answers kept for the visit, by the stations and the years: a swap, a switch of the view or a return to a pair shown before asks nothing */
const answers = new Map<string, CompareRecords>()
let generation = 0
/** The request of the latest load, which Cancel and the next load give up, one that asks for nothing as well (GH-5213) */
let loading: AbortController | null = null

const requestKey = computed(() => asked.value && askedPeriod.value ? `${source.value}|${[...asked.value].sort().join(',')}|${askedPeriod.value.from}/${askedPeriod.value.to}` : null)
/** The years the records in hand were read for: the roll-up is made over them, not over what the fields say now */
const loadedPeriod = ref<{ from: number, to: number } | null>(null)

/**
 * With `keep`, what is on the screen stays where the asking fails or leaves a station unread (the reader has not asked), and, where that is a comparison
 * (`compared`), until a whole answer has come to replace it
 */
async function load(keep = false, compared = false) {
  const ids = asked.value
  const years = askedPeriod.value
  const key = requestKey.value
  const mine = ++generation
  // whatever was asked for before is read by nobody: it is stopped, so that the server does not read on for it
  loading?.abort()
  loading = null
  if (!ids || !years || !key) {
    records.value = null
    status.value = 'idle'
    return
  }
  const kept = answers.get(key)
  if (kept) {
    records.value = kept
    loadedPeriod.value = years
    status.value = 'done'
    return
  }
  if (!keep) {
    status.value = 'loading'
    failure.value = ''
  }
  const { signal } = loading = new AbortController()
  const request: CompareFetch = (url, options) => compareFetch(url, { ...options, signal })
  try {
    const read = source.value === 'ghcn'
      ? await fetchGhcnRecords(request, [...ids].sort(), years, (now) => {
          if (mine === generation)
            step.value = now
        }, signal)
      : await fetchSideRecords(request, [...ids].sort(), years)
    if (mine !== generation || (keep && (read.notRead.length || read.failed?.length || (compared && hasOutage(read)))))
      return
    // an answer that left a station unread, or in which DWD did not deliver every file, is shown as far as it goes and not kept: a later look asks again
    // nor is an estimate the server left source data out of
    if (!read.notRead.length && !read.failed?.length && !hasOutage(read) && !hasLeftOut(read))
      answers.set(key, read)
    records.value = read
    loadedPeriod.value = years
    status.value = 'done'
  }
  catch (error) {
    if (mine !== generation || keep)
      return
    console.error('Failed to load the comparison:', error)
    failure.value = describeFetchError(error)
    records.value = null
    status.value = 'failed'
  }
}
watch(requestKey, () => void load(), { immediate: true })

/** What is loading is shown: from the first moment, before `load` has set the status */
const isLoading = computed(() => status.value === 'loading' || status.value === 'idle')

/** Gives up the load under way (GH-5211): the stations and years stay as chosen, and Retry asks for them again */
const resultStatus = ref<HTMLElement | null>(null)
async function cancelLoad() {
  generation++
  loading?.abort()
  records.value = null
  status.value = 'cancelled'
  // the button that gave the load up goes with it: the focus goes to the way back
  await nextTick()
  resultStatus.value?.querySelector('button')?.focus()
}

/** Where the focus goes when the button that had it goes: the heading of the result */
const resultHeading = ref<HTMLElement | null>(null)
function focusHeading() {
  resultHeading.value?.focus()
}
function retryCancelled() {
  focusHeading()
  void load()
}

// ---- the result ---------------------------------------------------------------------------------------------------------------

function factsOf(index: number): SideFacts | null {
  const side = sides.value[index]!
  const station = stationOf(side)
  if (!station)
    return null
  const estimated = side.id === ESTIMATE
  const found = estimated ? records.value?.estimates?.get(station.station_id) : undefined
  const place = !estimated && side.place && station.latitude != null && station.longitude != null
    ? { name: side.place.name, distanceKm: distanceKm(side.place, { latitude: station.latitude, longitude: station.longitude }) }
    : null
  return {
    letter: SIDE_LETTERS[index]!,
    id: station.station_id,
    name: station.name ?? station.station_id,
    elevation: station.elevation ?? null,
    latitude: station.latitude ?? null,
    longitude: station.longitude ?? null,
    place,
    ...(estimated
      ? { estimate: { place: side.place!.name, stations: found?.stations.length ?? 0, heights: found?.heights ?? null, nearby: nearbyStation(found?.stations ?? []), leftOut: found?.leftOut } }
      : {}),
  }
}

/** The sides compared, in the order of their letters */
const facts = computed(() => asked.value ? chosen.value.map(entry => factsOf(entry.slot)!) : null)
/** The place of the reference among them: the first, where its slot has no station */
const referenceIndex = computed(() => Math.max(0, chosen.value.findIndex(entry => entry.slot === reference.value)))
const many = computed(() => (facts.value?.length ?? 0) > MIN_SIDES)

/** What the answer on the screen says of the estimate of a side, or null */
function estimateOf(side: SideChoice) {
  if (side.id !== ESTIMATE || !side.place || status.value !== 'done')
    return null
  return records.value?.estimates?.get(estimateId(side.place)) ?? null
}

/** The sides that have no monthly values in these years, as the answer has none for them */
const withoutValues = computed(() => {
  const read = records.value
  if (!read || !facts.value)
    return []
  return facts.value.filter(side => !read.months.has(side.id) && !read.notRead.includes(side.id))
})
const unread = computed(() => facts.value && records.value ? facts.value.filter(side => records.value!.notRead.includes(side.id)) : [])
/** Whether there is a comparison to show: every side was read and each has values */
const complete = computed(() => status.value === 'done' && !!facts.value && !!records.value && !withoutValues.value.length && !unread.value.length)

const context = computed(() => {
  const read = records.value
  const years = loadedPeriod.value
  const sidesFacts = facts.value
  if (!complete.value || !read || !years || !sidesFacts)
    return null
  const months = sidesFacts.map(side => read.months.get(side.id) ?? {})
  const estimated = sidesFacts.map(side => !!side.estimate)
  const rollups = rollUpAll(months, years, source.value, estimated)
  return {
    source: source.value,
    sides: sidesFacts,
    reference: referenceIndex.value,
    period: years,
    rollups,
    overlap: overlapOf(rollups, years),
    // what the first two have in common, then with each side added: what an added side costs
    sharedByCount: months.slice(1).map((_, index) => overlapOf(rollUpAll(months.slice(0, index + 2), years, source.value, estimated.slice(0, index + 2)), years).shared),
    units: read.units,
    failed: read.failed,
    outage: hasOutage(read),
    language: formatLanguage.value,
    t,
  }
})

/**
 * Where three or four sides have too few years in common for any figure: how many they have, and the side whose removal leaves the most, if that is enough.
 * Not where DWD did not deliver every file, or the server left source data out of an estimate: the years may be missing for that reason, and no station
 * is to blame. `estimated`: a count of days of the stations has a figure all the same, so what is said is said of the estimated values only (GH-5424).
 */
const short = computed(() => {
  const read = records.value
  const years = loadedPeriod.value
  const found = facts.value
  if (source.value === 'ghcn' || status.value !== 'done' || !read || !years || !found || !many.value || unread.value.length || hasOutage(read) || hasLeftOut(read))
    return null
  const months = found.map(side => read.months.get(side.id) ?? {})
  const sharedOf = (kept: number[]) => overlapOf(rollUpAll(kept.map(at => months[at]!), years, 'dwd', kept.map(at => !!found[at]!.estimate)), years).shared
  const all = found.map((_, index) => index)
  const shared = sharedOf(all)
  if (shared >= MIN_SHARED_YEARS)
    return null
  let best: { slot: number, letter: SideLetter, name: string, shared: number } | null = null
  for (const [index, side] of found.entries()) {
    const left = sharedOf(all.filter(at => at !== index))
    // of two that leave as many, the later one, which was the one added
    if (left >= MIN_SHARED_YEARS && left >= (best?.shared ?? 0))
      best = { slot: chosen.value[index]!.slot, letter: side.letter, name: side.name, shared: left }
  }
  return { shared, best, estimated: !!context.value && rollUpAll(months, years, 'dwd', found.map(side => !!side.estimate)).some(rollup => rollup.usable) }
})

function removeForYears() {
  const best = short.value?.best
  if (!best)
    return
  dropSide(best.slot)
  removed.value = t('compare.short.removed', { station: best.name })
  // the button goes with the side: the focus goes to the result it asked for
  focusHeading()
}

const leftOutNow = computed(() => status.value === 'done' && !!records.value && hasLeftOut(records.value))
/** The sides whose estimate lacks source data and still has values: one with none offers the closest station itself */
const leftOutSides = computed(() => sides.value.flatMap((side, index) => {
  const estimate = side.id === ESTIMATE ? estimateOf(side) : null
  return estimate?.leftOut && !estimate.empty ? [{ key: side.key, letter: SIDE_LETTERS[index]! }] : []
}))
const outageNow = computed(() => !!records.value && hasOutage(records.value))
// a comparison that failed, or left something unread, is asked for again when the connection returns (GH-4866); one on the screen is not taken away for it
useRetryWhenOnline(() => status.value === 'failed' || (status.value === 'done' && (unread.value.length > 0 || outageNow.value || !!records.value?.failed?.length)), () => load(status.value === 'done', complete.value))
const honesty = computed(() => context.value ? honestyLines(context.value) : [])
// where the page says above the table why there is no figure, the rows keep their dash and say no more; a count of days it does not speak of says why itself
const rows = computed(() => context.value ? summaryRows(context.value).map(row => short.value && !row.values && !(short.value.estimated && row.noEstimate) ? { ...row, note: null } : row) : [])
/** The short line above the table: the years, the period and the height; the rest is behind "Details" */
const brief = computed(() => context.value ? briefLine(context.value) : '')
/** What changes how the numbers may be read stays in sight: the years a side lacks, the measures with too few years, an outage */
const leftLines = computed(() => honesty.value.filter(line => line.group === 'left' && !(short.value && line.id === 'noFigure')))
const DETAIL_GROUPS = ['what', 'over', 'differs'] as const
const detailsByGroup = computed(() => DETAIL_GROUPS.map(group => ({ group, lines: honesty.value.filter(line => line.group === group) })).filter(entry => entry.lines.length))

const monthLetters = computed(() => monthNames(formatLanguage.value, 'narrow'))
const charts = computed(() => {
  const current = context.value
  if (!current)
    return []
  const listed = current.sides.map(side => `${side.letter} (${side.name})`)
  const letters = current.sides.map(side => side.letter)
  const differences = differencePairs(current.sides.length, current.reference).map(([first, second]) => `${letters[first]} − ${letters[second]}`)
  const bars = current.sides.length === MIN_SIDES ? 'bar' as const : 'point' as const
  // a measure with no figure has no chart: a blank frame would say nothing
  return current.rollups.filter(rollup => rollup.months.some(side => side.some(value => value !== null))).map((rollup) => {
    const measure = COMPARE_MEASURES.find(entry => entry.id === rollup.measure)!
    const unit = unitOf(measure, current.units, t)
    const name = measureLabel(measure, t, 'month')
    return {
      id: measure.id,
      title: name,
      unit,
      kind: measure.chart,
      shape: measure.chart === 'bars' ? bars : 'line' as const,
      rollup,
      label: letters.length > MIN_SIDES
        ? t('compare.chart.labelMany', { measure: name, unit, stations: listed.join(', ') })
        : t('compare.chart.label', { measure: name, unit, a: listed[0]!, b: listed[1]! }),
      caption: t(letters.length > MIN_SIDES ? 'compare.table.monthsCaptionMany' : 'compare.table.monthsCaption', { measure: name, unit }),
      columns: [t('compare.table.month'), ...letters, ...differences],
      rows: monthRows(rollup, formatLanguage.value, '–', current.reference),
    }
  })
})

const viewItems = computed(() => [
  { value: 'summary' as const, label: t('compare.view.summary'), icon: 'i-ph-chart-line' },
  { value: 'table' as const, label: t('compare.view.table'), icon: 'i-ph-table' },
])
const resultId = useId()
/** On a phone the box of what is left out of GHCN is folded, so that the figures are not a screen away */
const narrow = useMediaQuery('(max-width: 639px)')

const tableCaption = computed(() => {
  const found = facts.value
  if (!found)
    return ''
  return many.value ? t('compare.table.captionMany', { stations: found.map(side => side.name).join(', ') }) : t('compare.table.caption', { a: found[0]!.name, b: found[1]!.name })
})
/** The stations the differences can be taken from, for the control that chooses it */
const referenceItems = computed(() => (facts.value ?? []).map((side, index) => ({ label: `${side.letter} ${side.name}`, value: chosen.value[index]!.slot })))
/** The slot the control shows: the reference's, or the first compared where that slot has no station */
const referenceSlot = computed({
  get: () => chosen.value[referenceIndex.value]?.slot ?? 0,
  set: (slot: number) => { reference.value = slot },
})

// ---- what a screen reader is told ---------------------------------------------------------------------------------------------

const sideLabel = (side: { letter: SideLetter, name: string }) => `${side.letter} (${side.name})`
const stateText = computed(() => {
  if (status.value === 'loading')
    return loadingLabel.value
  if (short.value) {
    const { shared, best, estimated } = short.value
    return best
      ? t(estimated ? 'compare.short.estimatedWithout' : 'compare.short.without', { min: MIN_SHARED_YEARS, shared, station: sideLabel(best), count: best.shared })
      : t(estimated ? 'compare.short.estimatedNone' : 'compare.short.none', { min: MIN_SHARED_YEARS, shared })
  }
  const current = context.value
  if (!current)
    return ''
  if (current.source === 'ghcn')
    return t('compare.ghcn.announceDone')
  const done = current.sides.length > MIN_SIDES ? 'compare.announceDoneMany' : 'compare.announceDone'
  return t(current.overlap.usable ? done : 'compare.announceNoFigures', { shared: current.overlap.shared, years: current.overlap.years })
})

const announcement = computed(() => [removed.value, stateText.value].filter(Boolean).join(' '))

// ---- the file and the link ----------------------------------------------------------------------------------------------------

/** The lines before the table of the file: what is compared and over what, what was left out and what differs, then the credit, the licence and what was done to the data */
function csvComments(): string[] {
  const current = context.value
  if (!current)
    return []
  const provider = records.value?.provider
  const licence = provider?.license
  return [
    t('compare.title'),
    ...honesty.value.map(line => line.text),
    ...(current.failed?.length ? [t('compare.ghcn.failed')] : []),
    // what is left out of GHCN, which the page says in a box of its own, goes with the file too
    ...(current.source === 'ghcn' ? [t('compare.ghcn.leftSunshine'), t('compare.ghcn.leftMean'), t('compare.ghcn.leftMonths', { needed: ghcnYearsNeeded(current.period), years: current.overlap.years }), t('compare.ghcn.leftSuspect'), t('compare.ghcn.definitions')] : []),
    creditLine(provider?.attribution),
    licence ? t('credit.licence', { name: licence.name, url: licence.url }) : '',
    processingNote(t, true),
    t(current.source === 'ghcn' ? 'compare.ghcn.creditNote' : current.sides.some(side => side.estimate) ? 'compare.estimate.creditNote' : 'compare.creditNote'),
  ]
}

function downloadCsv() {
  const current = context.value
  if (!current)
    return
  const csv = compareCsv(current, csvComments())
  if (csv)
    downloadBlob(new Blob([csv], { type: 'text/csv;charset=utf-8' }), compareFilename(current.sides, current.period, 'csv'))
}

/** What the empty result says: which side to choose, or why the chosen sides give no comparison (the list failed, a station is not in it) */
const emptyText = computed(() => {
  const named = sides.value.map(side => side.id !== null)
  if (named.filter(Boolean).length >= MIN_SIDES) {
    if (listFailed.value)
      return t(source.value === 'dwd' ? 'compare.stationsFailed' : 'compare.ghcn.stationsFailed')
    const unknown = unknownIds.value.find(id => id !== null)
    return unknown ? t(source.value === 'dwd' ? 'compare.unknownStation' : 'compare.ghcn.unknownStation', { id: unknown }) : t('compare.empty')
  }
  if (sides.value.length > MIN_SIDES)
    return t('compare.emptyMany')
  if (named[0])
    return t('compare.needSecond', { letter: 'B' })
  if (named[1])
    return t('compare.needSecond', { letter: 'A' })
  return t('compare.empty')
})
const emptyTitle = computed(() => sides.value.filter(side => side.id !== null).length >= MIN_SIDES ? t(sides.value.length > MIN_SIDES ? 'compare.sidesTitleMany' : 'compare.sidesTitle') : t('compare.emptyTitle'))
/** Two sides with one station, or with the estimate for one place: nothing to compare */
const sameIds = computed(() => {
  const ids = sides.value.map(side => side.id === ESTIMATE ? stationOf(side)?.station_id ?? null : side.id).filter(id => id !== null)
  return ids.filter((id, at) => ids.indexOf(id) !== at)
})
const sameStation = computed(() => sameIds.value.length > 0)
const sameEstimate = computed(() => sameIds.value.some(isEstimateId))
</script>

<template>
  <div class="page-body">
    <ToolExamples v-if="sides.every(side => side.id === null && !side.place)" tool="compare" />
    <ToolWorkbench>
      <template #setup>
        <UCard>
          <template #header>
            <div class="flex items-center gap-2">
              <UIcon name="i-ph-scales" class="text-primary-600 dark:text-primary-500 shrink-0" />
              <h2 class="text-lg font-bold">
                {{ t(sides.length > MIN_SIDES ? 'compare.sidesTitleMany' : 'compare.sidesTitle') }}
              </h2>
            </div>
          </template>
          <div ref="setupCard" class="space-y-4">
            <div class="flex flex-col gap-2">
              <SegmentedControl :model-value="source" :options="sourceItems" :label="t('compare.ghcn.sourceLabel')" data-testid="compare-source" @update:model-value="changeSource($event)" />
              <p v-if="source === 'ghcn'" class="text-sm text-muted">
                {{ t('compare.ghcn.sourceHint') }}
              </p>
              <p v-if="switched" class="text-sm text-toned" data-testid="compare-switched">
                {{ t('compare.ghcn.switched') }}
              </p>
            </div>
            <CompareSide
              v-for="(side, index) in sides"
              :key="side.key"
              :ref="view => keepSide(side.key, view)"
              :source="source"
              :letter="SIDE_LETTERS[index]!"
              :removable="sides.length > MIN_SIDES"
              :stations="stations"
              :loading="stationsPending"
              :failed="listFailed"
              :stand-for="stationAtPosition"
              :station="stationOf(side)"
              :place="side.place"
              :near="near[index]!"
              :note="placeNotes[index]"
              :method="side.id === ESTIMATE ? 'estimate' : 'station'"
              :estimate="estimateOf(side)"
              :years="periodLength(lastPeriod)"
              :unknown="unknownIds[index]"
              @method="(method, closest) => onMethod(index, method, closest)"
              @pick-station="onPickStation(index, $event)"
              @pick-near="onPickNear(index, $event)"
              @pick-place="onPickPlace(index, $event)"
              @remove="removeSide(index)"
            />
            <div v-if="listFailed" class="flex flex-col items-start gap-2" data-testid="compare-stations-failed">
              <p role="alert" class="text-sm text-red-600 dark:text-red-400">
                {{ t(source === 'dwd' ? 'compare.stationsFailed' : 'compare.ghcn.stationsFailed') }}
              </p>
              <UButton :label="t('common.retry')" icon="i-ph-arrow-clockwise" size="sm" color="neutral" variant="outline" @click="refreshStations()" />
            </div>
            <div class="flex flex-wrap gap-2">
              <UButton
                v-if="sides.length === MIN_SIDES"
                :label="t('compare.swap')" icon="i-ph-arrows-down-up" color="neutral" variant="outline" size="sm"
                :disabled="sides.every(side => side.id === null && !side.place)" data-testid="compare-swap" @click="swap"
              />
              <UButton v-if="sides.length < MAX_SIDES" :label="t('compare.addSide')" icon="i-ph-plus" color="neutral" variant="outline" size="sm" data-testid="compare-add" @click="addSide" />
            </div>
            <USeparator />
            <fieldset class="space-y-2">
              <legend class="text-sm font-medium">
                {{ t('compare.yearsTitle') }}
              </legend>
              <div class="grid grid-cols-2 gap-4">
                <UFormField :label="t('compare.firstYear')">
                  <UInput v-model.number.nullable="firstYear" type="number" :min="1800" :max="MAX_YEAR" class="w-full" data-testid="compare-first-year" />
                </UFormField>
                <UFormField :label="t('compare.lastYear')">
                  <UInput v-model.number.nullable="lastYear" type="number" :min="1800" :max="MAX_YEAR" class="w-full" data-testid="compare-last-year" />
                </UFormField>
              </div>
              <p v-if="!period" class="text-sm text-error" role="alert" data-testid="compare-years-invalid">
                {{ t('compare.yearsInvalid', { min: MIN_SHARED_YEARS, max: MAX_PERIOD_YEARS }) }}
              </p>
              <p v-else class="text-sm text-muted">
                {{ t('compare.yearsHint', { min: MIN_SHARED_YEARS, max: MAX_PERIOD_YEARS }) }}
              </p>
              <UButton v-if="!isStandardPeriod" :label="t('compare.reset')" icon="i-ph-arrow-counter-clockwise" size="sm" color="neutral" variant="outline" data-testid="compare-reset-years" @click="resetPeriod" />
            </fieldset>
          </div>
        </UCard>
      </template>

      <template #result>
        <p class="sr-only" role="status" aria-live="polite" data-testid="compare-status">
          {{ announcement }}
        </p>

        <div v-if="sameStation" class="rounded-xl border-2 border-dashed border-default p-8 text-center text-sm text-muted" role="status" data-testid="compare-same">
          {{ t(sameEstimate ? 'compare.estimate.same' : sides.length > MIN_SIDES ? 'compare.sameStationMany' : 'compare.sameStation') }}
        </div>

        <div v-else-if="!asked && stationsPending && sides.some(side => side.id !== null)" class="flex h-48 items-center justify-center gap-2 text-muted" role="status" data-testid="compare-stations-loading">
          <UIcon name="i-ph-circle-notch" class="animate-spin" aria-hidden="true" />
          {{ t('compare.stationsPending') }}
        </div>

        <div v-else-if="!asked" class="rounded-xl border-2 border-dashed border-default p-12 text-center text-muted" data-testid="compare-empty">
          <UIcon name="i-ph-scales" class="mx-auto mb-3 size-10" aria-hidden="true" />
          <p class="font-medium">
            {{ emptyTitle }}
          </p>
          <p class="mt-1 text-sm">
            {{ emptyText }}
          </p>
        </div>

        <UCard v-else :ui="{ body: 'space-y-4' }">
          <template #header>
            <div class="flex items-center gap-2">
              <UIcon name="i-ph-scales" class="text-primary-600 dark:text-primary-500 shrink-0" />
              <h2 :id="resultId" ref="resultHeading" tabindex="-1" class="text-lg font-bold" data-example-result>
                {{ t('compare.resultTitle') }}
              </h2>
            </div>
          </template>

          <!-- outside the chain below, so that its live region is still there to say a load was cancelled -->
          <div :class="period && isLoading ? 'flex min-h-48 items-center justify-center' : 'contents'" :data-testid="period && isLoading ? 'compare-loading' : undefined">
            <LoadingProgress :active="!!period && isLoading" :label="loadingLabel" :run="requestKey" @cancel="cancelLoad" @focus-lost="focusHeading" />
          </div>

          <div v-if="!period" class="text-sm text-muted" data-testid="compare-no-period">
            {{ t('compare.yearsInvalid', { min: MIN_SHARED_YEARS, max: MAX_PERIOD_YEARS }) }}
          </div>

          <template v-else-if="isLoading" />

          <div v-else-if="status === 'cancelled'" ref="resultStatus" class="flex flex-col items-center gap-2 py-8 text-center text-muted" data-testid="compare-cancelled">
            <span>{{ t('loadingProgress.cancelled') }}</span>
            <UButton :label="t('common.retry')" icon="i-ph-arrow-clockwise" size="sm" color="neutral" variant="outline" @click="retryCancelled" />
          </div>

          <div v-else-if="status === 'failed'" role="alert" class="flex flex-col items-center gap-2 py-8 text-center text-red-600 dark:text-red-400" data-testid="compare-failed">
            <span class="font-medium">{{ t('compare.loadFailed') }}</span>
            <span class="text-sm">{{ failure }}</span>
            <UButton :label="t('common.retry')" icon="i-ph-arrow-clockwise" size="sm" color="neutral" variant="outline" @click="load()" />
          </div>

          <template v-else-if="status === 'done'">
            <div v-if="unread.length" role="alert" class="flex flex-col items-start gap-2" data-testid="compare-partial">
              <p class="text-sm text-red-600 dark:text-red-400">
                {{ t(source === 'ghcn' ? 'compare.ghcn.notRead' : 'compare.notRead', { stations: unread.map(sideLabel).join(', ') }) }}
              </p>
              <UButton :label="t('common.retry')" icon="i-ph-arrow-clockwise" size="sm" color="neutral" variant="outline" @click="load()" />
            </div>
            <div v-if="records?.failed?.length" role="alert" class="flex flex-col items-start gap-2" data-testid="compare-failed-measures">
              <p class="text-sm text-red-600 dark:text-red-400">
                {{ t('compare.ghcn.failed') }}
              </p>
              <UButton :label="t('common.retry')" icon="i-ph-arrow-clockwise" size="sm" color="neutral" variant="outline" @click="load()" />
            </div>
            <div v-if="leftOutNow" class="flex flex-col items-start gap-2" data-testid="compare-left-out">
              <p role="alert" class="text-sm text-toned">
                {{ t('compare.estimate.leftOutRetry') }}
              </p>
              <div class="flex flex-wrap gap-2">
                <UButton :label="t('common.retry')" icon="i-ph-arrow-clockwise" size="sm" color="neutral" variant="outline" @click="load()" />
                <UButton
                  v-for="side in leftOutSides" :key="side.key" :label="leftOutSides.length > 1 ? `${side.letter}: ${t('compare.estimate.useStation')}` : t('compare.estimate.useStation')"
                  size="sm" color="neutral" variant="outline" :data-testid="`compare-left-out-closest-${side.letter.toLowerCase()}`" @click="sideViews.get(side.key)?.useClosest()"
                />
              </div>
            </div>
            <!-- a side with no series may have none because DWD did not deliver its files: that is told as the outage it is, with Retry, and not as no values -->
            <div v-if="outageNow && withoutValues.length" role="alert" class="flex flex-col items-start gap-2" data-testid="compare-outage">
              <p class="text-sm text-red-600 dark:text-red-400">
                {{ t(source === 'dwd' ? 'compare.honesty.outage' : 'compare.ghcn.outage') }}
              </p>
              <UButton :label="t('common.retry')" icon="i-ph-arrow-clockwise" size="sm" color="neutral" variant="outline" @click="load()" />
            </div>
            <template v-else>
              <p v-for="side in records?.failed?.length ? [] : withoutValues.filter(side => !side.estimate?.leftOut)" :key="side.letter" role="status" class="text-sm text-toned" :data-testid="`compare-no-values-${side.letter.toLowerCase()}`">
                {{ side.estimate ? t('compare.estimate.noValues', { letter: side.letter, place: side.estimate.place }) : t('compare.noValues', { letter: side.letter, station: side.name }) }}
              </p>
              <!-- a side with no values at all leaves no comparison to say this in -->
              <CompareShort v-if="short && !context" :shared="short.shared" :best="short.best" :estimated="short.estimated" @remove="removeForYears" />
            </template>

            <template v-if="context">
              <details v-if="source === 'ghcn'" :key="String(narrow)" :open="!narrow" class="compare-details rounded-lg bg-elevated/60 text-sm text-toned" data-testid="compare-ghcn-left-out">
                <summary class="flex min-h-11 cursor-pointer items-center gap-2 px-3 font-medium text-highlighted">
                  <UIcon name="i-ph-caret-right" class="compare-details-caret size-4 shrink-0" aria-hidden="true" />
                  {{ t('compare.ghcn.leftOutTitle') }}
                </summary>
                <div class="flex flex-col gap-1 px-3 pb-3">
                  <ul class="ms-4 list-disc">
                    <li>{{ t('compare.ghcn.leftSunshine') }}</li>
                    <li>{{ t('compare.ghcn.leftMean') }}</li>
                    <li>{{ t('compare.ghcn.leftMonths', { needed: ghcnYearsNeeded(context.period), years: context.overlap.years }) }}</li>
                    <li>{{ t('compare.ghcn.leftSuspect') }}</li>
                    <li>{{ t('compare.ghcn.definitions') }}</li>
                  </ul>
                  <NuxtLink :to="localePath('/methods#compare')" class="text-primary-700 underline hover:no-underline dark:text-primary-500">
                    {{ t('compare.method.link') }}
                  </NuxtLink>
                </div>
              </details>
              <section aria-labelledby="compare-honesty-title" class="flex flex-col gap-2" data-testid="compare-honesty">
                <h3 id="compare-honesty-title" class="sr-only">
                  {{ t('compare.honesty.title') }}
                </h3>
                <!-- two lines are what stands above the table: which stations, over how many years of which period, and how far apart in height -->
                <p class="flex flex-wrap items-center gap-x-4 gap-y-1 font-medium" data-testid="compare-brief-stations">
                  <template v-for="side in context.sides" :key="side.letter">
                    <CompareKey :side="side.letter" :name="side.name" />{{ ' ' }}
                  </template>
                </p>
                <p class="text-sm text-muted" data-testid="compare-brief">
                  {{ brief }}
                </p>
                <!-- what changes how the numbers may be read is not behind the control -->
                <ul v-if="leftLines.length" class="flex flex-col gap-1 text-sm text-toned" data-testid="compare-left">
                  <li v-for="line in leftLines" :key="line.text">
                    {{ line.text }}
                  </li>
                </ul>
                <CompareShort v-if="short" :shared="short.shared" :best="short.best" :estimated="short.estimated" @remove="removeForYears" />
                <div v-if="outageNow">
                  <UButton :label="t('common.retry')" icon="i-ph-arrow-clockwise" size="sm" color="neutral" variant="outline" data-testid="compare-outage-retry" @click="load()" />
                </div>
                <!-- a native disclosure: the keys, the state and the name are the browser's, and its text is in the page the server sends -->
                <details class="compare-details rounded-lg border border-default" data-testid="compare-details">
                  <summary class="flex min-h-11 cursor-pointer items-center gap-2 px-3 text-sm font-medium" data-testid="compare-details-summary">
                    <UIcon name="i-ph-caret-right" class="compare-details-caret size-4 shrink-0" aria-hidden="true" />
                    {{ t('compare.details') }}
                  </summary>
                  <div class="border-t border-default px-3 pb-3">
                    <div v-for="entry in detailsByGroup" :key="entry.group" class="mt-3">
                      <h4 class="text-sm font-medium text-highlighted">
                        {{ t(`compare.honesty.${entry.group}`) }}
                      </h4>
                      <ul class="mt-1 flex flex-col gap-1 text-sm text-muted">
                        <li v-for="line in entry.lines" :key="line.text">
                          {{ line.text }}
                        </li>
                      </ul>
                    </div>
                    <p class="mt-3 text-sm">
                      <NuxtLink :to="localePath('/methods#compare')" class="text-primary-700 underline hover:no-underline dark:text-primary-500" data-testid="compare-method-link">
                        {{ t('compare.method.link') }}
                      </NuxtLink>
                    </p>
                  </div>
                </details>
              </section>

              <div class="flex flex-wrap items-center justify-between gap-3">
                <SegmentedControl v-model="view" :options="viewItems" :label="t('compare.viewLabel')" :controls="`${resultId}-view`" data-testid="compare-view" />
              </div>

              <div :id="`${resultId}-view`" class="space-y-6">
                <UFormField :label="t('compare.reference')" data-testid="compare-reference">
                  <USelect v-model="referenceSlot" :items="referenceItems" class="w-full sm:w-80" />
                </UFormField>

                <div v-if="!many" class="relative overflow-x-auto" role="region" tabindex="0" :aria-label="tableCaption">
                  <table class="w-full text-sm" data-testid="compare-table">
                    <caption class="sr-only">
                      {{ tableCaption }}
                    </caption>
                    <thead>
                      <tr class="border-b border-default text-left">
                        <th scope="col" class="py-2 pe-2 font-semibold">
                          {{ t('compare.table.measure') }}
                        </th>
                        <th v-for="(side, index) in context.sides" :key="side.letter" scope="col" class="px-1.5 py-2 text-right align-bottom font-semibold">
                          <CompareKey :side="side.letter" :name="side.name" class="flex-col items-end gap-0.5 text-xs [&>span:last-child]:text-right" />
                          <span v-if="index === context.reference" class="block text-xs font-normal text-muted">{{ t('compare.referenceTag') }}</span>
                        </th>
                        <th scope="col" class="ps-2 py-2 text-right font-semibold">
                          {{ context.sides[1 - context.reference]!.letter }} − {{ context.sides[context.reference]!.letter }}
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr v-for="row in rows" :key="row.measure" class="border-b border-default align-top" :data-testid="`compare-row-${row.measure}`">
                        <th scope="row" class="py-2 pe-2 text-left font-normal [hyphens:auto] [overflow-wrap:anywhere]">
                          <span class="block font-medium">{{ row.label }}</span>
                          <span v-if="row.values || source === 'dwd'" class="block text-xs text-muted">{{ row.unit }}</span>
                          <span v-if="row.note && (row.values || source === 'dwd')" class="mt-0.5 block text-xs text-toned" :data-testid="`compare-note-${row.measure}`">{{ row.note }}</span>
                        </th>
                        <template v-if="row.values">
                          <td v-for="(side, at) in context.sides" :key="side.letter" class="px-2 py-2 text-right tabular-nums" :data-testid="`compare-cell-${side.letter.toLowerCase()}`">
                            <span v-if="row.noEstimate?.[at]" class="text-xs text-toned">{{ t('compare.estimate.cell') }}</span>
                            <template v-else>
                              {{ row.values[at] }}
                            </template>
                          </td>
                          <td class="ps-2 py-2 text-right tabular-nums font-medium" data-testid="compare-cell-difference">
                            <template v-if="row.differences[0]">
                              <span aria-hidden="true">{{ row.differences[0].text }}<template v-if="row.differenceUnit !== row.unit">{{ '\u00A0' }}{{ row.differenceUnit }}</template></span>
                              <span class="sr-only">{{ row.differences[0].speech }}</span>
                            </template>
                            <template v-else>
                              <span aria-hidden="true" class="font-normal text-muted">–</span><span class="sr-only">{{ t('compare.row.noFigure') }}</span>
                            </template>
                          </td>
                        </template>
                        <td v-else-if="source === 'ghcn'" colspan="3" class="ps-2 py-2 text-right text-xs text-toned" :data-testid="`compare-note-${row.measure}`">
                          {{ row.note }}
                        </td>
                        <template v-else>
                          <td v-for="cell in 3" :key="cell" class="px-2 py-2 text-right text-muted" data-testid="compare-cell-none">
                            <span v-if="row.noEstimate?.[cell - 1]" class="text-xs text-toned">{{ t('compare.estimate.cell') }}</span>
                            <template v-else>
                              <span aria-hidden="true">–</span><span class="sr-only">{{ t('compare.row.noFigure') }}</span>
                            </template>
                          </td>
                        </template>
                      </tr>
                    </tbody>
                  </table>
                </div>

                <CompareTableMany v-else :short-gaps="source === 'ghcn'" :caption="tableCaption" :sides="context.sides" :reference="context.reference" :rows="rows" />

                <CompareYears v-if="source === 'ghcn'" :key="context.sides.map(side => side.id).join()" :sides="context.sides" :rollups="context.rollups.filter(rollup => !context!.failed?.includes(rollup.measure))" />

                <p v-if="!charts.length && !short" class="text-sm text-muted" data-testid="compare-no-charts">
                  {{ t('compare.chart.none') }}
                </p>
                <template v-else-if="view === 'summary' && charts.length">
                  <div class="grid gap-6 sm:grid-cols-2" data-testid="compare-charts">
                    <section v-for="chart in charts" :key="chart.id" :aria-labelledby="`${resultId}-${chart.id}`" :data-testid="`compare-chart-${chart.id}`">
                      <h3 :id="`${resultId}-${chart.id}`" class="text-sm font-medium">
                        {{ chart.title }} <span class="text-muted">({{ chart.unit }})</span>
                      </h3>
                      <!-- the legend is in each chart's heading row, so it is in sight with any of them, on a phone where the charts stand one below the other too -->
                      <p class="mt-1 mb-1 flex flex-wrap gap-x-4 gap-y-1 text-xs" data-testid="compare-chart-legend">
                        <template v-for="(side, index) in context.sides" :key="side.letter">
                          <CompareKey :side="side.letter" :shape="chart.shape" :hatched="index === 1" :name="side.name" />{{ ' ' }}
                        </template>
                      </p>
                      <CompareMonthChart :label="chart.label" :kind="chart.kind" :letters="context.sides.map(side => side.letter)" :series="chart.rollup.months" :months="monthLetters" :unit="chart.unit" />
                      <ChartTable :caption="chart.caption" :columns="chart.columns" :rows="chart.rows" />
                    </section>
                  </div>
                </template>
                <template v-else-if="charts.length">
                  <section v-for="chart in charts" :key="chart.id" :data-testid="`compare-months-${chart.id}`">
                    <h3 class="text-sm font-medium">
                      {{ chart.title }} <span class="text-muted">({{ chart.unit }})</span>
                    </h3>
                    <ValuesTable :caption="chart.caption" :columns="chart.columns" :rows="chart.rows" />
                  </section>
                </template>
              </div>

              <ProviderCredit :terms="records?.provider" derived class="mt-2" data-testid="compare-credit" />
              <p class="text-xs text-muted">
                {{ t(source === 'ghcn' ? 'compare.ghcn.creditNote' : context.sides.some(side => side.estimate) ? 'compare.estimate.creditNote' : 'compare.creditNote') }}
              </p>

              <div class="flex flex-wrap gap-2">
                <UButton :label="t('compare.download')" icon="i-ph-download-simple" color="primary" variant="outline" data-testid="compare-download" @click="downloadCsv" />
              </div>
            </template>
          </template>
        </UCard>
      </template>
    </ToolWorkbench>
  </div>
</template>

<style scoped>
.compare-details > summary {
  list-style: none;
}
.compare-details > summary::-webkit-details-marker {
  display: none;
}
.compare-details[open] .compare-details-caret {
  transform: rotate(90deg);
}
@media (prefers-reduced-motion: no-preference) {
  .compare-details-caret {
    transition: transform 0.15s;
  }
}
</style>
