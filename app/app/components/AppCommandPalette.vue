<script setup lang="ts">
import type { Station, StationIdsResponse, StationIdsStation } from '#shared/types/api'
import type { PlaceMatch } from '#shared/utils/places'
import type { Place } from '~/composables/usePlace'
import type { PaletteGroup, PaletteItem } from '~/utils/palette'
import type { SavedPlace } from '~/utils/saved-places'
import type { Hit } from '~/utils/search-index'
import type { Tile } from '~/utils/sections'
import type { TypedStationId } from '~/utils/station-hits'
import type { SearchNetwork, StationMatch, StationSearchAnswer } from '~/utils/station-search'
import { DateTime } from 'luxon'
import { isPlaceQuery } from '#shared/utils/places'
import { PLACE_NETWORK, placeOf } from '~/composables/usePlace'
import { readChoices } from '~/utils/ask/chip'
import { coordinatesText, hemispheresOf, mapAtPoint, parseCoordinates } from '~/utils/coordinates'
import { rankOfDocs } from '~/utils/docs-search'
import { countsByGroup, filterGroups, GROUP_LIMITS, itemOfHit, keepOrder, limitCounted, limitItems, orderGroups, RANK, rankOfHits, rankOfPlace, rankOfPlaces, rankOfScore, scoreOf, scoreOfSaved, STATION_FLOOR } from '~/utils/palette'
import { defaultFirst, draftOfTown, originOf, samePlace, savedPlaceLine } from '~/utils/saved-places'
import { matchesQuery, wordCount } from '~/utils/search-index'
import { EXTERNAL, HOME, LEGAL, MAP_TOOL, PLACES, PROJECT, REFERENCE, TOOLS } from '~/utils/sections'
import { itemOfIdRow, itemOfStation, moreStationsLink, parseStationId, savedPlaceLink, sortedIdRows, STATION_NETWORKS } from '~/utils/station-hits'

// The command palette of the search (GH-3518), inside the dialog of AppSearch.vue. One field that goes to every page
// (each with the line that says what it is for), to a provider's page, to the forecast of a station found by its
// name or to the map opened on it (GH-3650), and that changes the theme or the language.
//
// The WAI-ARIA combobox pattern with a listbox popup: the field is the combobox and keeps the focus; the arrow keys
// move the active option (`aria-activedescendant`), Enter takes it, and a click takes the one under the pointer. The
// dialog around it holds the focus, closes on Escape and gives the focus back to what opened it. How many results
// there are is said in a polite live region. The list is the one scrolling box, and takes the focus by Tab too, so a
// keyboard can scroll it (WCAG 2.1.1); there its keys are the field's.
//
// The stations (GH-3790) are looked for by name in the lists the reader chose in the settings ("Stations in the search"), from three letters
// on and a moment after the last key, and the browser never downloads a list for it. The forecast's points (DWD MOSMIX) are asked of the
// backend by name (`GET /api/stations?name=`, its best five), as they always were. NOAA GHCN daily (133k stations) and, where the reader
// turned them on, DWD's measuring stations are matched by the app's own server (`GET /_search/stations?q=&lists=`, `server/utils/stationSearch.ts`),
// which keeps them in memory (the GHCN one is the list of the map's own route) and answers the best few of each with how many there are. Each
// list is a group, each result names the provider and the network and leads to the map with the station picked, and a last option leads to
// the map's own search. A WMO number (five digits), a WIGOS identifier or an ICAO code typed in is also offered, never run on its own, to
// every network at once whatever the settings say (`GET /api/station-ids`, which reads about 30 MB of station lists, 9 s cold): Enter on
// "Search all networks for ..." runs it and the stations it finds are listed as a group, each leading to the map where it shows the
// network and else to the Explorer. The rest is matched here (utils/palette.ts).
//
// The places (GH-3790, GH-3791) are looked for by name from three letters on, 400 ms after the last key, by the app's own server, which asks Photon
// (photon.komoot.io, OpenStreetMap's data) for them (`GET /_search/places?q=&lang=`, `server/utils/placesSearch.ts`): the reader's browser
// never reaches komoot, so its address does not. They are a group of their own, after a point that is typed in, each leading to the map at that
// point, which picks the station nearest to it; the group is shown with the credit that OpenStreetMap's licence asks for, and with "via Photon".
// A position or a text with no letter is no name and is not sent. Where the operator has switched the search of places off, the server says so
// and the palette asks no more and shows no group.
//
// The words of the app (GH-3790) are matched here too, in the browser: a full-text index of the pages built with the app
// (`modules/search-index`), the glossary the backend gives, the questions of "Ask the weather" and a position typed in
// (`utils/coordinates.ts`) and the documentation's pages and sections (an index the docs build writes, GH-3419). All of it is loaded when the search is opened, not before (`useSiteSearch`). Each kind is a
// group that shows a few results and, where its page has more, a last option that opens the page. The order of the groups
// is `GROUP_ORDER` of utils/palette.ts: a point, the stations, the rest.
//
// The reader's saved places (GH-5325) are a group of their own, marked with a star. In the place mode they are listed as the dialog opens, the default
// one first, and the link to "My places" is below the list; in either mode those that match the text come before the towns and stations, which do not list them again.
// Five are shown and the rest open in place.
//
// In its place mode (`mode="place"`, the home page's "Ask the weather") it is the same field and list for one thing
// only: the place the questions are about. It lists the towns OpenStreetMap has for the text (the places above, from three letters on,
// with the same credit), then DWD's measuring stations by name (from two letters on), a station that has stopped reporting long ago left
// out. A station chosen is the reader's place (composables/usePlace.ts); a town is handed to the page (`town`), which finds the station
// nearest to it, and the answers say which that is and how far.
const props = withDefaults(defineProps<{
  mode?: 'search' | 'place'
}>(), { mode: 'search' })
const emit = defineEmits<{ done: [], place: [place: Place], town: [town: PlaceMatch], saved: [entry: SavedPlace] }>()

const { t, locale } = useI18n()
const { pick: pickLanguage } = useLanguage()
const navTarget = useNavTarget()
const colorMode = useColorMode()
const { data: providerList } = useProviders()
const { questionText } = useQuestions()
// the words of the app are for the search; the place of the questions asks for stations only
const site = props.mode === 'place' ? null : useSiteSearch()

const query = ref('')
/** What is typed, as it is searched and matched: a space at its end asks nothing new, and takes no row from the reader (GH-5306) */
const text = computed(() => query.value.trim())
const activeIndex = ref(0)
const listId = useId()

