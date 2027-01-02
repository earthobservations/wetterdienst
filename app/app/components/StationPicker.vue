<script setup lang="ts" generic="S extends StationPickerStation">
import type { PlaceMatch } from '#shared/utils/places'
import type { HighlightMenu } from '~/composables/useReaderHighlight'
import type { Point } from '~/utils/map-tool'
import type { SavedPlace } from '~/utils/saved-places'
import type { StationPickerStation } from '~/utils/station'
import type { StationPickerMode, StationPickerTool } from '~/utils/station-picker-mode'
import { isPlaceQuery } from '#shared/utils/places'
import SavedPlaces from '~/components/SavedPlaces.vue'
import SegmentedControl from '~/components/SegmentedControl.vue'
import UseMyLocation from '~/components/UseMyLocation.vue'
import { lookedUp, useSettledAnnouncement, useStationNameLookup } from '~/composables/useStationNameLookup'
import { distanceKm, formatDistance } from '~/utils/map-tool'
// The one way to pick stations, for the explorer, the history, the forecast and the stripes (GH-3877): a toggle
// "List | Map" over the one place where the choice is made, and the stations picked under it, so that a switch never
// hides what was chosen: for several stations as chips (each takes its station out), in both modes; for one station
// (the forecast, the stripes) the search shows it, so it is told once more only on the map, in one line, where there is
// no search (GH-4151). The list is the search field, the map is the map of the stations. A station picked in one
// shows in the other: both read the same `selected`.
//
// The picker holds no list of its own: the caller hands it the stations, and learns by
// `update:open` (the search is open) and `update:mode` (the map is shown, which is also said once for the mode
// remembered) when it is worth fetching a list that is large. `multiple` is the explorer's and the history's
// choice of any number of stations; without it a pick replaces the one before, as the forecast and the stripes
// have it.
//
// An action that belongs beside the toggle goes in the `actions` slot.
//
// Places (GH-3791): with `places`, the search of the list also finds places by name (OpenStreetMap's, through the app's server, as the header's search does:
// from three letters, after a pause, never a position, with the credit under the list), in a group before the stations. A place is no station: choosing one
// is handed to the caller (`update:place`), which shows the stations closest to it and picks one. The list of stations is filtered here (case and accents
// apart, umlauts also written out), not by the menu's own filter, which would drop the places.
//
// Other names (GH-5108): where the text matches few stations of the list, the backend is asked for the stations of the
// caller's `nameQuery` network whose place is also called that ("Munich" for München), and those of the list are put behind
// the list's own matches (`useStationNameLookup`).
//
// "Use my location" (GH-3651): with `locate`, a row under the toggle offers to pick the station nearest to the reader
// (components/UseMyLocation.vue; the position is rounded to about 1 km, and asked for on the press alone). `locate` is
// the query of the `stations` request that is ranked by the position (`rank=1`: provider, network and parameters of
// the stations this picker lists), or `'list'` where the picker holds the whole list already (the stripes' stations
// have no ranking by position, and the list is at hand: nothing is sent): there a station that stopped reporting is passed over and none farther than
// `PLACE_REACH_KM` is picked, as for a saved place (GH-4848). A station found is picked as a pick from the
// search would be (added for several, in place of the one before for one), and its distance is told.
//
// Saved places (GH-4618): a dropdown of the reader's saved towns and stations (components/SavedPlaces.vue), in the picker
// of every tool, to choose from, with the link to "My places"; what is shown is kept with the page's own Save control (GH-4793), not here.
// With the picker's `network` an entry that is a station of it is picked as it is. Any other entry (a town, a station of
// another network) has its position used: the page's own nearest station is picked, and the answer says which it took and
// how far it is; where none is within `PLACE_REACH_KM` it says so and picks none, never a far one (a list the picker holds: only a
// station that still reports). A page that finds the
// stations near a place itself (`places`, the forecast) is handed the entry as a place instead (`update:place`).
import { fold, foldSpelled } from '~/utils/palette'
import { nearestReporting, PLACE_REACH_KM, withinReach } from '~/utils/place-stations'
import { retryRow } from '~/utils/retry-row'
import { isStationOf } from '~/utils/saved-places'
import { readStationPickerMode, writeStationPickerMode } from '~/utils/station-picker-mode'
import { TOUR_FETCH_SCOPE } from '~/utils/tour-scope'
import { withinDeadline } from '~/utils/within-deadline'