const placeMode = computed(() => props.mode === 'place')
const MIN_STATION_QUERY = computed(() => placeMode.value ? 2 : 3)
const { setPlace } = usePlace()
/** The places of the questions (the place mode): the backend's matches of DWD's measuring stations */
const stations = ref<Station[]>([])
/** The text `stations` are the answer for (trimmed) */
const stationsFor = ref('')
/** The stations of the lists the reader chose that the search finds by name (the search mode): the forecast's points of the backend, the others as the app's server matched them (GH-3790) */
const stationAnswer = shallowRef<StationSearchAnswer | null>(null)
const stationsPending = ref(false)
/** The text the search of the stations has been made for (trimmed): until then what is shown of them is that of the text before, or nothing */
const stationsSearchedFor = ref('')
const stationsFailed = ref(false)
let stationTicket = 0
// a search typed just before the dialog closed asks for nothing once it is gone
let closed = false
/** The request for the stations in flight, and the timer that asks again for a list that is still being read */
let nameSearch: AbortController | null = null
/** The request for the stations of the place mode in flight: given up for the next text, and at its deadline */
let placeSearch: AbortController | null = null
let nameRetry: ReturnType<typeof setTimeout> | undefined
/** How long the search waits before it asks the server again for a network whose list is still being read (GHCN daily's is 3 s when the backend is warm, a minute when it is not), and how often */
const RETRY_AFTER_MS = 3000
const MAX_RETRIES = 25
/** How long the search of the places of "Ask the weather" waits for the backend's answer */
const PLACE_SEARCH_TIMEOUT_MS = 15_000
/** The search of every network for an id in flight */
let idSearchRequest: AbortController | null = null
/**
 * The places of the text, as the app's server found them (`GET /_search/places`): the same search as every field that finds places (`usePlacesSearch`).
 * In the place mode too, where a place found is the town the questions are about.
 */
const { places, current: placesCurrent, failed: placesFailed, off: placesOff, pending: placesPending, retry: retryPlaces } = usePlacesSearch(query, { skip: text => !!parseCoordinates(text, hemispheresOf(locale.value)) })
onBeforeUnmount(() => {
  closed = true
  nameSearch?.abort()
  placeSearch?.abort()
  idSearchRequest?.abort()
  clearTimeout(nameRetry)
})

/** The lists of stations the reader chose in the settings ("Stations in the search", GH-3790), which are the ones asked for */
const { settings } = useSettings()
/** The forecast's points are asked of the backend by name, as they always were; the lists of the other two are the app server's, which is told which */
const SERVED = ['measured', 'ghcn'] as const

/** The best few stations of the forecast's points for a text, from the backend's own search by name (its best five): null where it could not be asked */
async function forecastStations(text: string, signal: AbortSignal): Promise<StationMatch[] | null> {
  try {
    const answer = await $fetch<{ stations: Station[] }>('/api/stations', {
      query: { provider: 'dwd', network: 'mosmix', parameters: 'hourly/large', name: text },
      signal,
      retry: 0,
      ...API_ANSWER,
    })
    return (answer.stations ?? []).slice(0, 5).map(station => ({
      station_id: station.station_id,
      name: station.name ?? null,
      latitude: station.latitude ?? 0,
      longitude: station.longitude ?? 0,
      wmo_id: station.wmo_id ?? null,
      first_year: null,
      last_year: null,
      reporting: true,
    }))
  }
  catch {
    return null
  }
}

/** The best few stations of the lists of the app's server that were chosen for a text, or null where it could not be asked */
async function servedStations(text: string, lists: string[], signal: AbortSignal): Promise<StationSearchAnswer | null> {
  try {
    return await $fetch<StationSearchAnswer>('/_search/stations', { query: { q: text, limit: GROUP_LIMITS.stations! + 1, lists: lists.join(',') }, signal, retry: 0, ...API_ANSWER })
  }
  catch {
    return null
  }
}

/**
 * Asks for the best stations of the lists the reader chose (the search mode): the forecast's points of the backend, the others of the
 * app's server, each at once; a list of the server that is still being read is asked for again after a pause, and after the last attempt
 * it is one that could not be read. A list that is not chosen is not asked for.
 */
async function searchNames(text: string, ticket: number, attempt = 0, forecast?: StationMatch[] | null) {
  nameSearch?.abort()
  const controller = nameSearch = new AbortController()
  const chosen = settings.value.searchStations
  const served = SERVED.filter(list => chosen[list])
  const wantsForecast = chosen.forecast
  // the forecast's answer of the first attempt is kept for the ones that follow: only the lists of the server are asked for again
  const forecastAsked = wantsForecast ? (attempt === 0 ? forecastStations(text, controller.signal) : Promise.resolve(forecast ?? null)) : Promise.resolve(undefined)
  const servedAsked = served.length ? servedStations(text, served, controller.signal) : Promise.resolve(undefined)
  /** Whether the answer is still wanted: not given up for a newer text, nor the dialog gone */
  const wanted = () => ticket === stationTicket && !controller.signal.aborted

  /** Makes what is known of the answer the one that is shown: `own` is undefined where the server's lists are not asked for or are still being read (`waiting`) */
  function publish(mosmix: StationMatch[] | null | undefined, own: StationSearchAnswer | null | undefined, waiting: boolean) {
    const failed: SearchNetwork[] = [...(own === null ? served : own?.failed ?? []), ...(mosmix === null ? ['forecast' as const] : [])]
    // the lists of the server that have not answered yet are still being read
    const pending: SearchNetwork[] = waiting ? [...served] : own?.pending ?? []
    // everything that was asked for could not be: no answer, which is said
    if ((!wantsForecast || mosmix === null) && (!served.length || own === null)) {
      stationAnswer.value = null
      stationsFailed.value = true
      return pending
    }
    stationsFailed.value = false
    const networks: StationSearchAnswer['networks'] = []
    if (mosmix && mosmix.length)
      networks.push({ network: 'forecast', total: mosmix.length, stations: mosmix })
    networks.push(...(own?.networks ?? []))
    const retrying = waiting || (pending.length > 0 && attempt < MAX_RETRIES)
    stationAnswer.value = {
      query: text,
      networks,
      pending: retrying ? pending : [],
      // a list that is still not there after the last attempt is one that could not be read, which is said, and which a new text asks for again
      failed: retrying ? failed : [...failed, ...pending],
    }
    return pending
  }

  if (!wantsForecast && !served.length) {
    stationAnswer.value = null
    stationsFailed.value = false
    stationsPending.value = false
    return
  }
  // the forecast's points are the backend's and answer at once: they are shown as soon as they are there, and not held behind the server's
  // wait for a list that is being read (5 s for GHCN daily on a cold start)
  let mosmix: StationMatch[] | null | undefined
  if (served.length && wantsForecast && attempt === 0) {
    mosmix = await forecastAsked
    if (ticket !== stationTicket)
      return
    stationsPending.value = false
    if (controller.signal.aborted)
      return
    publish(mosmix, undefined, true)
  }
  const [forecastDone, own] = await Promise.all([forecastAsked, servedAsked])
  mosmix = forecastDone
  if (ticket !== stationTicket)
    return
  stationsPending.value = false
  if (!wanted())
    return
  const pending = publish(mosmix, own, false)
  if (pending.length > 0 && attempt < MAX_RETRIES)
    nameRetry = setTimeout(() => void (!closed && ticket === stationTicket && searchNames(text, ticket, attempt + 1, mosmix)), RETRY_AFTER_MS)
}

// a key that changes what is asked gives up what is in flight for the text before it: the answer is no longer wanted
watch(text, () => {
  nameSearch?.abort()
  clearTimeout(nameRetry)
})