const props = defineProps<{
  /** The tool whose picker it is: each remembers its own mode */
  tool: StationPickerTool
  /** Every station that can be picked */
  stations: S[]
  /** The stations picked, one at most without `multiple` */
  selected: S[]
  multiple?: boolean
  /** The list of the stations is on its way */
  loading?: boolean
  /** The list of the stations could not be fetched */
  error?: boolean
  /** The failure of the list is one that no answer came to (an outage, not an answer that says no): the notice has a Retry, which is `retry` (GH-4866) */
  retryable?: boolean
  /** The Retry is under way (`useRetry`'s `busy`) */
  retrying?: boolean
  /** The list was fetched and has no station */
  empty?: boolean
  /** A visible label of the choice (the stripes' "Station"): the search's own where the list is shown */
  label?: string
  /** The nearest station to the reader's position is offered: the query of the ranked `stations` request, or `'list'` */
  locate?: Record<string, string | undefined> | 'list'
  /**
   * Of a list the picker holds (`locate` is `'list'`): the station that stands for a position, where the page's rule is not simply the nearest, with the closer one it
   * passed over and why, or the years no record is long enough for (GH-5367, GH-5415); null where none does
   */
  standFor?: (point: Point) => { station: S, closer?: { station: S, why: 'wmo' | 'record' }, short?: { from: number, to: number } } | null
  /** The list is filtered by what the reader types: the map stays where it is when it changes */
  holdMapCenter?: boolean
  /** The search also finds places by name (GH-3791), which are handed over by `update:place` */
  places?: boolean
  /** Starts as the list whatever view is remembered, so that no map is made, and no tile asked for, until this is lifted or the reader picks the map */
  holdMap?: boolean
  /** The heading of the stations beside the places: "Forecast stations" where the caller says nothing else (GH-4850) */
  stationsLabel?: string
  /** The query of the `stations` request the list is of (provider, network, parameters), to look up other names of a place with (GH-5108) */
  nameQuery?: Record<string, string | undefined>
  /** The network whose stations these are: a saved station of it is picked as it is (GH-4618) */
  network?: { provider: string, network: string }
}>()

const emit = defineEmits<{
  'update:selected': [stations: S[]]
  /** The search is open (its menu is) */
  'update:open': [open: boolean]
  /** The mode shown: once on setup, for the one remembered, then for each change */
  'update:mode': [mode: StationPickerMode]
  /** A place was chosen in the search (with `places`): the caller finds the stations near it */
  'update:place': [place: PlaceMatch]
  /** The reader picked what is picked already: no change of the selection, but a choice all the same */
  'pickedAgain': []
  /** The Retry of the notice that the list could not be fetched is pressed: the caller asks for it again */
  'retry': []
}>()

defineSlots<{
  /** What goes beside the toggle: an action on the choice, as one that picks a station for you */
  actions?: () => unknown
}>()

const { t, locale } = useI18n()
const { MapStations, notLoaded: mapNotLoaded } = useMapStations()

const mode = ref<StationPickerMode>(props.holdMap ? 'list' : readStationPickerMode(props.tool))
watch(mode, value => emit('update:mode', value), { immediate: true })

const lookupProblem = ref('')
const open = ref(false)
watch(open, value => emit('update:open', value))

const root = ref<HTMLElement | null>(null)
const panel = ref<HTMLElement | null>(null)
const panelId = useId()
const selectId = useId()
const selectedLineId = useId()

// the station a visible label leaves unnamed: the search of one station, which the label (not its text) names
const selectedForLabel = computed(() => !props.multiple && props.label && mode.value === 'list' ? props.selected[0] : undefined)

const modeOptions = computed(() => [
  { value: 'list' as const, label: t('stationSelection.modeList'), icon: 'i-ph-list-magnifying-glass' },
  { value: 'map' as const, label: t('stationSelection.modeMap'), icon: 'i-ph-map-trifold' },
])

// where the list is the page's own (the stripes, `locate` is `'list'`) it is reloaded by changing what it is of, or by reloading the page: the text of the picker that opens and closes does not fit
// where it can be asked for again the Retry is the way, and the text says only what happened (GH-4866)
const loadErrorText = computed(() => props.retryable ? t('stationSelection.loadFailed') : props.locate === 'list' ? t('stationSelection.loadErrorList') : t('stationSelection.loadError'))
// the list is told, and the Retry is offered, until a Retry that works takes the notice away: the focus goes on to the search that its list fills
const failedNotice = useTemplateRef<HTMLElement>('failedNotice')
// the notice stays while its Retry is under way, which keeps the button, and the focus it holds, where they are
const failureShown = computed(() => !!props.error && (!props.loading || (!!props.retryable && !!props.retrying)))
// the notice's text is mounted anew for each failure, so that a Retry that fails too is announced again
const failures = ref(0)
watch(() => props.loading, (now) => {
  if (!now && props.error)
    failures.value++
})

const mapHint = computed(() => props.multiple ? t('stationSelection.mapHintMultiple') : t('stationSelection.mapHint'))

// What a screen reader is told about a change of mode that the reader made (the radio says which it is): what the
// search takes, or what a tap on the map does (not where the map's code could not be loaded, which says so itself).
// Nothing until the first change.
const changedByReader = ref(false)
// a map that was held back is the remembered view again, unless the reader has chosen one since (GH-4877)
watch(() => props.holdMap, (held) => {
  if (!held && !changedByReader.value)
    mode.value = readStationPickerMode(props.tool)
})
const announcement = computed(() => {
  if (!changedByReader.value)
    return ''
  if (mode.value === 'list')
    return t('stationSelection.announceList')
  return mapNotLoaded.value ? '' : mapHint.value
})

// A map asked for by a switch that is not there yet (its code, and the list of the stations, are on their way) takes
// the focus as soon as it is
let focusMapWhenReady: FocusOptions | null = null

function focusMap(options?: FocusOptions) {
  const container = panel.value?.querySelector<HTMLElement>('.leaflet-container')
  if (container) {
    focusMapWhenReady = null
    container.focus(options)
  }
  else {
    focusMapWhenReady = options ?? {}
  }
}

function focusContent(options?: FocusOptions) {
  if (mode.value === 'map') {
    // a map that is not there yet: the focus waits in the picker, on its toggle, where `onMapReady` carries it on
    if (!panel.value?.querySelector('.leaflet-container'))
      root.value?.querySelector<HTMLElement>('[role="radio"][aria-checked="true"]')?.focus(options)
    focusMap(options)
  }
  else {
    panel.value?.querySelector<HTMLElement>('button')?.focus(options)
  }
}

const inTour = !!inject(TOUR_FETCH_SCOPE, undefined)

// The reader's own choice: remembered, announced, and (`onActivate`) the focus goes into what it shows
function setMode(value: StationPickerMode) {
  if (value === mode.value)
    return
  mode.value = value
  focusMapWhenReady = null
  open.value = false
  // not in the tool a tour shows (GH-5035), whose choices are not the reader's to be remembered
  if (!inTour)
    writeStationPickerMode(props.tool, value)
  changedByReader.value = true
}

// A click, or Enter or Space, on the toggle is a decision to use the mode: the focus goes into the search or the
// map. The arrow keys keep it on the toggle (`SegmentedControl`), to walk along it. A pointer's click does not scroll
// the page to what it focuses (`event.detail` is the number of clicks, 0 for a key): the reader is looking at it
async function onActivate(_value: StationPickerMode, event: MouseEvent) {
  await nextTick()
  focusContent({ preventScroll: event.detail > 0 })
}

// The map is there: it takes the focus a switch asked for, unless the reader has gone on since (the focus is in the
// picker or nowhere); the ask is dropped where it is not taken, and where the focus leaves the picker
function onMapReady() {
  if (!focusMapWhenReady)
    return
  const active = document.activeElement
  if (root.value?.contains(active) || active === document.body || active === null)
    focusMap(focusMapWhenReady)
  else
    focusMapWhenReady = null
}

function onFocusOut(event: FocusEvent) {
  const next = event.relatedTarget
  if (focusMapWhenReady && next instanceof Node && !root.value?.contains(next))
    focusMapWhenReady = null
}

// ---- what the search shows, and what it hands over ---------------------------------------------------------

const stationItems = computed(() => props.stations.map(station => ({ label: stationLabel(station), value: station.station_id })))

// the places (GH-3791): asked for by the text of the search, while the list is the search and not the map
const searchTerm = ref('')
const placesWanted = computed(() => !!props.places && mode.value === 'list')
const { places: placesFound, current: placesCurrent, failed: placesFailed, off: placesOff, pending: placesPending, retry: retryPlaces } = usePlacesSearch(searchTerm, { enabled: placesWanted })
const PLACE_PREFIX = 'place:'
// the places of the text before this one are gone with the text that is no name any more (backspaced to two letters, cleared): at once, not a pause later. The answer of
// a text that is typed over stays in the list until the next one is there (a list that goes with every key flickers), and is no choice: its rows are disabled, which
// the arrow keys and Enter skip, so that Enter within the pause takes no place of the text before (GH-4775)
const placeItems = computed(() => !placesWanted.value || placesOff.value || !isPlaceQuery(searchTerm.value)
  ? []
  : placesFound.value.map(place => ({
      label: place.name,
      description: [t(`shell.placeKinds.${place.kind}`), place.region].filter(Boolean).join(' · '),
      value: `${PLACE_PREFIX}${place.id}`,
      icon: 'i-ph-map-pin',
      disabled: !placesCurrent.value,
    })))

// The first place is the one Enter takes (GH-4775): the rows of the text before are disabled while the answer of the text is awaited, so the menu's highlight (which it moves to the
// first row that is not disabled at every key) is on the first station then, and nothing moves it up to the places that arrive. Where places come that can be chosen, the first is
// highlighted, however fast the text was typed, unless the reader has put the highlight somewhere: the arrow keys and the pointer are told (`useReaderHighlight`, as in `PlaceField`,
// GH-4821). While the greyed places of the text before are listed, Enter takes nothing the reader has not moved to.
const menu = useTemplateRef<HighlightMenu>('menu')
const { highlightFirst, startOver } = useReaderHighlight(menu, { text: searchTerm, open, awaiting: () => placeItems.value.some(item => item.disabled) })

// places that could not be searched (a failure, or a request that ran out of time, GH-4829) are said in the list, with a Retry, in a group after the stations, so
// that Enter still takes the first station where one matches
const placesDown = computed(() => placesWanted.value && !placesOff.value && placesFailed.value && placesCurrent.value && isPlaceQuery(searchTerm.value))
const downRows = computed(() => !placesDown.value
  ? []
  : [
      { label: t('place.placesUnavailable'), value: '', icon: 'i-ph-warning', disabled: true },
      retryRow(t('common.retry'), placesPending.value, retryPlaces, () => startOver()),
    ])
// each label folded once, without accents and with the umlauts written out, so that `lodz` finds `Łódź` and `muenchen` finds `München`
const foldedItems = computed(() => stationItems.value.map(item => ({ item, plain: fold(item.label), spelled: foldSpelled(item.label) })))
/**
 * The stations the typed text keeps of the list itself. The menu's own filter is off: it knows no `muenchen` for `München`, and with places it would
 * drop a place whose name is not in the text.
 */