watchDebounced(text, async (typed) => {
  if (closed)
    return
  const ticket = ++stationTicket
  if (typed.length < MIN_STATION_QUERY.value) {
    stations.value = []
    stationsFor.value = typed
    stationsSearchedFor.value = typed
    stationAnswer.value = null
    stationsPending.value = false
    // a failure was of the text before: the text now is a hint, announced as one
    stationsFailed.value = false
    return
  }
  stationsPending.value = true
  stationsFailed.value = false
  if (!placeMode.value) {
    await searchNames(typed, ticket)
    // not where a key gave the request up: that text was not answered (the next asks again)
    if (ticket === stationTicket && !nameSearch?.signal.aborted)
      stationsSearchedFor.value = typed
    return
  }
  // the search of the places has its own deadline, as that of the picker's stations has, but a longer one: the backend's first answer after a start, or after
  // its list has expired, reads the whole station list and has taken 5 s (GH-4909). A backend that hangs is a failure that is said, and not rows of the
  // text before that stay greyed for ever (GH-4822). `$fetch` ignores its `timeout` where a `signal` is given, so the deadline is ours
  placeSearch?.abort()
  const controller = placeSearch = new AbortController()
  let timedOut = false
  const deadline = setTimeout(() => {
    timedOut = true
    controller.abort()
  }, PLACE_SEARCH_TIMEOUT_MS)
  try {
    const answer = await $fetch<{ stations: Station[] }>('/api/stations', { query: { ...PLACE_NETWORK, name: typed }, signal: controller.signal, retry: 0, ...API_ANSWER })
    // an answer that comes after the deadline is none: the failure has been decided (and a fetch that does not honour its signal returns it)
    if (timedOut)
      throw new Error('timeout')
    if (ticket === stationTicket) {
      // a station that stopped reporting years ago has no recent weather to ask about
      const recent = Date.now() - 2 * 365 * 86_400_000
      stations.value = (answer.stations ?? []).filter(station => !station.end_timestamp || Date.parse(station.end_timestamp) > recent).slice(0, 8)
      stationsFor.value = typed
    }
  }
  catch {
    // a station search that fails leaves the pages and actions to choose from
    if (ticket === stationTicket) {
      stations.value = []
      stationsFor.value = typed
      stationsFailed.value = true
    }
  }
  finally {
    clearTimeout(deadline)
    if (ticket === stationTicket)
      stationsPending.value = false
  }
}, { debounce: 300 })

const localePath = useAppLocalePath()

function page(section: { key: string, to: string, label: string, icon: string, description?: string, tile?: string }, external = false): PaletteItem {
  return {
    id: section.key,
    label: t(section.label),
    description: section.description ? t(section.description) : undefined,
    icon: section.icon,
    tile: section.tile,
    to: section.to,
    external,
  }
}

const THEMES = [
  { value: 'system', label: 'settings.themeSystem', icon: 'i-ph-monitor' },
  { value: 'light', label: 'settings.themeLight', icon: 'i-ph-sun' },
  { value: 'dark', label: 'settings.themeDark', icon: 'i-ph-moon' },
] as const

function choosePlace(place: Place) {
  setPlace(place)
  emit('place', place)
}

// ---- the saved places (GH-5325) ------------------------------------------------------------------------------------

const { places: savedPlaces, defaultId } = useSavedPlaces()
/** Whether the reader has asked for all of the saved places of this text */
const allSaved = ref(false)
watch(text, () => {
  allSaved.value = false
})

/**
 * The entries that answer the text: all of them, the default one first, where nothing is typed in the place mode (none in the search), else the ones
 * that match it, the best first and those that match alike the default one first
 */
const savedMatches = computed<SavedPlace[]>(() => {
  const typed = query.value.trim()
  const ordered = defaultFirst(savedPlaces.value, defaultId.value)
  if (!typed)
    return placeMode.value ? ordered : []
  // by the reader's name and the place's own, not by the region or the words of the line under it
  return ordered
    .map(entry => ({ entry, score: scoreOfSaved([entry.name, originOf(entry)], typed) }))
    .filter((match): match is { entry: SavedPlace, score: number } => match.score !== null)
    .sort((a, b) => b.score - a.score)
    .map(match => match.entry)
})
/** The ones that are listed, which are the ones a town or a station is left out for: one over the limit is listed too, as `limitItems` has it */
const savedShown = computed(() => allSaved.value || savedMatches.value.length <= GROUP_LIMITS.saved! + 1 ? savedMatches.value : savedMatches.value.slice(0, GROUP_LIMITS.saved!))

const savedGroup = computed<PaletteGroup[]>(() => {
  const total = savedMatches.value.length
  if (!total)
    return []
  const items: PaletteItem[] = savedShown.value.map(entry => ({
    id: `saved-${entry.id}`,
    label: entry.name,
    mark: t('savedPlaces.starred'),
    // a renamed entry says what it is: its own name leads the line, as the town or station of that name is not listed beside it
    description: [originOf(entry) !== entry.name ? originOf(entry) : null, savedPlaceLine(entry, entry.id === defaultId.value, t)].filter(Boolean).join(' · '),
    icon: 'i-ph-star-fill',
    ...(placeMode.value ? { run: () => emit('saved', entry) } : { to: savedPlaceLink(entry) }),
  }))
  if (items.length < total) {
    items.push({
      id: 'more-saved',
      label: t('savedPlaces.showAll', { total }),
      icon: 'i-ph-arrow-down',
      more: true,
      keepOpen: true,
      run: () => {
        allSaved.value = true
      },
    })
  }
  return [{ id: 'saved', label: t('savedPlaces.listLabel'), rank: RANK.saved, total, items }]
})

/** Whether a town OpenStreetMap has is one of the saved places that are listed, which is not listed a second time */
function isSavedTown(town: PlaceMatch): boolean {
  const draft = draftOfTown(town)
  return !!draft && savedShown.value.some(entry => samePlace(entry, draft))
}
/** The ids of DWD's measuring stations among the saved places that are listed */
const savedStationIds = computed(() => new Set(savedShown.value.flatMap(entry => entry.kind === 'station' && entry.station?.provider === PLACE_NETWORK.provider && entry.station.network === PLACE_NETWORK.network ? [entry.station.id] : [])))

// ---- the groups ----------------------------------------------------------------------------------------------------

/** How many words the text has, which the rank of an index's hit is measured by */
const textWords = computed(() => wordCount(text.value))
/** A position typed in, with the letters this language writes the hemispheres with */
const point = computed(() => text.value ? parseCoordinates(text.value, hemispheresOf(locale.value)) : null)

const placeGroup = computed<PaletteGroup[]>(() => point.value
  ? [{
      id: 'place',
      rank: RANK.point,
      label: t('shell.placeGroup'),
      items: [{
        id: 'place-point',
        label: coordinatesText(point.value),
        description: t('shell.placeOnMap'),
        icon: MAP_TOOL.icon,
        tile: MAP_TOOL.tile,
        to: mapAtPoint(point.value),
      }],
    }]
  : [])

/**
 * The places OpenStreetMap has for the text (GH-3791), each leading to the map at its point, which picks the nearest station there; in the place mode
 * (the questions of "Ask the weather") each is the town the questions are about, which the page makes the place of them
 */