const matchedStations = computed(() => {
  const text = searchTerm.value.trim()
  if (!text)
    return stationItems.value
  const plain = fold(text)
  const spelled = foldSpelled(text)
  const found = foldedItems.value.filter(entry => entry.plain.includes(plain) || entry.spelled.includes(spelled))
  // without places the labels that start with the text come first, as the menu's own filter orders them: Enter takes the first row
  if (!props.places) {
    const rank = (entry: typeof found[number]) => entry.plain.startsWith(plain) || entry.spelled.startsWith(spelled) ? 0 : 1
    found.sort((a, b) => rank(a) - rank(b))
  }
  return found.map(entry => entry.item)
})
// the stations of another name of the place, which the backend knows (GH-5108): not in the tool a tour shows, which asks for nothing of its own
const nameLookup = useStationNameLookup({
  text: searchTerm,
  query: () => mode.value === 'list' && !inTour ? props.nameQuery : undefined,
  own: () => matchedStations.value.length,
  listed: () => props.stations.length > 0,
})
const lookedUpItems = computed(() => {
  const own = matchedStations.value.map(item => ({ station_id: item.value }))
  // a station the backend names and the list has not (a closed one, where the caller lists none) is none of this list's
  return lookedUp(props.stations, own, nameLookup.ids.value).map(station => ({ label: stationLabel(station), value: station.station_id }))
})
const shownStations = computed(() => lookedUpItems.value.length ? [...matchedStations.value, ...lookedUpItems.value] : matchedStations.value)
/**
 * Whether the list has headings ("Places", "Forecast stations"): the menu then draws it as named groups (role group, labelled by its heading) and is not virtualised, which is
 * only for a list that is short: the text of three letters has narrowed the stations, and a text that still keeps over `HEADED_LIST_MAX` of them has the places and the stations
 * with no headings in a virtualised list, the places told from the stations by their pin and what they are.
 */
const HEADED_LIST_MAX = 300
const headed = computed(() => (placeItems.value.length > 0 || placesDown.value) && shownStations.value.length <= HEADED_LIST_MAX)
// With headings the items are two groups (an array of arrays, as the menu takes them): each is drawn as a `role="group"` of its own, labelled by its own heading with its own id.
// One flat array with two labels would be drawn as one group and the two labels would share an id.
const items = computed(() => headed.value
  ? [
      ...(placeItems.value.length ? [[{ type: 'label' as const, label: t('shell.placesGroup') }, ...placeItems.value]] : []),
      ...(shownStations.value.length ? [[{ type: 'label' as const, label: props.stationsLabel ?? t('stationSelection.stationsGroup') }, ...shownStations.value]] : []),
      ...(downRows.value.length ? [[{ type: 'label' as const, label: t('shell.placesGroup') }, ...downRows.value]] : []),
    ]
  : [...placeItems.value, ...shownStations.value, ...downRows.value])

// a Retry that works takes its notice, and the focus in it, away: the focus goes on to the search the list fills (the map, which has no control to take it, leaves it where it falls)
useFocusAfterRetry(() => !!props.retryable && failureShown.value, failedNotice, () => (menu.value as { triggerRef?: HTMLElement } | null)?.triggerRef)
const choosablePlaces = computed(() => placeItems.value.filter(item => !item.disabled).map(item => item.value).join('\n'))
watch(choosablePlaces, (now) => {
  if (now)
    void highlightFirst()
}, { flush: 'post' })
// stations of another name that arrive are highlighted where nothing else is: Enter takes the first row
watch(() => lookedUpItems.value.map(item => item.value).join('\n'), (now) => {
  if (now)
    void highlightFirst()
}, { flush: 'post' })
// a search of the places that failed, or a Retry that found none, draws the list anew (with headings, or without): the highlight is put back (GH-4829)
watch(() => `${headed.value} ${placesDown.value}`, () => void highlightFirst(), { flush: 'post' })

// A virtualised list draws a heading (a label of the menu) as a bare element with `aria-setsize` and `aria-posinset`, which no role allows (axe: aria-allowed-attr, critical),
// so a list with headings is not virtualised, and is short (`headed`).
// What a screen reader is told of the search (the menu has no count of its own): how many results the text has, a moment after the last key, and
// that the places could not be searched where they could not
// the rows that are a choice: the greyed rows of the text before are no result of this text (GH-4775)
const resultCount = computed(() => placeItems.value.filter(item => !item.disabled).length + shownStations.value.length)
const searchAnnounced = useSettledAnnouncement(() => {
  // told where the text has places, or stations that the backend was asked for (GH-5108)
  if ((!props.places && !nameLookup.searched.value) || !open.value || !searchTerm.value.trim())
    return ''
  // once, with the stations of another name in it: a slow lookup is not waited for where there is something to tell meanwhile, and "0 results" is not said while it is asked
  // (a failure of the places is said meanwhile, with no count)
  // not the failure of the text before this one, and nothing during a Retry, so that a second failure is said again
  if (nameLookup.pending.value && !resultCount.value)
    return placesDown.value && !placesPending.value ? t('shell.placesFailed') : ''
  if (nameLookup.pending.value && !nameLookup.overdue.value)
    return ''
  // the greyed places of the text before are listed until its own are there: no count until then, which would say "0 results" for a text that is being searched (GH-4775)
  if (placeItems.value.some(item => item.disabled) || (placesDown.value && placesPending.value))
    return ''
  // nor "0 results" while the places of a first text are still searched, with none yet to be listed greyed (GH-5144)
  const placesAwaited = placesWanted.value && !placesOff.value && isPlaceQuery(searchTerm.value) && !placesCurrent.value
  if (placesAwaited && !resultCount.value)
    return ''
  // the failure flag is kept from the text before until this one's answer: `placesDown` is this text's (GH-5144)
  return `${t('shell.resultsCount', resultCount.value)}${placesDown.value ? `. ${t('shell.placesFailed')}` : ''}`
}, () => searchTerm.value.trim())