const osmPlacesGroup = computed<PaletteGroup[]>(() => {
  if (placesOff.value || !places.value.length || !isPlaceQuery(text.value))
    return []
  // the search lists them by how well they answer, so that the place that earned the group its rank is the first, which Enter takes (a stable sort: the server's order is the
  // tie's). The large places the server moved to the front (`lead`) stay there (GH-4867): `Köln` is not below a village called `Cologne`.
  // The place mode of the questions keeps the server's order.
  const listed = placeMode.value ? places.value : places.value.map((place, index) => ({ place, index, rank: place.lead ? 1 : rankOfPlace(place, text.value) })).sort((a, b) => b.rank - a.rank || a.index - b.index).map(entry => entry.place)
  const others = listed.filter(place => !isSavedTown(place))
  return [{
    id: 'places-osm',
    rank: rankOfPlaces(places.value, text.value),
    label: t('shell.placesGroup'),
    items: others.map(place => ({
      id: `place-osm-${place.id}`,
      label: place.name,
      description: [t(`shell.placeKinds.${place.kind}`), place.region].filter(Boolean).join(' · '),
      icon: 'i-ph-map-pin',
      stale: !placesCurrent.value,
      ...(placeMode.value ? { run: () => emit('town', place) } : { to: mapAtPoint({ latitude: place.latitude, longitude: place.longitude }) }),
    })),
  }]
})

/** The icon of each kind of result of the app's own words: the page's, as the reference and the project show it */
const HIT_ICONS: Record<string, string> = {
  measurement: 'i-ph-ruler',
  method: 'i-ph-seal-check',
  glossary: 'i-ph-book-open-text',
  docs: 'i-ph-book-open',
  settings: 'i-ph-gear-six',
  about: 'i-ph-info',
  support: 'i-ph-heart',
}

/** The last item of a group that shows a few of more: it opens the page that has them all */
function moreItem(id: string, page: string, to: string) {
  return (hidden: number): PaletteItem => ({ id: `more-${id}`, label: t('shell.moreIn', { count: hidden, page }), icon: 'i-ph-arrow-right', to, more: true })
}

/** The few results of a kind, from the entries of the pages (`useSiteSearch`) */
function wordGroup(id: string, label: string, hits: Hit[], more: (hidden: number) => PaletteItem): PaletteGroup {
  return { id, label, rank: rankOfHits(hits, textWords.value), items: limitItems(hits.map(hit => itemOfHit(hit, HIT_ICONS[hit.kind] ?? 'i-ph-arrow-right')), GROUP_LIMITS[id] ?? 3, more) }
}

/** Whether a hit of the documentation has the text in its title, its headings or its page's address, which the index counts as a title (`/docs` is found by `docs`) */
function namesText(hit: Hit): boolean {
  return matchesQuery(text.value, [hit.title, hit.context, hit.to.split('#')[0]!.split('/').pop()])
}

/** The words of the app that answer what is typed: the entries and methods, the glossary, the settings; none before a word is typed */
const wordGroups = computed<PaletteGroup[]>(() => {
  if (!site || !text.value)
    return []
  const pages = site.findPages(text.value)
  const of = (...kinds: string[]) => pages.filter(hit => kinds.includes(hit.kind))
  const docHits = site.findDocs(text.value)
  return [
    wordGroup('measurement', t('measurement.title'), of('measurement'), moreItem('measurement', t('measurement.title'), '/measurement')),
    wordGroup('method', t('methods.title'), of('method'), moreItem('method', t('methods.title'), '/methods')),
    wordGroup('glossary', t('glossary.title'), site.findGlossary(text.value), moreItem('glossary', t('glossary.title'), `/glossary?q=${encodeURIComponent(text.value)}`)),
    // the documentation's pages and sections (GH-3419): English whatever the language of the interface, so its words are marked as that language; no "more" option, the
    // documentation has no page that lists a search's results
    { id: 'docs', label: t('common.documentation'), rank: rankOfDocs(docHits, textWords.value), mentionsOnly: !!docHits[0] && !namesText(docHits[0]), items: limitItems(docHits.map(hit => itemOfHit(hit, HIT_ICONS.docs!, 'en')), GROUP_LIMITS.docs!) },
    wordGroup('settings', t('common.settings'), of('settings'), moreItem('settings', t('common.settings'), '/settings')),
  ]
})

/** The questions of "Ask the weather", worded for the place the reader has chosen; each opens its question on the home page */
const questionItems = computed<PaletteItem[]>(() => {
  if (!site || !text.value)
    return []
  const now = DateTime.now()
  return site.chips.value.map(chip => ({
    id: `question-${chip.id}`,
    label: questionText(chip, readChoices(chip, {}, now)),
    description: t(chip.from),
    keywords: chip.id,
    icon: chip.icon,
    to: `/?ask=${chip.id}`,
  }))
})

/** What of the pages the search lists in a group of its own, matched here by `scoreOf` */
const pageGroups = computed<PaletteGroup[]>(() => {
  const searching = query.value.trim().length > 0
  return [
    { id: 'tools', label: t('shell.tools'), items: [...TOOLS, PLACES].map(section => page(section)) },
    { id: 'questions', label: t('ask.title'), items: questionItems.value },
    { id: 'reference', label: t('shell.reference'), items: REFERENCE.map(section => page(section)) },
    {
      id: 'providers',
      label: t('nav.providers'),
      // by name, once something is typed: the 23 of them are a page of their own
      items: searching
        ? (providerList.value?.providers ?? []).map(provider => ({
            id: `provider-${provider.provider}`,
            label: provider.name_short,
            description: provider.name_english,
            keywords: `${provider.provider} ${provider.country ?? ''} ${provider.name_local ?? ''}`,
            icon: 'i-ph-buildings',
            to: `/providers/${provider.provider}`,
          }))
        : [],
    },
    {
      id: 'project',
      label: t('shell.project'),
      items: [HOME, ...PROJECT, ...LEGAL].map(section => page(section)).concat(EXTERNAL.map(link => page(link, true))),
    },
    {
      id: 'theme',
      label: t('settings.theme'),
      // `theme` names the group in every language, as the word of the interface's own does
      names: [t('settings.theme'), 'theme'],
      items: THEMES.map(theme => ({
        id: `theme-${theme.value}`,
        label: t(theme.label),
        keywords: `${t('settings.theme')} theme`,
        icon: theme.icon,
        current: colorMode.preference === theme.value,
        run: () => {
          colorMode.preference = theme.value
        },
      })),
    },
    {
      id: 'language',
      label: t('settings.language'),
      names: [t('settings.language'), 'language'],
      items: LANGUAGES.map(language => ({
        id: `language-${language.value}`,
        label: language.name,
        keywords: `${language.value} ${t('settings.language')} language`,
        icon: 'i-ph-translate',
        current: locale.value === language.value,
        run: () => {
          void pickLanguage(language.value)
        },
      })),
    },
  ]
})

// ---- the stations (GH-3790) ----------------------------------------------------------------------------------------

/** What the lines of a station say, in the reader's language */
const stationWords = computed(() => ({
  network: (network: SearchNetwork) => t(`shell.stationNetworks.${network}`),
  ended: (year: number) => t('shell.stationEnded', { year }),
}))
const STATION_HEADINGS = { forecast: 'shell.stationsForecast', measured: 'shell.stationsMeasured', ghcn: 'shell.stationsGhcn' } as const
/** The icons the map's layers have in its panel */
const STATION_ICONS = { forecast: 'i-ph-sun', measured: 'i-ph-thermometer-simple', ghcn: 'i-ph-globe-hemisphere-west' } as const
const LAYER_LABELS = { forecast: 'mapTool.layerForecast', measured: 'mapTool.layerMeasured', ghcn: 'mapTool.layerGhcn' } as const

// the stations are the server's matches already, as the places are; the pages and actions are matched here
const stationGroups = computed<PaletteGroup[]>(() => {
  const answer = stationAnswer.value
  // as for the places: a text too short to search lists no station of the text before (GH-4775)
  if (!answer || !text.value || text.value.length < MIN_STATION_QUERY.value)
    return []
  return answer.networks.map((found) => {
    const info = STATION_NETWORKS[found.network]
    const items = found.stations.map(station => itemOfStation(found.network, station, stationWords.value, STATION_ICONS[found.network]))
    const more = (hidden: number): PaletteItem => ({
      id: `more-${info.group}`,
      label: t('shell.moreOnMap', { count: hidden, network: t(LAYER_LABELS[found.network]) }),
      icon: 'i-ph-arrow-right',
      to: moreStationsLink(found.network, answer.query),
      more: true,
    })
    // the backend's search by name gives its best five and no count: they are all shown, and the map's own search has the rest
    const shown = found.network === 'forecast' ? items : limitCounted(items, found.total, GROUP_LIMITS.stations!, more)
    // what the server matched by name is worth what its best line says of the text, and at least `STATION_FLOOR`: a line that holds the name is a name
    // (of the lines that are shown: the one that opens the map's own search is none)
    const rank = Math.max(STATION_FLOOR, ...shown.filter(item => !item.more).map(item => rankOfScore(scoreOf(item, text.value) ?? 0)))
    // the answer of the text before stays until the next is there: it is listed, and Enter does not take it (GH-4775)
    const stale = answer.query !== text.value
    return { id: info.group, label: t(STATION_HEADINGS[found.network]), rank, items: stale ? shown.map(item => ({ ...item, stale })) : shown }
  })
})

/** What is typed, where it is an id of WMO's or ICAO's schemes: offered to every network, not run for it */
const typedId = computed(() => placeMode.value ? null : parseStationId(text.value))
/** The search of every network for an id: running, answered (with the stations, maybe none) or failed */
interface IdSearch {
  id: string
  status: 'running' | 'done' | 'failed'
  rows: StationIdsStation[]
}
const idSearch = shallowRef<IdSearch | null>(null)
const explorerTool = TOOLS.find(tool => tool.key === 'explorer')

async function searchAllNetworks(typed: TypedStationId) {
  idSearchRequest?.abort()
  const controller = idSearchRequest = new AbortController()
  idSearch.value = { id: typed.id, status: 'running', rows: [] }
  try {
    const answer = await $fetch<StationIdsResponse>('/api/station-ids', { query: { [typed.param]: typed.id }, signal: controller.signal, retry: 0, ...API_ANSWER })
    if (controller.signal.aborted)
      return
    idSearch.value = { id: typed.id, status: 'done', rows: sortedIdRows(answer.stations ?? []) }
  }
  catch {
    if (!controller.signal.aborted)
      idSearch.value = { id: typed.id, status: 'failed', rows: [] }
  }
}

// a text that is no longer the id that was searched for gives up the search, and its stations are gone with it
watch(typedId, (typed) => {
  if (idSearch.value && idSearch.value.id !== typed?.id) {
    idSearchRequest?.abort()
    idSearch.value = null
  }
})

/**
 * The group of the search of every network for the id that is typed, or of the stations it found. Four letters are a word as often as a code
 * (`wind`, `kiel`, `dark`): where they are not typed in capitals, as a code is, the offer for them is made only where nothing else answers the
 * text, once the stations and the index of the words are in; and it follows what else is found, so that Enter is never taken for it.
 *
 * @param others - How many results the text has apart from this group
 * @param settled - Whether the stations and the words of the text have been looked for
 * @param wordRank - The rank of the offer for four letters, which is below that of every group that answers
 */
function idGroupsFor(others: number, settled: boolean, wordRank: number): PaletteGroup[] {
  const typed = typedId.value
  if (!typed)
    return []
  const search = idSearch.value?.id === typed.id ? idSearch.value : null
  if (!search && typed.kind === 'icao' && typed.id !== text.value && !(settled && others === 0))
    return []
  const label = t('shell.stationsWithId', { id: typed.id })
  if (search?.status === 'done' && search.rows.length) {
    const providers = new Map((providerList.value?.providers ?? []).map(provider => [provider.provider, provider.name_short]))
    const words = (provider: string) => ({ provider: providers.get(provider) ?? provider.toUpperCase(), network: stationWords.value.network, opensExplorer: t('shell.opensExplorer') })
    return [{
      id: 'station-ids',
      rank: RANK.idOffer,
      label,
      items: search.rows.map(row => itemOfIdRow(row, words(row.provider), { map: MAP_TOOL.icon, explorer: explorerTool?.icon ?? 'i-ph-arrow-right' })),
    }]
  }
  const hint = !search
    ? t('shell.searchAllNetworksHint')
    : search.status === 'running'
      ? t('shell.searchingAllNetworks')
      : search.status === 'failed' ? t('shell.allNetworksFailed') : t('shell.allNetworksNone', { id: typed.id })
  return [{
    id: typed.kind === 'icao' ? 'station-ids-icao' : 'station-ids',
    rank: typed.kind === 'icao' ? wordRank : RANK.idOffer,
    // what it is, until it has found stations: a group of one option that asks every network
    label: t('shell.allNetworksGroup'),
    items: [{
      id: 'station-ids-search',
      label: t('shell.searchAllNetworks', { id: typed.id }),
      description: hint,
      icon: 'i-ph-globe-hemisphere-west',
      keepOpen: true,
      run: () => void searchAllNetworks(typed),
    }],
  }]
}

const placesGroup = computed<PaletteGroup>(() => ({
  id: 'places',
  label: t('ask.placesGroup'),
  // a text too short to search lists no place of the text before, at once and not a pause later: nothing is being searched for it (GH-4775)
  items: text.value.length < MIN_STATION_QUERY.value
    ? []
    : stations.value
        .map(placeOf)
        .filter((place): place is Place => place !== null && !savedStationIds.value.has(place.id))
        .map(place => ({
          id: `place-${place.id}`,
          label: place.name,
          description: place.region ?? undefined,
          icon: 'i-ph-map-pin',
          stale: stationsFor.value !== text.value,
          run: () => choosePlace(place),
        })),
}))