// The search's model: the picked stations as items, an array for several and one item (or none) for one. A pick is judged by the answers of the text it was made in, so
// the text is cleared here, once the pick is read, and not by the menu (`reset-search-term-on-select` is off on it): Nuxt UI 4.13 clears it before it hands the pick on
interface PickedItem { label: string, value: string }
const selectedItems = computed({
  get: () => {
    const picked = props.selected.map(station => ({ label: stationLabel(station), value: station.station_id }))
    return props.multiple ? picked : picked[0]
  },
  set: (value: PickedItem | PickedItem[] | undefined) => {
    const chosen = Array.isArray(value) ? value : value ? [value] : []
    // a place is no pick of a station: it is handed over, and the pick stays as it was
    const place = chosen.find(item => item.value.startsWith(PLACE_PREFIX))
    if (place) {
      const match = !placesCurrent.value ? undefined : placesFound.value.find(found => `${PLACE_PREFIX}${found.id}` === place.value)
      if (match) {
        choseByHand()
        emit('update:place', match)
        searchTerm.value = ''
      }
      return
    }
    // the stations picked before are looked up too: the list may not be in yet where the pick was restored from a link
    const known = [...props.stations, ...props.selected]
    const stations = chosen
      .map(item => known.find(station => station.station_id === item.value))
      .filter((station): station is S => station !== undefined)
    pickByHand(props.multiple ? stations : stations.slice(0, 1))
    searchTerm.value = ''
  },
})

// The only way a pick reaches the caller, from the search, the map and the chips; an unchanged pick is not handed on
function pick(stations: S[]) {
  const ids = (list: S[]) => list.map(station => station.station_id).join('\n')
  if (ids(stations) === ids(props.selected)) {
    emit('pickedAgain')
    return
  }
  // what was told of a position that picked nothing is over with a pick, and what waits for the list is no longer wanted
  dropWaiting()
  lookupProblem.value = ''
  emit('update:selected', stations)
}

// A pick by hand is later than a lookup of the position or of a saved place that is still out, which is dropped, answer and failure alike (GH-5166)
function pickByHand(stations: S[]) {
  choseByHand()
  pick(stations)
}

// The map hands over the selection it was shown, changed by the tap: for one station, the one tapped
function onMapSelected(stations: S[]) {
  pickByHand(props.multiple ? stations : stations.slice(-1))
}

// ---- the station nearest to the reader ---------------------------------------------------------------------

const resolving = ref(false)
const found = ref('')
let lookup = 0
// what choosing a saved place came to (GH-4618): its own lookup. The reader's position drops it, as it drops the position's, so that only the
// latest of the two lands
const savedStatus = ref('')
const savedProblem = ref('')
let savedLookup = 0
// what the reader chose by hand or from the saved places, counted: a position the browser gives only after one is not picked from (GH-5166)
let readerChoices = 0
let choicesAtPress = 0
function choseByHand() {
  readerChoices++
  lookup++
  savedLookup++
  dropWaiting()
  resolving.value = false
}

// a station chosen outside the picker (the Forecast's list under a place) is a choice by hand too (GH-5200)
/**
 * What the picker says of a pick it made by itself, the nearest station to a position or to a saved place. It is written after the pick is told, and stays
 * until the next position or saved place: whoever would fold the picker away looks whether it changed with the pick
 */
const told = () => `${found.value}${savedStatus.value}`
defineExpose({ choseByHand, told, focusContent })

// What was asked for while the list the picker holds (`locate` is `'list'`) is on its way: it is applied once the list is in, and never told as having no station near.
// The position (GH-5078) and the saved place each have their own, and the latest of the two is the only one kept
let waitingPosition: Point | null = null
let waitingForList: { entry: SavedPlace, ticket: number } | null = null
/** The reader has chosen something else: nothing that waits for the list is applied any more */
function dropWaiting() {
  if (!waitingPosition && !waitingForList)
    return
  waitingPosition = null
  waitingForList = null
  resolving.value = false
  found.value = ''
  savedStatus.value = ''
}

async function nearestTo(point: Point): Promise<S | null> {
  // the list in hand has the closed stations too: a closed one has no weather now, and is passed over, as for a saved place (GH-4848)
  // where the page's rule finds none within reach, the nearest is told as too far
  if (props.locate === 'list')
    return props.standFor?.(point)?.station ?? nearestReporting(point, props.stations)?.station ?? null
  const query = { ...props.locate, latitude: point.latitude, longitude: point.longitude, rank: 1 }
  const answer = await withinDeadline(signal => $fetch<{ stations: S[] }>('/api/stations', { query, ...API_FETCH, signal }))
  return answer.stations?.find(station => station.latitude != null && station.longitude != null) ?? null
}