/** The groups, the best first */
const ranked = computed<PaletteGroup[]>(() => {
  // the towns (OpenStreetMap's places) lead the stations, which are the backend's matches, as they are
  if (placeMode.value)
    return [...savedGroup.value, ...osmPlacesGroup.value, placesGroup.value].filter(group => group.items.length)
  const matched = filterGroups(pageGroups.value, query.value)
  // the cards of About and Support, found by their words, are with the pages of the project
  const cardHits = site && text.value ? site.findPages(text.value).filter(hit => hit.kind === 'about' || hit.kind === 'support') : []
  const cards = cardHits.map(hit => itemOfHit(hit, HIT_ICONS[hit.kind]!))
  if (cards.length) {
    const project = matched.find(group => group.id === 'project')
    const items = limitItems(cards, GROUP_LIMITS.project!)
    // the cards rank as the other hits of the pages do
    const rank = rankOfHits(cardHits, textWords.value)
    if (project) {
      project.items = [...project.items, ...items]
      project.rank = Math.max(project.rank ?? 0, rank)
    }
    else {
      matched.push({ id: 'project', label: t('shell.project'), rank, items })
    }
  }
  // a town or a station that is listed as a saved place leads where its own result would, which is left out
  const savedLinks = new Set(savedGroup.value.flatMap(group => group.items.flatMap(item => item.to ? [item.to] : [])))
  const unsaved = [...osmPlacesGroup.value, ...stationGroups.value].map(group => ({ ...group, items: group.items.filter(item => !item.to || !savedLinks.has(item.to)) }))
  const found = [...placeGroup.value, ...savedGroup.value, ...unsaved.filter(group => group.items.length), ...matched, ...wordGroups.value]
  // (the stations of the text are looked for after a pause: until then nothing has been asked for it, and what is listed of them is the text before's, which no offer may follow)
  const settled = !stationsPending.value && stationsSearchedFor.value === text.value && !site?.loading.value && !stationAnswer.value?.pending.length
  // the groups of the text before, greyed until its answer is there, are no answer to this text: they do not make four letters a word, nor do they rank the offer (GH-4821:
  // `edd`, then `eddh`, hid the offer for the id until the places of `eddh` had answered)
  const answering = found.filter(group => group.items.some(item => !item.stale))
  // the documentation's sections are no answer that makes four letters a word: `eddh` is in the text of two pages, and is still an ICAO code
  const others = answering.filter(group => group.id !== 'docs').reduce((sum, group) => sum + group.items.filter(item => !item.stale).length, 0)
  // an id typed as one (a WMO number, a WIGOS identifier, a code in capitals) is what the reader means: a page that only mentions it comes after the offer, which the
  // bonus of a page's title would otherwise put it above (GH-5374)
  const asId = !!typedId.value && (typedId.value.kind !== 'icao' || typedId.value.id === text.value)
  const after = asId ? answering.filter(group => group.mentionsOnly) : []
  // the offer for four letters is below every group that answers (but for a page that only mentions a code in capitals), which is how Enter is never taken for it
  const below = Math.min(RANK.idOfferWord, ...answering.filter(group => !after.includes(group)).map(group => (group.rank ?? 0) - 0.01))
  // a code in capitals has no rank of its own as an offer: it takes that of the page, so that nothing the page was above passes the two
  const offer = idGroupsFor(others, settled, Math.max(below, ...after.map(group => group.rank!)))
  const placed = found.map(group => after.includes(group) && offer[0] ? { ...group, rank: Math.min(group.rank!, offer[0].rank! - 0.01) } : group)
  return orderGroups([...placed, ...offer])
})
/**
 * The rows listed since a mouse moved over the list, in the order they came in: until it leaves, or another text is typed, what arrives is listed below them,
 * so that a row does not move from under the pointer between looking and pressing (GH-5306). A group that gains rows still pushes those below it down, and
 * so do the greyed rows of a text before as they are replaced: there is no hold while there are any.
 */
const heldOrder = shallowRef<string[] | null>(null)
/** What is listed */
const shown = computed(() => heldOrder.value ? keepOrder(ranked.value, heldOrder.value) : ranked.value)
const flat = computed(() => shown.value.flatMap(group => group.items))
// what arrives under the hold holds its place too, against what arrives after it
watch(flat, (list) => {
  const held = heldOrder.value
  if (!held)
    return
  const came = list.filter(item => !held.includes(item.id)).map(item => item.id)
  if (came.length)
    heldOrder.value = [...held, ...came]
})

function holdRows(event: PointerEvent) {
  // a finger has no place it rests at; the greyed rows of the text before are about to be replaced
  if (event.pointerType === 'mouse' && !heldOrder.value && !flat.value.some(item => item.stale))
    heldOrder.value = flat.value.map(item => item.id)
}
/** The groups as an answer to the text typed now: the greyed rows of the text before are no result of it, and are not counted (GH-4775) */
const currentGroups = computed(() => shown.value.map(group => ({ ...group, items: group.items.filter(item => !item.stale) })).filter(group => group.items.length))
const currentCount = computed(() => currentGroups.value.reduce((sum, group) => sum + group.items.length, 0))
const optionId = (item: PaletteItem) => `${listId}-${item.id}`
const active = computed(() => flat.value[Math.min(activeIndex.value, flat.value.length - 1)])
const activeId = computed(() => active.value ? optionId(active.value) : undefined)

/** Whether the reader has moved the highlight for the text that is typed: an arrow key, a page key, the pointer over an option */
let moved = false
watch(text, () => {
  activeIndex.value = 0
  moved = false
  heldOrder.value = null
})
/** Whether the whole of a row is within what the list shows of its rows */
function inSight(id: string): boolean {
  const row = document.getElementById(id)
  const list = row?.closest('[role="listbox"]')
  if (!row || !list)
    return false
  const { top, bottom } = row.getBoundingClientRect()
  const shows = list.getBoundingClientRect()
  // a pixel of grace: a row the arrows brought to the edge ends a fraction of one beyond it, as the list scrolls by whole pixels
  return top >= shows.top - 1 && bottom <= shows.bottom + 1
}
// The highlight follows the first option, the best match, until the reader moves it (an arrow key, a page key, the pointer over an option) or has had the time to see it
// (GH-5306): results that arrive right after the first (the places after a pause, the documentation's index when the search is first opened) may rank above it, and the
// best match is what Enter takes then. Once the reader has chosen or seen it, the highlight stays on that option, by its id, whatever arrives in front of it (but for
// the offer for four letters, below).
// A new text starts at the first result again and is not moved (the watch of the query above); the offer of the search of every network for four letters holds it only until something
// new comes above, unless the reader has chosen it.
let highlightedFor = ''
watch(flat, (list, old) => {
  const sameText = highlightedFor === text.value
  highlightedFor = text.value
  if (!sameText) {
    moved = false
    return
  }
  if (!old.length)
    return
  if (!moved) {
    activeIndex.value = 0
    return
  }
  const previous = old[Math.min(activeIndex.value, old.length - 1)]
  if (!previous)
    return
  // the offer of the search of every network for four letters is below every group that answers, and Enter is never taken for it unasked: where a result that was not
  // there before comes above an offer the reader has not chosen (pressed Enter on), the highlight goes to the best match (GH-4836). Chosen, it stays where it is.
  if (previous.id === 'station-ids-search' && typedId.value?.kind === 'icao' && idSearch.value?.id !== typedId.value.id) {
    const before = new Set(old.filter(item => !item.stale).map(item => item.id))
    const offer = list.findIndex(item => item.id === previous.id)
    // gone, as it is once something else answers the four letters, it has nothing to hold either
    if (offer === -1 || list.slice(0, offer).some(item => !item.stale && !before.has(item.id))) {
      activeIndex.value = 0
      moved = false
      return
    }
  }
  const at = list.findIndex(item => item.id === previous.id)
  if (at === -1) {
    // "Show all" of the saved places is gone once it is pressed: the mark stays where it was, on the first place it brought
    if (previous.id === 'more-saved')
      return
    // any other row that is gone: the best match, and not whatever stands where it stood
    activeIndex.value = 0
    moved = false
    return
  }
  if (at === activeIndex.value)
    return
  activeIndex.value = at
  // the same row, further down or up: kept in sight where it was in sight (this runs before the new rows are drawn), and left where the reader has
  // scrolled away from it
  if (inSight(optionId(previous)))
    void nextTick(() => activeId.value && document.getElementById(activeId.value)?.scrollIntoView({ block: 'nearest' }))
})
/** How long a row has to have been marked to be one the reader has seen */
const SEEN_AFTER_MS = 1000
let seenClock: ReturnType<typeof setTimeout> | undefined
watch([text, () => active.value && !active.value.stale ? active.value.id : null], ([, id]) => {
  clearTimeout(seenClock)
  if (id) {
    seenClock = setTimeout(() => {
      moved = true
    }, SEEN_AFTER_MS)
  }
})
onBeforeUnmount(() => clearTimeout(seenClock))
// the stations that the search of every network found are what the reader asked for: the first of them is the active option
watch(idSearch, async (search) => {
  if (search?.status !== 'done' || !search.rows.length)
    return
  await nextTick()
  const first = flat.value.findIndex(item => item.id.startsWith('station-id-'))
  if (first !== -1) {
    // asked for, and listed where the offer was: no rows are held in their places around them
    heldOrder.value = null
    activeIndex.value = first
    // the stations the reader asked for are the highlight, and results that arrive later are not above it
    moved = true
  }
})
watch(activeId, async (id) => {
  await nextTick()
  if (id)
    document.getElementById(id)?.scrollIntoView({ block: 'nearest' })
})