// Another dataset or network (`locate` changed): a lookup on its way was made for the one before, and its answer is
// not a station of this one. It is dropped, with what was told of it.
watch(() => JSON.stringify(props.locate), () => {
  lookup++
  savedLookup++
  waitingPosition = null
  waitingForList = null
  resolving.value = false
  found.value = ''
  lookupProblem.value = ''
  savedStatus.value = ''
  savedProblem.value = ''
})

// another network, or another list of stations: what was told of the position was about the one before (`locate` stays `'list'` where the source changes)
watch([() => props.network?.provider, () => props.network?.network, () => props.stations], () => {
  lookupProblem.value = ''
  // the station named as nearest, to the position or to a saved place, was the nearest of the list before (GH-5078). A list the page does not hold itself is
  // not what a ranked request looks through, and what waits for the list is told when it is in
  if (props.locate !== 'list' || waitingPosition || waitingForList)
    return
  found.value = ''
  savedStatus.value = ''
  savedProblem.value = ''
})

// Another rule for a position (the years it goes by changed): what was told of the station it took was said under the one before. Nothing else was
watch(() => props.standFor, () => {
  if (!waitingPosition)
    found.value = ''
})

// "Forget my position" (GH-4014): a lookup still on its way is dropped, with what was told of it, so that its late answer
// does not pick the station or tell a position that is gone. Synchronous, so that no answer lands between the forget and
// this. The station already picked stays picked, as the reader's own.
// the position's own state, which `useMyLocation` shares (it also reads the storage, which a picker without `locate` need not)
const position = useState<Point | null>('wd-location-position', () => null)
watch(position, (now) => {
  if (now)
    return
  lookup++
  waitingPosition = null
  resolving.value = false
  found.value = ''
  lookupProblem.value = ''
}, { flush: 'sync' })

// several: the station is added, and a selection that has it already is left as it is; one: it replaces the pick
function addPick(station: S) {
  const picked = props.selected.some(one => one.station_id === station.station_id)
  pick(props.multiple ? (picked ? props.selected : [...props.selected, station]) : [station])
}

function onLocate() {
  choicesAtPress = readerChoices
}

function onLocated(point: Point) {
  if (readerChoices === choicesAtPress)
    void onPosition(point)
}

function onSavedChoose(entry: SavedPlace) {
  readerChoices++
  void onChoose(entry)
}

// The position was handed over by the button: the station nearest to it is picked, and its distance told. An answer
// that arrives after a later press is not the reader's latest and is dropped.
async function onPosition(point: Point) {
  const mine = ++lookup
  savedLookup++
  savedStatus.value = ''
  savedProblem.value = ''
  resolving.value = true
  found.value = ''
  lookupProblem.value = ''
  waitingForList = null
  waitingPosition = null
  // the list is the picker's own and is on its way: what it will hold is not known yet (GH-5078)
  if (props.locate === 'list' && props.loading) {
    waitingPosition = point
    found.value = t('stationSelection.loading')
    return
  }
  if (props.locate === 'list' && props.error) {
    resolving.value = false
    lookupProblem.value = loadErrorText.value
    return
  }
  try {
    const station = await nearestTo(point)
    if (mine !== lookup)
      return
    if (!station) {
      lookupProblem.value = t('location.noneNear')
      return
    }
    const km = distanceKm(point, station as Point)
    const away = formatDistance(km, locale.value)
    // never a far station of the list as the reader's: it is told, and not picked (GH-4848). The ranked request is the page's own, whose reach is its own.
    if (props.locate === 'list' && !withinReach(km)) {
      lookupProblem.value = t('location.tooFar', { reach: PLACE_REACH_KM, station: stationShortLabel(station), distance: away })
      return
    }
    addPick(station)
    // a station taken before a closer one is not called the nearest: the closer one is named, with why it was passed over
    const { closer, short } = (props.locate === 'list' ? props.standFor?.(point) : undefined) ?? {}
    const name = stationShortLabel(station)
    if (closer)
      found.value = t(closer.why === 'wmo' ? 'location.nearestWeather' : 'location.nearestRecord', { name, distance: away, closer: stationShortLabel(closer.station), closerDistance: formatDistance(distanceKm(point, closer.station as Point), locale.value) })
    else if (short)
      found.value = t('location.nearestTooShort', { name, distance: away, reach: PLACE_REACH_KM, from: short.from, to: short.to })
    else
      found.value = t('location.nearest', { name, distance: away })
  }
  catch {
    if (mine === lookup)
      lookupProblem.value = t('location.lookupFailed')
  }
  finally {
    if (mine === lookup)
      resolving.value = false
  }
}

// ---- the saved places (GH-4618) ----------------------------------------------------------------------------

/** A station of this network by its id: from the list where it is in, else asked for by its id (the list of the explorer is fetched when the search is opened, not before) */
async function stationById(id: string): Promise<S | null> {
  const known = props.stations.find(station => station.station_id === id)
  if (known)
    return known
  if (!props.locate || props.locate === 'list')
    return null
  const query = { ...props.locate, stations: id }
  const answer = await withinDeadline(signal => $fetch<{ stations: S[] }>('/api/stations', { query, ...API_FETCH, signal }))
  return answer.stations?.find(station => station.station_id === id) ?? null
}

watch(() => props.loading, (now) => {
  if (now)
    return
  const waiting = waitingForList
  waitingForList = null
  if (waiting && waiting.ticket === savedLookup)
    void onChoose(waiting.entry)
  const point = waitingPosition
  waitingPosition = null
  if (point)
    void onPosition(point)
})

async function onChoose(entry: SavedPlace) {
  const mine = ++savedLookup
  lookup++
  resolving.value = false
  found.value = ''
  lookupProblem.value = ''
  savedStatus.value = ''
  savedProblem.value = ''
  waitingForList = null
  waitingPosition = null
  // the list is the picker's own and is on its way (first load, or fetched again as the source or the kind changed): what it will hold is not known yet
  if (props.locate === 'list' && props.loading) {
    waitingForList = { entry, ticket: mine }
    savedStatus.value = t('stationSelection.loading')
    return
  }
  if (props.locate === 'list' && props.error) {
    savedProblem.value = loadErrorText.value
    return
  }
  try {
    // a station of this network is this picker's own: picked as it is
    if (isStationOf(entry, props.network)) {
      const station = await stationById(entry.station.id)
      if (mine !== savedLookup)
        return
      if (station) {
        addPick(station)
        savedStatus.value = t('savedPlaces.picked', { name: entry.name })
        return
      }
    }
    // a town, or a station of another network (or one this list does not have): its position, for the nearest station of this one.
    // A page that finds the stations near a place itself is handed the place
    if (props.places) {
      emit('update:place', { id: `saved:${entry.id}`, name: entry.origin ?? entry.name, kind: 'town', region: entry.region, latitude: entry.latitude, longitude: entry.longitude })
      return
    }
    if (!props.locate) {
      savedProblem.value = t('savedPlaces.noLookup')
      return
    }
    resolving.value = true
    const point = { latitude: entry.latitude, longitude: entry.longitude }
    const station = await nearestTo(point)
    if (mine !== savedLookup)
      return
    if (!station) {
      savedProblem.value = t('savedPlaces.noneNear', { place: entry.name })
      return
    }
    const away = formatDistance(distanceKm(point, station as Point), locale.value)
    // never a far station as the place's: it is told, and not picked
    if (!withinReach(distanceKm(point, station as Point))) {
      savedProblem.value = t('savedPlaces.tooFar', { place: entry.name, reach: PLACE_REACH_KM, station: stationShortLabel(station), distance: away })
      return
    }
    addPick(station)
    savedStatus.value = t('savedPlaces.nearest', { place: entry.name, station: stationShortLabel(station), distance: away })
  }
  catch {
    if (mine === savedLookup)
      savedProblem.value = t('location.lookupFailed')
  }
  finally {
    if (mine === savedLookup)
      resolving.value = false
  }
}

// ---- the chips ---------------------------------------------------------------------------------------------

function focusCheckedMode() {
  root.value?.querySelector<HTMLElement>('[role="radio"][aria-checked="true"]')?.focus()
}

// A chip that is gone takes the focus with it: it goes to the one that took its place, else to the one before, else
// to the toggle
async function removeStation(index: number) {
  pickByHand([...props.selected.slice(0, index), ...props.selected.slice(index + 1)])
  await nextTick()
  const chips = [...(root.value?.querySelectorAll<HTMLElement>('[data-station-chip]') ?? [])]
  const target = chips[Math.min(index, chips.length - 1)]
  if (target)
    target.focus()
  else
    focusCheckedMode()
}

async function clearAll() {
  pickByHand([])
  await nextTick()
  focusCheckedMode()
}
</script>