/** How the live region says what a group holds: the number, and of how many where only some are shown */
function sayGroup(group: string, count: number, total?: number): string {
  return total && total > count ? t('shell.resultsOf', { group, count, total }) : t('shell.resultsIn', { group, count })
}

const status = computed(() => {
  // the greyed rows of the text before are listed until its answer is there: that is a search under way, never "0 results" (GH-4775); the search of every network
  // for an id says its own words, below
  const awaited = flat.value.some(item => item.stale)
  // (a station search that failed is said at once, not after the places of the text are there)
  if (stationsPending.value || (awaited && placeMode.value && !stationsFailed.value))
    return placeMode.value ? t('ask.placeSearching') : t('common.loading')
  if (placeMode.value) {
    // places that could not be searched are said whatever the stations found, as in the search
    const placesSaid = placesFailed.value && isPlaceQuery(text.value) ? ` ${t('shell.placesFailed')}` : ''
    if (stationsFailed.value)
      return `${t('ask.placeFailed')}${placesSaid}`
    // the saved places are results before a text that is long enough to search
    const listed = currentGroups.value.flatMap(group => group.items).filter(item => !item.more).length
    // and of how many saved places these are some, as the rest is a press away
    const saved = currentGroups.value.find(group => group.id === 'saved')
    const shownOf = saved && saved.total! > saved.items.filter(item => !item.more).length ? `. ${countsByGroup([saved], sayGroup)}` : ''
    return query.value.trim().length < MIN_STATION_QUERY.value && !listed ? t('ask.placeHint') : `${t('shell.resultsCount', listed)}${shownOf}${placesSaid}`
  }
  // the search of every network for an id takes seconds: said while it runs, and again when it is done by the count of what it found
  if (idSearch.value?.status === 'running' && idSearch.value.id === typedId.value?.id)
    return t('shell.searchingAllNetworks')
  if (awaited)
    return t('common.loading')
  // what is typed is searched when the index of the pages is there (GH-3790)
  if (text.value && site?.loading.value && !flat.value.length)
    return t('common.loading')
  // the count of the results, not of the "more" options that lead on from a group, then how many each group has
  const count = t('shell.resultsCount', currentGroups.value.flatMap(group => group.items).filter(item => !item.more).length)
  const typed = text.value.length
  const groupsSaid = typed > 0 && currentCount.value ? `${count}. ${countsByGroup(currentGroups.value, sayGroup)}` : count
  const said = typed > 0 && typed < MIN_STATION_QUERY.value ? `${groupsSaid}. ${t('shell.stationsHint')}` : groupsSaid
  // a list of stations that is still being read, or could not be, is said: the results may grow, or lack a network's
  const answer = typed >= MIN_STATION_QUERY.value ? stationAnswer.value : null
  // places that could not be searched for are said as well, whatever else the text found
  const placesSaid = placesFailed.value && isPlaceQuery(text.value) ? `. ${t('shell.placesFailed')}` : ''
  if (answer?.pending.length)
    return `${said}. ${t('shell.stationListReading')}${placesSaid}`
  return `${stationsFailed.value || answer?.failed.length ? `${said}. ${t('shell.stationListFailed')}` : said}${placesSaid}`
})

// places that could not be searched (a failure, or a request that ran out of time, GH-4829) are told under the list with a Retry; the field takes the focus
// back from a Retry that worked
const placesDown = computed(() => !placesOff.value && placesFailed.value && placesCurrent.value && isPlaceQuery(text.value))
const placesNotice = useTemplateRef<HTMLElement>('placesNotice')
const field = useTemplateRef<HTMLInputElement>('field')
useFocusAfterRetry(placesDown, placesNotice, () => field.value)

/** Whether the places are shown, which is when their credit is: OpenStreetMap's licence asks for it with the data, and Photon is named as the way to it */
const showsPlaces = computed(() => shown.value.some(group => group.id === 'places-osm'))

const emptyText = computed(() => {
  if (!placeMode.value)
    return t('shell.searchEmpty')
  return query.value.trim().length < MIN_STATION_QUERY.value ? t('ask.placeHint') : stationsPending.value ? t('ask.placeSearching') : stationsFailed.value ? t('ask.placeFailed') : t('shell.searchEmpty')
})

function choose(item: PaletteItem | undefined) {
  if (!item)
    return
  // an action that works on, as the search of every network does, leaves the search open to show what it finds
  if (!item.keepOpen)
    emit('done')
  // and it is the reader's choice, which the highlight stays with whatever arrives (GH-4836), also where it was the first row, never arrowed to
  else
    moved = true
  if (item.run)
    item.run()
  else if (item.external && item.to)
    window.open(item.to, '_blank', 'noopener')
  else if (item.to)
    void navigateTo(navTarget(item.to))
}

/** The pointer is over an option: it is the highlight, and the reader's choice */
function moveTo(item: PaletteItem) {
  // a greyed row of the text before is no choice, and the pointer resting on it is none either (GH-4775)
  if (item.stale)
    return
  const at = flat.value.indexOf(item)
  if (at !== activeIndex.value)
    moved = true
  activeIndex.value = at
}

function onKeydown(event: KeyboardEvent) {
  const count = flat.value.length
  if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
    event.preventDefault()
    if (count)
      activeIndex.value = (activeIndex.value + (event.key === 'ArrowDown' ? 1 : -1) + count) % count
    // a greyed row of the text before is no choice of the reader's to keep: once the answer is there the highlight is its best match again (GH-4775)
    moved = !flat.value[activeIndex.value]?.stale
  }
  else if (event.key === 'PageDown' || event.key === 'PageUp') {
    event.preventDefault()
    if (count)
      activeIndex.value = Math.max(0, Math.min(count - 1, activeIndex.value + (event.key === 'PageDown' ? 5 : -5)))
    moved = !flat.value[activeIndex.value]?.stale
  }
  else if (event.key === 'Enter' && !event.isComposing) {
    event.preventDefault()
    // a result of the text before, still listed within the pause after a key, is no answer to this text: Enter takes none, and the reader presses it again
    // once the results of the text are there (GH-4775)
    if (!active.value?.stale)
      choose(active.value)
  }
}

/** A click takes an option that answers the text typed now; a result of the text before is no choice, as for Enter (GH-4775) */
function click(item: PaletteItem) {
  if (!item.stale)
    choose(item)
}

// no focus of its own here: the dialog puts it on the field, its first stop, once it has noted what had it before,
// which is where it goes back to on Escape
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col">
    <div class="flex items-center gap-3 border-b border-default px-4 py-1">
      <UIcon name="i-ph-magnifying-glass" class="size-5 shrink-0 text-muted" />
      <input
        ref="field"
        v-model="query"
        type="text"
        role="combobox"
        autocomplete="off"
        spellcheck="false"
        aria-autocomplete="list"
        :aria-label="placeMode ? t('ask.placeDialogTitle') : t('shell.search')"
        :aria-expanded="flat.length > 0"
        :aria-controls="flat.length ? listId : undefined"
        :aria-activedescendant="activeId"
        :placeholder="placeMode ? t('ask.placePlaceholder') : t('shell.searchPlaceholder')"
        class="palette-input -ms-2 h-12 min-w-0 flex-1 bg-transparent px-2 text-base text-highlighted placeholder:text-dimmed"
        @keydown="onKeydown"
      >
      <!-- the way out for a touch screen reader, which cannot reach the overlay a sighted reader taps -->
      <UButton
        icon="i-ph-x"
        color="neutral"
        variant="ghost"
        size="sm"
        :aria-label="t('common.close')"
        data-testid="palette-close"
        @click="emit('done')"
      />
    </div>

    <div
      v-if="flat.length"
      :id="listId"
      role="listbox"
      tabindex="0"
      :aria-label="t('shell.results')"
      :aria-activedescendant="activeId"
      class="min-h-0 flex-1 overflow-y-auto overscroll-contain p-2"
      @keydown="onKeydown"
      @pointermove="holdRows"
      @pointerleave="heldOrder = null"
    >
      <div v-for="group in shown" :key="group.id" role="group" :aria-labelledby="`${listId}-group-${group.id}`">
        <div :id="`${listId}-group-${group.id}`" role="presentation" class="px-3 pb-1 pt-3 text-xs font-bold uppercase tracking-wider text-muted">
          {{ group.label }}
        </div>
        <div
          v-for="item in group.items"
          :id="optionId(item)"
          :key="item.id"
          role="option"
          :aria-selected="item === active"
          :aria-disabled="item.stale || undefined"
          class="palette-option"
          @pointermove="moveTo(item)"
          @click="click(item)"
        >
          <ToolTile v-if="item.tile" :tile="item.tile as Tile" :icon="item.icon ?? ''" size="2rem" />
          <span v-else class="grid size-8 shrink-0 place-items-center rounded-lg bg-elevated" aria-hidden="true">
            <UIcon :name="item.icon ?? 'i-ph-arrow-right'" class="size-[1.125rem]" :class="item.mark ? 'text-primary' : 'text-toned'" />
          </span>
          <span class="min-w-0 flex-1">
            <span :lang="item.lang" class="block font-semibold text-highlighted" :class="item.mark ? 'break-words' : 'truncate'"><span v-if="item.mark" class="sr-only">{{ item.mark }}, </span>{{ item.label }}</span>
            <span v-if="item.description" :lang="item.lang" class="block text-sm text-muted" :class="item.mark ? 'break-words' : 'truncate'">{{ item.description }}</span>
          </span>
          <UIcon v-if="item.current" name="i-ph-check-bold" class="size-4 shrink-0 text-primary" />
          <UIcon v-else-if="item.external" name="i-ph-arrow-up-right" class="size-4 shrink-0 text-muted" />
          <UIcon v-else name="i-ph-arrow-elbow-down-left" class="palette-enter size-4 shrink-0 text-muted" />
        </div>
      </div>
    </div>
    <p v-else class="flex-1 px-6 py-10 text-center text-muted">
      {{ emptyText }}
    </p>

    <div v-if="placeMode && savedPlaces.length" class="border-t border-default px-2 py-1">
      <UButton
        :to="localePath(PLACES.to)"
        color="neutral"
        variant="ghost"
        size="md"
        icon="i-ph-star"
        :label="t(PLACES.label)"
        class="min-h-11"
        data-testid="palette-places"
        @click="emit('done')"
      />
    </div>

    <!-- the live region below says it as well -->
    <div v-if="placesDown" ref="placesNotice" class="flex flex-wrap items-center gap-x-3 gap-y-2 border-t border-default px-4 py-2" data-testid="palette-places-failed">
      <p class="min-w-0 text-sm text-error">
        {{ t('ask.placeFailed') }}
      </p>
      <RetryButton :busy="placesPending" data-testid="palette-places-retry" @retry="retryPlaces" />
    </div>

    <!-- the credit of the places (OpenStreetMap's licence, ODbL) and the service that found them, with the group (GH-3791) -->
    <PlacesCredit v-if="showsPlaces" class="border-t border-default px-4 py-2" />

    <div class="flex items-center justify-between gap-4 border-t border-default px-4 py-2.5 text-xs text-muted">
      <p role="status" aria-live="polite" class="min-w-0">
        {{ status }}
      </p>
      <p class="shrink-0 max-sm:hidden" aria-hidden="true">
        {{ t('shell.keysHint') }}
      </p>
    </div>
  </div>
</template>

<style>
/* the field keeps the app's focus ring, drawn inside it so that it lies on the dialog's own colour */
.palette-input:focus-visible {
  outline-offset: -2px;
  border-radius: calc(var(--ui-radius) * 2);
}
.palette-option {
  position: relative;
  display: flex;
  align-items: center;
  gap: 0.75rem;
  padding: 0.5rem 0.75rem;
  border-radius: calc(var(--ui-radius) * 2.5);
  cursor: pointer;
}
.palette-option[aria-selected="true"] {
  background: var(--ui-bg-elevated);
  box-shadow: inset 3px 0 0 var(--ui-primary);
}
.palette-enter {
  visibility: hidden;
}
.palette-option[aria-selected="true"] .palette-enter {
  visibility: visible;
}
/* a result of the text before, listed within the pause after a key, is no choice: greyed as the pickers grey theirs, and without the Enter glyph (GH-4775) */
.palette-option[aria-disabled="true"] {
  opacity: 0.5;
  cursor: default;
}
.palette-option[aria-disabled="true"] .palette-enter {
  visibility: hidden;
}
@media (forced-colors: active) {
  .palette-option[aria-selected="true"] {
    outline: 2px solid Highlight;
    outline-offset: -2px;
  }
}
</style>