<template>
  <div ref="root" class="flex flex-col gap-3" data-testid="station-picker" @focusout="onFocusOut">
    <component :is="mode === 'list' ? 'label' : 'span'" v-if="label" :for="mode === 'list' ? selectId : undefined" class="text-sm font-medium">
      {{ label }}
    </component>
    <div class="flex flex-wrap items-center justify-between gap-2" data-print="hide">
      <SegmentedControl
        :model-value="mode"
        :options="modeOptions"
        :label="t('stationSelection.modeLabel')"
        :controls="panelId"
        :focus-on-click="false"
        data-testid="station-picker-mode"
        @update:model-value="setMode"
        @activate="onActivate"
      />
      <slot name="actions" />
    </div>

    <SavedPlaces @choose="onSavedChoose" />
    <!-- which station an entry took and how far it is, or that none is near enough; in the tree from the start, so that the text is announced -->
    <p class="text-sm text-toned empty:sr-only" role="status" aria-live="polite" data-testid="saved-places-result">
      {{ savedStatus }}
    </p>
    <p v-if="savedProblem" class="text-sm text-error" role="alert" data-testid="saved-places-problem">
      {{ savedProblem }}
    </p>

    <UseMyLocation v-if="locate" :resolving="resolving" :status="found" :problem="lookupProblem" @press="onLocate" @position="onLocated" />

    <!-- the one place of the choice, the search or the map, which the toggle controls -->
    <div :id="panelId" ref="panel" class="flex flex-col gap-3">
      <USelectMenu
        v-if="mode === 'list'"
        :id="selectId"
        ref="menu"
        v-model="selectedItems"
        v-model:open="open"
        v-model:search-term="searchTerm"
        :items="items"
        :ignore-filter="true"
        :reset-search-term-on-select="false"
        :multiple="multiple"
        :loading="loading"
        searchable
        :virtualize="!headed"
        color="primary"
        class="w-full"
        :class="{ 'needs-input': selected.length === 0 }"
        :placeholder="t('common.stationSearch')"
        :aria-describedby="selectedForLabel ? selectedLineId : undefined"
      >
        <!-- a list that could not be fetched is told so, not as "No matching data" (GH-4866): the stations are not missing, they are not there yet -->
        <template v-if="(error && !loading) || nameLookup.pending.value" #empty>
          {{ error && !loading ? loadErrorText : t('common.loading') }}
        </template>
        <template v-if="places" #content-bottom>
          <PlacesCredit v-if="placeItems.length" class="border-t border-default px-3 py-2" />
        </template>
      </USelectMenu>
      <div v-else data-print="hide">
        <ClientOnly>
          <div v-if="loading && !stations.length" class="flex items-center justify-center gap-3 py-8 text-gray-500 dark:text-gray-400">
            <UIcon name="i-ph-circle-notch" class="w-5 h-5 animate-spin text-primary-600 dark:text-primary-500" aria-hidden="true" />
            <span>{{ t('stationSelection.loading') }}</span>
          </div>
          <template v-else>
            <p v-if="!mapNotLoaded" class="flex items-center justify-center gap-2 mb-2 text-sm text-gray-500 dark:text-gray-400" data-testid="station-picker-map-hint">
              <UIcon name="i-ph-hand-pointing" class="w-4 h-4 shrink-0 text-primary-600 dark:text-primary-500" aria-hidden="true" />
              {{ mapHint }}
            </p>
            <MapStations
              :stations="stations"
              :selected-stations="selected"
              :multiple="multiple"
              :hold-center="holdMapCenter"
              @update:selected-stations="onMapSelected"
              @ready="onMapReady"
            />
          </template>
        </ClientOnly>
      </div>
    </div>

    <!-- the list could not be fetched: told, with a Retry where asking again may help (GH-4866) -->
    <div v-if="retryable && failureShown" ref="failedNotice" class="flex flex-wrap items-center justify-center gap-x-3 gap-y-2" data-testid="station-list-failed">
      <p v-if="!retrying" :key="failures" role="alert" class="text-sm text-error text-center" data-testid="station-list-failed-text">
        {{ loadErrorText }}
      </p>
      <RetryButton :busy="retrying" data-testid="station-list-retry" @retry="emit('retry')" />
    </div>
    <p v-else-if="error && !loading" class="text-sm text-error text-center">
      {{ loadErrorText }}
    </p>
    <p v-else-if="empty && !loading" class="text-sm text-gray-500 dark:text-gray-400 text-center">
      {{ t('stationSelection.noneFound') }}
    </p>

    <!-- several stations: the chips, in both modes, each to take one out -->
    <div v-if="multiple && selected.length > 0" data-testid="station-picker-chips">
      <div class="flex items-center justify-between mb-2">
        <h3 class="text-sm font-medium">
          {{ t('stationSelection.selectedStations') }}
        </h3>
        <UButton size="xs" color="neutral" variant="ghost" @click="clearAll">
          {{ t('stationSelection.clearAll') }}
        </UButton>
      </div>
      <ul class="flex flex-wrap gap-2">
        <li v-for="(station, index) in selected" :key="station.station_id">
          <UBadge
            as="button"
            type="button"
            variant="subtle"
            class="cursor-pointer"
            data-station-chip
            :aria-label="t('stationSelection.removeStation', { name: stationShortLabel(station) })"
            @click="removeStation(index)"
          >
            {{ stationShortLabel(station) }}
            <span class="ml-1" aria-hidden="true">×</span>
          </UBadge>
        </li>
      </ul>
    </div>
    <!-- one station: the search shows it, so it is told once more by one line only where there is no search: on the map -->
    <p v-else-if="!multiple && mode === 'map' && selected[0]" class="text-sm break-words" data-testid="station-picker-selected">
      <span class="font-medium">{{ t('stationSelection.selectedStation') }}</span>
      {{ stationShortLabel(selected[0]) }}
    </p>
    <!-- a visible label names the search's button "Station", no longer what it shows: the station is its description (GH-4151) -->
    <p v-else-if="selectedForLabel" :id="selectedLineId" class="sr-only" data-testid="station-picker-selected-description">
      {{ t('stationSelection.selectedStation') }} {{ stationShortLabel(selectedForLabel) }}
    </p>

    <!-- what a change of mode says to a screen reader -->
    <p class="sr-only" role="status" aria-live="polite" data-testid="station-picker-announcement">
      {{ announcement }}
    </p>
    <!-- how many results the text of the search has, with the places (GH-3791) -->
    <p v-if="places || nameQuery" class="sr-only" role="status" aria-live="polite" data-testid="station-picker-results">
      {{ searchAnnounced }}
    </p>
  </div>
</template>
