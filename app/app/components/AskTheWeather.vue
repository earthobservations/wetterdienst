<script setup lang="ts">
import type { LocationQuery } from 'vue-router'
import type { Station } from '#shared/types/api'
import type { PlaceMatch } from '#shared/utils/places'
import type { PlaceInLink } from '~/utils/place-link'
import type { SavedPlace } from '~/utils/saved-places'
import { DateTime } from 'luxon'
import SavedPlaces from '~/components/SavedPlaces.vue'
import SavePlace from '~/components/SavePlace.vue'
import UseMyLocation from '~/components/UseMyLocation.vue'
import { DEFAULT_PLACE, draftOfPlace, PLACE_NETWORK, placeOf, placeOfEntry, townPlace, townTooFar } from '~/composables/usePlace'
import { queryOfChoice, queryOfPress, queryWith, readChoices, readExplicit } from '~/utils/ask/chip'
import { chipIdOf, chipOf, CHIPS } from '~/utils/ask/registry'
import { distanceKm, formatDistance } from '~/utils/map-tool'
import { PLACE_QUERY_KEYS, placeOfQuery, queryOfPlace } from '~/utils/place-link'
import { PLACE_REACH_KM } from '~/utils/place-stations'
import { isOutage } from '~/utils/request-error'
import { originOf, pinnedPosition } from '~/utils/saved-places'
import { withinDeadline } from '~/utils/within-deadline'

// Ask the weather (GH-3518): the questions people bring to a weather service, as suggestions on the home page, each
// answered here from live data (components/AnswerPanel.vue) and leading into the tool that holds that data, filled in.
// All about one place, a DWD station, which the reader can change (the place button opens a search of stations, which lists the
// places they saved (GH-4618, GH-5325) and leads to managing them in `SavedPlaces`; the default one is where the page starts, where the link names none).
// Each question is one definition (utils/ask/chip.ts, the registry in utils/ask/registry.ts): nothing here is about one
// of them.
//
// The suggestions are buttons that are pressed or not (`aria-pressed`): one is open at a time, pressing it again
// closes it. The open one is in the link (`?ask=season`, with a question's choices, `&season=winter&ref=1961-1990` for the season question, `&measure=sun&day=2025-12-26` for the day
// question, and `&place=02564` for a station the reader chose or `&lat=47.7610&lon=11.5596&placeName=Bad Tölz&placeRegion=Bayern, Germany` for a town found by its name), so that an answer can be shared; a link without one
// opens none, and nothing is fetched until a question is asked. The focus stays on the button; the answer is announced
// by its live region.
const { t, locale } = useI18n()
const route = useRoute()
const router = useRouter()
const { place, setPlace } = usePlace()
const saved = useSavedPlaces()
const { questionText } = useQuestions()

const question = computed(() => chipIdOf(route.query.ask))
/** The values of every question's choices, as the link has them: a question's own where the link names none, or none that is one */
const choices = computed(() => {
  const now = DateTime.now()
  return Object.fromEntries(CHIPS.map(chip => [chip.id, readChoices(chip, route.query, now)]))
})

/** Only what the link names of the open question's choices: the data gives the rest (the season completed most recently that has enough of it) */
const explicit = computed(() => {
  const open = chipOf(question.value)
  return open ? readExplicit(open, route.query, DateTime.now()) : {}
})
/** The open question's choices as the panel settled them once its data came, for the button to say what the heading says */
const settled = ref<Record<string, string> | null>(null)
watch(question, () => {
  settled.value = null
})
function setChoice(param: string, value: string) {
  if (question.value)
    void router.replace({ query: queryOfChoice(route.query, question.value, param, value, explicit.value) }).catch(() => {})
}

/** The link's query with `changes` put over it; a value of null leaves its key out */
const queryWithChanges = (changes: Record<string, string | null>) => queryWith(route.query, changes)

const answer = ref<HTMLElement | null>(null)

// a question just opened is brought into view: on a phone its answer lies below the suggestions
watch(question, async (id) => {
  if (!id)
    return
  await nextTick()
  answer.value?.scrollIntoView({ block: 'nearest', behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' })
})

// A lookup that no answer came to (GH-4964: nobody answered, a 429 or a 5xx, or an answer that is not the API's) says nothing of whether the place is there, so it is
// told as what it is, with a Retry that repeats that lookup, and never as "not found" (an empty list or a 404, which keep their texts). A notice belongs to the action that
// failed: the next action (`claim`) takes it away, and the answer of an action that was overtaken sets none.
interface LookupOutage {
  /** What the Retry repeats: the same lookup, as a new action */
  again: () => Promise<unknown>
  /** Whether the answer of the place before is held back, as it is for a town with no station: the place the reader asked about is not known, and the one before is not it */
  holdsAnswer: boolean
  kind: 'link' | 'town' | 'position'
}
const outage = shallowRef<LookupOutage | null>(null)
const lastFailed = shallowRef<LookupOutage | null>(null)
// the ticket of the action the Retry made, and the latest ticket as a reactive value: a Retry that a later action has overtaken no longer holds its notice
const retryTicket = ref(0)
const currentTicket = ref(0)
// the notice stays while its Retry is under way, and keeps the focus the button holds
const { busy: retryBusy, retry: retryLookup } = useRetry(async () => {
  const failed = outage.value
  if (!failed)
    return
  lastFailed.value = failed
  const run = failed.again()
  // the action takes its ticket as it begins
  retryTicket.value = currentTicket.value
  await run
}, () => retryTicket.value === currentTicket.value)
// a Retry that a later action has overtaken is under way, but it is not what the notice shows
const retrying = computed(() => retryBusy.value && retryTicket.value === currentTicket.value)
const shownOutage = computed(() => outage.value ?? (retrying.value ? lastFailed.value : null))
// the place the reader asked about is not known, so nothing is answered, and no question is offered that would get no answer: the questions are named for the place before, which is not it
const answersHeld = computed(() => !!shownOutage.value?.holdsAnswer)
const outageNotice = useTemplateRef<HTMLElement>('outageNotice')
// the lookup is asked again when the connection returns (GH-4866), as the Retry would
useRetryWhenOnline(() => !!outage.value, retryLookup)

// While the place of a link is looked up (GH-4981) the questions, worded for the place before, are held too, and the answer's place says that it is being worked out.
// Only for a lookup that takes a moment: one answered at once would make them flash.
const LOOKUP_SHOWN_AFTER_MS = 300
const linkLooking = ref(false)
const slowLookup = ref(false)
let slowTimer: ReturnType<typeof setTimeout> | undefined
watch(linkLooking, (looking) => {
  clearTimeout(slowTimer)
  slowLookup.value = false
  // on the server no time passes for the reader: the page it renders holds nothing
  if (looking && import.meta.client) {
    slowTimer = setTimeout(() => {
      slowLookup.value = true
    }, LOOKUP_SHOWN_AFTER_MS)
  }
}, { flush: 'sync' })
onScopeDispose(() => clearTimeout(slowTimer))
const questionsHeld = computed(() => answersHeld.value || slowLookup.value)
function toggle(id: string) {
  // held questions are `aria-disabled`, not `disabled`, so that the focus stays on the one that has it: the press is refused here
  if (questionsHeld.value)
    return
  void router.replace({ query: queryOfPress(route.query, CHIPS, id, question.value) }).catch(() => {})
}

// What puts a place on the page is one action at a time (GH-4618): a link, a choice in the search or the list, the page's start at the default
// entry, "Use my location". Each takes the next ticket (`claim`) as it begins, and an answer whose ticket is no longer the latest is dropped
// whole: it sets no place (so it takes nothing out of the browser either) and no status, and the button names the place chosen last.
let latestPlace = 0
// a page that is left drops every answer it still awaits: none of them sets a place or writes an address, and the page looks again when it is opened
onBeforeUnmount(() => {
  latestPlace++
})
/** The place or town of the link, or the default entry at the page's start, is being looked up: no question is asked about the place before it, which is not its */
const townPending = ref(false)
/** The name of the default entry that the page starts at while its station is looked up: the button names it, not the place before */
const startingName = ref('')
function claim(): number {
  townPending.value = false
  linkLooking.value = false
  startingName.value = ''
  outage.value = null
  currentTicket.value = ++latestPlace
  return latestPlace
}
// what an answer writes into the address waits for a move of the reader's to end
const whenStill = useWhenStill()

const locating = ref(false)
let locateRequest = 0
// the places the reader chose, counted: a position the browser gives only after one does not take its place (GH-5166)
let readerChoices = 0

// A link that names a place (`?place=02564`) asks about that station: it is looked up once, by its id, and is the
// place of the visit (it writes nothing)
const placeFailed = ref(false)

// A shared answer link (`?ask=`) opens at the top of the page, on a phone far above its answer (GH-4870): once the answer is drawn the page goes there and the
// focus to its heading. Only for the question the page was opened with, and not where the reader has pressed, typed or scrolled in the meantime, or the
// browser has put them somewhere on the page already (a reload): a page is not moved under someone's hand.
let goToAnswer = !!question.value
const READER_MOVED = ['pointerdown', 'keydown', 'wheel', 'touchstart'] as const
function stayPut() {
  goToAnswer = false
  READER_MOVED.forEach(type => window.removeEventListener(type, stayPut, true))
}
onMounted(() => {
  if (goToAnswer)
    READER_MOVED.forEach(type => window.addEventListener(type, stayPut, { capture: true, passive: true }))
})
onBeforeUnmount(stayPut)
function onAnswerDrawn() {
  if (!goToAnswer)
    return
  stayPut()
  // a link whose station is not there is told above the questions, and the answer shown is another place's
  if (placeFailed.value)
    return
  const panel = answer.value
  // nor where the focus is on something already: a reader, or the page for them, has put it there
  const focused = document.activeElement
  if (!panel || window.scrollY > 0 || (focused && focused !== document.body))
    return
  panel.scrollIntoView({ block: 'start' })
  panel.querySelector<HTMLElement>('#answer-heading')?.focus({ preventScroll: true })
}

/** The ticket of the latest lookup of a link's place */
let linkTicket = 0
async function lookUpPlace(id: string) {
  const ticket = claim()
  linkTicket = ticket
  placeFailed.value = false
  // nothing is answered for the place before while the link's is looked up (GH-4981): it is not the one the link asks about
  townPending.value = true
  linkLooking.value = true
  try {
    // given up after a while (GH-5163), as the other two lookups of a station are: one that neither answers nor fails would hold the questions until a reload
    const response = await withinDeadline(signal => $fetch<{ stations: Station[] }>('/api/stations', { query: { ...PLACE_NETWORK, stations: id }, ...API_FETCH, signal }))
    if (ticket !== latestPlace)
      return
    const found = response.stations?.[0] ? placeOf(response.stations[0]) : null
    // a station the reader has saved is no unknown one where the list of the climate summary lacks it: it is answered as the saved entry is (GH-4881)
    const entry = found
      ? undefined
      : saved.places.value.find((place) => {
          const direct = placeOfEntry(place)
          return direct && !direct.town && direct.id === id
        })
    if (found) {
      setPlace(found)
    }
    else if (entry) {
      void answerLinkByEntry(entry)
    }
    else {
      placeFailed.value = true
    }
  }
  catch (error) {
    if (ticket !== latestPlace)
      return
    // no answer is no "not found": the link may well name a station, which the Retry asks about again
    if (isOutage(error))
      outage.value = { kind: 'link', holdsAnswer: true, again: () => lookUpPlace(id) }
    else
      placeFailed.value = true
  }
  finally {
    if (ticket === latestPlace)
      townPending.value = linkLooking.value = false
  }
}
// the look-up is the link's as much as the one by its id was: a link that goes takes it, and its notice, along
function answerLinkByEntry(entry: SavedPlace) {
  const lookedUp = applyAsTown(entry, false, 'link')
  linkTicket = latestPlace
  return lookedUp
}
watch(() => route.query.place, (id) => {
  // a station that the address comes to name (Back, Forward, a link) is the reader's later choice, the one shown as well (GH-5202)
  if (typeof id === 'string' && /^\w+$/.test(id))
    choseByHand()
  if (typeof id !== 'string' || !/^\w+$/.test(id) || id === place.value.id) {
    // the link no longer names the station that could not be looked up (it names none, or the place that is shown): its notice goes, and the answers of the place come back
    if (outage.value?.kind === 'link')
      outage.value = null
    // nor is its lookup under way waited for (the reader went back): its answer is dropped, and the answers of the place shown come back
    if (linkTicket === latestPlace && townPending.value)
      claim()
    return
  }
  return lookUpPlace(id)
}, { immediate: true })

/** The keys of the link that name a town, taken out where the place is a station or the reader's position */
const NO_TOWN = { lat: null, lon: null, placeName: null, placeRegion: null }

// A link that names a town (`?lat=&lon=&placeName=`, GH-3791) asks about it without asking the search of places again: the station nearest to it is looked up once
// (the stations request, ranked by the town's position) and the town is kept as the reader's place, with that station: the answers name it and how far it is.
const townProblem = ref(false)
/** The town that could not be given a station: said by name, so that the answer of the place before is not taken for its */
const townProblemName = ref('')
/** How many of the stations nearest to a town are asked for, to find the nearest one that still reports: twenty reach past a cluster of closed ones, and a town whose twenty nearest are all closed has none */
const TOWN_CANDIDATES = 20
/**
 * Looks up the station nearest to a town and makes the town the place with it: true; false where there is none; null where the answer is
 * stale (`ticket` is no longer the latest) and was dropped. `label` is the reader's name for it (a renamed entry), the town's own name is `town.name`.
 */
async function resolveTown(town: PlaceInLink, ticket: number, label?: string): Promise<boolean | null> {
  const response = await withinDeadline(signal => $fetch<{ stations: Station[] }>('/api/stations', {
    // the nearest stations, the nearest first: the nearest one may have stopped reporting, and the town's station is the nearest that still does
    query: { ...PLACE_NETWORK, latitude: town.latitude, longitude: town.longitude, rank: TOWN_CANDIDATES },
    ...API_FETCH,
    signal,
  }))
  if (ticket !== latestPlace)
    return null
  const found = townPlace(town, response.stations ?? [])
  if (!found)
    return false
  setPlace(label && label !== town.name ? { ...found, name: label, origin: town.name } : found)
  return true
}
/** The ticket of the latest lookup of a link's town */
let townTicket = 0
/** The keys of a town as one text, which the watcher below reads the address by */
const townKeys = (query: LocationQuery | Record<string, string>) => [query.lat, query.lon, query.placeName, query.placeRegion].join('\n')
/** The town this page is writing into the address: any other that the address comes to name is the reader's choice */
let townWritten: string | null = null
/** The link no longer asks for the town that could not be looked up, or is being looked up (the reader went back): its notice goes, its answer is dropped, and the answers of the place shown come back */
function leaveLinkTown() {
  if (outage.value?.kind === 'town')
    outage.value = null
  if (townTicket === latestPlace && townPending.value)
    claim()
}
async function lookUpLinkTown(named: PlaceInLink) {
  const ticket = claim()
  townTicket = ticket
  townProblem.value = false
  townProblemName.value = named.name
  townPending.value = true
  linkLooking.value = true
  try {
    const found = await resolveTown(named, ticket)
    if (found !== null)
      townProblem.value = !found
  }
  catch (error) {
    if (ticket === latestPlace) {
      if (isOutage(error))
        outage.value = { kind: 'town', holdsAnswer: true, again: () => lookUpLinkTown(named) }
      else
        townProblem.value = true
    }
  }
  finally {
    if (ticket === latestPlace)
      townPending.value = linkLooking.value = false
  }
}
watch(() => townKeys(route.query), (keys) => {
  const own = keys === townWritten
  townWritten = null
  const named = placeOfQuery(route.query)
  if (!named) {
    leaveLinkTown()
    return
  }
  // as for a station above: Back, Forward or a link to a town is the reader's later choice (GH-5202), the page's own write of the town chosen is none
  if (!own)
    choseByHand()
  const current = place.value
  // the town that is the place already is not looked up again (a renamed entry's own name is the link's)
  if (current.town && (current.origin ?? current.name) === named.name && Math.abs(current.latitude - named.latitude) < 0.00006 && Math.abs(current.longitude - named.longitude) < 0.00006) {
    leaveLinkTown()
    return
  }
  return lookUpLinkTown(named)
}, { immediate: true })

// "Here" (GH-3651): the reader's own position, given by "Use my location" and rounded to about 1 km, takes the DWD station
// nearest to it (the stations request, ranked by the position) as the place, for this visit only unless the reader ticked
// "remember". The address then names no other place; the position itself is in no address.
const { remember, position, checking, checkOnLoad } = useMyLocation()
// the stored position's station is this page's place as it loads: the permission is looked at before it is asked about
checkOnLoad()
// "Remember" is ticked after the press (GH-4011), when the place the position made is already in hand, for this visit:
// it is kept in the browser with the position, as it would have been had the box been ticked before
watch(remember, (on) => {
  if (on && place.value.fromPosition)
    setPlace(place.value)
})
const locatedText = ref('')
const locateProblem = ref('')
let choicesAtPress = 0
// "Forget my position" (GH-4014) takes back what the position made of the place (`useMyLocation`), and a lookup of the
// nearest station still on its way is dropped with it: its late answer would put the place back for the visit and the
// status would read as if the position were current. Synchronous, so that no answer lands between the forget and this.
watch(position, (now) => {
  if (now)
    return
  locateRequest++
  locating.value = false
  locatedText.value = ''
  locateProblem.value = ''
  if (outage.value?.kind === 'position')
    outage.value = null
}, { flush: 'sync' })
/** A place the reader chose: the lookup of the position that is out is over with it, its spinner as well, and a position the browser has yet to give is not used */
function choseByHand() {
  readerChoices++
  locateRequest++
  locating.value = false
}
/** The Retry is pressed: the reader asks for that lookup again, which is a choice. Not so the one that runs when the connection returns */
function onRetry() {
  choseByHand()
  void retryLookup()
}
function onLocate() {
  choicesAtPress = readerChoices
}
function onLocated(point: { latitude: number, longitude: number }) {
  if (readerChoices === choicesAtPress)
    void onPosition(point)
}
async function onPosition(point: { latitude: number, longitude: number }) {
  const mine = ++locateRequest
  const ticket = claim()
  locating.value = true
  locatedText.value = ''
  locateProblem.value = ''
  try {
    const response = await withinDeadline(signal => $fetch<{ stations: Station[] }>('/api/stations', {
      query: { ...PLACE_NETWORK, latitude: point.latitude, longitude: point.longitude, rank: 1 },
      ...API_FETCH,
      signal,
    }))
    if (mine !== locateRequest || ticket !== latestPlace)
      return
    const found = response.stations?.[0] ? placeOf(response.stations[0]) : null
    if (!found) {
      locateProblem.value = t('location.noneNear')
      return
    }
    setPlace({ ...found, fromPosition: true }, remember.value)
    placeFailed.value = false
    townProblem.value = false
    locatedText.value = t('location.here', { name: found.name, distance: formatDistance(distanceKm(point, found), locale.value) })
    void whenStill(() => {
      const { query } = router.currentRoute.value
      if (ticket === latestPlace && (query.place || PLACE_QUERY_KEYS.some(key => query[key])))
        void router.replace({ query: queryWith(query, { place: null, ...NO_TOWN }) }).catch(() => {})
    })
  }
  catch (error) {
    if (mine === locateRequest && ticket === latestPlace) {
      // the position is the reader's, and the place before stays the place: what failed is the lookup of the station, which the Retry asks for again
      if (isOutage(error))
        outage.value = { kind: 'position', holdsAnswer: false, again: () => onPosition(point) }
      else
        locateProblem.value = t('location.lookupFailed')
    }
  }
  finally {
    if (mine === locateRequest)
      locating.value = false
  }
}

// the place dialog: the search of stations (AppCommandPalette in its place mode). A place chosen is in the link too.
const placeOpen = ref(false)
// the page behind the open place dialog is held on iOS, and a finger in it moves nothing behind it (GH-3761)
const placeHold = useModalDialogHold(placeOpen)
const placeButton = ref<HTMLButtonElement | null>(null)
// a Retry that works takes its notice, and the focus in it, away: the focus goes on to the place, whose lookup it was
useFocusAfterRetry(() => !!shownOutage.value, outageNotice, placeButton)
function onPlace(chosen: { id: string }) {
  // the station the link names, which is not the place (its lookup is under way, or failed): the link's `place` does not change, so nothing else looks it up (GH-5011)
  const lookUpAgain = route.query.place === chosen.id && place.value.id !== chosen.id
  choseByHand()
  claim()
  placeOpen.value = false
  placeFailed.value = false
  townProblem.value = false
  void router.replace({ query: queryWithChanges({ place: chosen.id, ...NO_TOWN }) }).catch(() => {})
  if (lookUpAgain)
    void lookUpPlace(chosen.id)
}

/**
 * A town (found by its name, OpenStreetMap's search, GH-3791, or a saved one) is chosen: it becomes the place of the questions, with the station nearest to it,
 * and is in the link, by its own name (`town.name`; `label` is the reader's name for a saved one, which is shown and never put in a link). True where
 * the town is the place now.
 */
async function chooseTown(town: PlaceInLink, label?: string, again: () => Promise<unknown> = () => chooseTown(town, label)): Promise<boolean> {
  const ticket = claim()
  placeFailed.value = false
  townProblem.value = false
  townProblemName.value = town.name
  townPending.value = true
  let found: boolean | null
  try {
    found = await resolveTown(town, ticket, label)
  }
  catch (error) {
    if (ticket !== latestPlace)
      return false
    // no answer: the town is not said to have no station, and the link of the place before stays; the Retry chooses it again
    if (isOutage(error)) {
      townPending.value = false
      outage.value = { kind: 'town', holdsAnswer: true, again }
      return false
    }
    found = false
  }
  if (found === null || ticket !== latestPlace)
    return false
  townPending.value = false
  townProblem.value = !found
  if (found) {
    void whenStill(() => {
      // the reader may have chosen another place, or left, while it waited
      if (ticket !== latestPlace)
        return
      const written = queryOfPlace(town)
      // a write of what the address says already is no navigation and is not waited for
      townWritten = townKeys(written) === townKeys(router.currentRoute.value.query) ? null : townKeys(written)
      void router.replace({ query: queryWith(router.currentRoute.value.query, { place: null, ...NO_TOWN, ...written }) }).catch(() => {})
    })
  }
  return found
}
function onTown(match: PlaceMatch) {
  choseByHand()
  placeOpen.value = false
  return chooseTown({ name: match.name, region: match.region, latitude: Number(match.latitude.toFixed(4)), longitude: Number(match.longitude.toFixed(4)) })
}

// ---- the saved places (GH-4618) ----------------------------------------------------------------------------------

// "Manage" is in the place dialog, the panel on the page: it is asked for once the dialog is gone, which has given the focus back to the place button by then
const manager = useSavedPlacesManager()
let manageNext = false
const savedPanel = useTemplateRef('savedPanel')
// a dialog opened again before it had left has no "Manage" pending: its next close is that of its own choice
watch(placeOpen, (open) => {
  if (!open)
    return
  manageNext = false
  savedPanel.value?.clearStatus()
})
function onManage() {
  manageNext = true
  placeOpen.value = false
}
function afterPlaceDialog() {
  placeHold.afterLeave()
  if (!manageNext)
    return
  manageNext = false
  void manager.request()
}

/**
 * What of the place of the questions can be kept by the Save control (GH-4793): not the station of the reader's own position, which is no entry; not the app's own
 * default (Kiel-Holtenau), which is where the page starts and nobody chose (the very object, never a Kiel the reader searched for: that is a copy); and not a place
 * that is still being looked up, which the button already names but the questions are not about yet
 */
const saveDraft = computed(() => townPending.value || toRaw(place.value) === DEFAULT_PLACE ? null : draftOfPlace(place.value))

/**
 * An entry of the saved places is chosen: a station of DWD's observations is the place as it is; a town, or a station of another network,
 * has its position used for the station of DWD's observations nearest to it (the answers name it and how far it is, and say so where none
 * is within reach), looked up as a link's town is. The link names that one place by its own name, never the reader's rename, and nothing of the
 * list. True where the entry is the place now (`writeLink` false: the start of the page, which writes no link).
 */
async function applyEntry(entry: SavedPlace, writeLink = true): Promise<boolean> {
  const direct = placeOfEntry(entry)
  if (direct) {
    const ticket = claim()
    placeFailed.value = false
    townProblem.value = false
    setPlace(direct)
    if (writeLink)
      void router.replace({ query: queryWithChanges(direct.town ? { place: null, ...queryOfPlace({ ...direct, name: direct.origin ?? direct.name }) } : { place: direct.id, ...NO_TOWN }) }).catch(() => {})
    if (!direct.town)
      void checkSavedStation(entry, direct.id, ticket, writeLink)
    return true
  }
  placeOpen.value = false
  return applyAsTown(entry, writeLink)
}
/**
 * A saved entry does not say which data its station has, and one saved in another tool may be a station without the daily climate summary, which the questions read
 * (a precipitation gauge, a 10-minute station, GH-4881). The station is the place at once, as the list saved it; where the climate summary's list turns out not
 * to have it, the place is looked up by its position as a town is. A request that fails says nothing, and leaves the station.
 */
async function checkSavedStation(entry: SavedPlace, id: string, ticket: number, writeLink: boolean) {
  try {
    const response = await $fetch<{ stations: Station[] }>('/api/stations', { query: { ...PLACE_NETWORK, stations: id }, ...API_FETCH })
    if (response.stations?.length !== 0)
      return
  }
  catch {
    return
  }
  // unless the reader has moved on meanwhile, or left the page
  if (ticket === latestPlace && place.value.id === id && !place.value.town)
    await applyAsTown(entry, writeLink)
}
/** An entry whose place is the nearest station of the questions to its position */
async function applyAsTown(entry: SavedPlace, writeLink: boolean, asked: 'town' | 'link' = 'town'): Promise<boolean> {
  const town: PlaceInLink = { name: originOf(entry), region: entry.region, ...pinnedPosition(entry.latitude, entry.longitude) }
  const label = entry.name === town.name ? undefined : entry.name
  // the Retry of a lookup that failed makes the entry the default as well, as the choice that failed would have
  // the Retry asks for the town again, and not for the entry: a station that was found to lack the climate summary would be taken as the place once more
  if (writeLink) {
    return chooseTown(town, label, async () => {
      if (await applyAsTown(entry, true))
        saved.setDefault(entry.id)
    })
  }
  const ticket = claim()
  townProblemName.value = town.name
  startingName.value = entry.name
  townPending.value = true
  try {
    const found = await resolveTown(town, ticket, label)
    if (found === null)
      return false
    townProblem.value = !found
    return found
  }
  catch (error) {
    if (ticket === latestPlace) {
      if (isOutage(error))
        outage.value = { kind: asked, holdsAnswer: true, again: () => asked === 'link' ? answerLinkByEntry(entry) : applyAsTown(entry, false) }
      else
        townProblem.value = true
    }
    return false
  }
  finally {
    if (ticket === latestPlace) {
      townPending.value = false
      startingName.value = ''
    }
  }
}
/** An entry chosen in the place dialog: it is the default once it is the place, not before (a lookup that finds no station, or is overtaken, changes nothing of the list) */
async function onSavedChoose(entry: SavedPlace) {
  choseByHand()
  if (await applyEntry(entry))
    saved.setDefault(entry.id)
}

// The page starts at the default entry where the link names no place and nothing else has been chosen in the visit: an entry that
// needs a look-up of its station (a town saved in another tool) holds the questions back, as a link's town does. A station the page starts at is checked
// as a chosen one is (`checkSavedStation`), also where the link names it: a reload before the check was answered
if (import.meta.client && saved.defaultPlace.value && !placeOfQuery(route.query)) {
  const entry = saved.defaultPlace.value
  const direct = placeOfEntry(entry)
  const named = route.query.place
  if (!direct && !named && toRaw(place.value) === DEFAULT_PLACE) {
    void applyEntry(entry, false)
  }
  else if (direct && !direct.town && (!named || named === direct.id) && !place.value.town && !place.value.fromPosition && place.value.id === direct.id) {
    void checkSavedStation(entry, direct.id, latestPlace, named === direct.id)
  }
}

/** Where the place of the questions is a town: the station it is read at and how far it is, in a line (the answers say it too), and that none is near where none is */
const stationLine = computed(() => {
  const near = place.value.town?.station
  if (!near)
    return ''
  const args = { place: place.value.name, station: `${near.name} (${near.id})`, distance: formatDistance(near.distanceKm, locale.value), reach: PLACE_REACH_KM }
  return townTooFar(place.value) ? t('ask.far', args) : t('ask.stationUsed', args)
})
</script>

<template>
  <section class="ask" aria-labelledby="ask-title" data-testid="ask">
    <div class="ask-head">
      <h2 id="ask-title" class="home-heading">
        {{ t('ask.title') }}
      </h2>
      <p class="text-muted">
        {{ t('ask.lead') }}
      </p>
    </div>

    <div class="mt-5 flex flex-wrap items-center gap-x-3 gap-y-2">
      <span class="text-sm font-medium text-muted">{{ t('ask.placeLabel') }}</span>
      <button
        ref="placeButton"
        type="button"
        class="ask-place"
        aria-haspopup="dialog"
        data-testid="place-button"
        @click="placeOpen = true"
      >
        <UIcon name="i-ph-map-pin" class="size-4 shrink-0" aria-hidden="true" />
        <span class="truncate">{{ startingName || place.name }}</span>
        <span class="sr-only">– {{ t('ask.placeChange') }}</span>
        <UIcon name="i-ph-caret-down" class="size-4 shrink-0 text-muted" aria-hidden="true" />
      </button>
      <span v-if="place.town && place.region" class="text-sm text-muted" data-testid="place-region">{{ place.region }}</span>
      <SavePlace :draft="saveDraft" :name="place.name" />
      <span v-if="placeFailed" class="text-sm text-error" role="status">{{ t('ask.placeNotFound') }}</span>
      <span v-if="townProblem" class="text-sm text-error" role="status" data-testid="town-problem">{{ t('ask.townNoStation', { place: townProblemName }) }}</span>
    </div>

    <!-- a lookup that no answer came to (GH-4964): not told as a place that is not there; the notice stays while its Retry is under way and is mounted anew for each failure, so that a failure that follows is announced again -->
    <div v-if="shownOutage" ref="outageNotice" class="mt-2 flex flex-wrap items-center gap-x-3 gap-y-2" data-testid="place-outage">
      <p v-if="!retrying" role="alert" class="min-w-0 text-sm text-error" data-testid="place-outage-text">
        {{ t('ask.placeLookupFailed') }}
      </p>
      <RetryButton :busy="retrying" data-testid="place-outage-retry" @retry="onRetry" />
    </div>

    <!-- in the tree from the start, so that the station a town is read at, and how far it is, is announced when it is known -->
    <p class="text-sm text-muted empty:sr-only" :class="stationLine && !townPending ? 'mt-2' : ''" role="status" aria-live="polite" data-testid="place-station-line">
      {{ townPending ? '' : stationLine }}
    </p>

    <SavedPlaces ref="savedPanel" panel-only @closed="placeButton?.focus()" />

    <UseMyLocation class="mt-3" :resolving="locating" :status="locatedText" :problem="locateProblem" @press="onLocate" @position="onLocated" />

    <ul class="mt-4 flex flex-wrap gap-2" :aria-label="t('ask.questionsLabel')" data-testid="questions">
      <li v-for="entry in CHIPS" :key="entry.id" class="max-w-full">
        <button
          type="button"
          class="ask-chip"
          :aria-pressed="!questionsHeld && entry.id === question"
          :aria-disabled="questionsHeld ? 'true' : undefined"
          :data-testid="`question-${entry.id}`"
          @click="toggle(entry.id)"
        >
          <UIcon :name="entry.icon" class="size-5 shrink-0" aria-hidden="true" />
          <span class="min-w-0 text-start">{{ questionText(entry, entry.id === question && settled ? settled : choices[entry.id]!) }}</span>
        </button>
      </li>
    </ul>

    <div ref="answer" class="ask-answer">
      <!-- while the stored position is checked against the browser's permission (GH-4014), nothing is asked about the station it made -->
      <!-- a town that could not be given a station is no reason to answer for the place before: nothing is said of it until the reader picks -->
      <p v-if="slowLookup" role="status" class="flex items-center gap-2 text-muted" data-testid="ask-looking">
        <UIcon name="i-ph-circle-notch" class="size-5 shrink-0 animate-spin text-primary" aria-hidden="true" />
        {{ t('ask.working') }}
      </p>
      <AnswerPanel v-else-if="question && !checking && !townPending && !townProblem && !answersHeld" :question="question" :choices="choices[question]!" :explicit="explicit" @update:choice="setChoice" @effective="settled = $event" @drawn="onAnswerDrawn" />
      <p v-else-if="!question && !questionsHeld" class="ask-idle" data-testid="ask-idle">
        <UIcon name="i-ph-cursor-click" class="size-5 shrink-0" aria-hidden="true" />
        {{ t('ask.idle') }}
      </p>
    </div>

    <!-- the search of places, in the same dialog as the header's search -->
    <UModal
      v-model:open="placeOpen"
      :title="t('ask.placeDialogTitle')"
      :description="t('ask.placeHint')"
      :close="false"
      :ui="{ content: 'app-vv-dialog sm:max-w-2xl sm:top-[12vh] sm:translate-y-0 max-h-[min(36rem,calc(100dvh-2rem))] sm:max-h-[min(36rem,calc(100dvh-16vh))]', header: 'sr-only', body: 'p-0 sm:p-0 flex flex-col min-h-0' }"
      @after:leave="afterPlaceDialog"
    >
      <template #body>
        <AppCommandPalette mode="place" @place="onPlace" @town="onTown" @saved="onSavedChoose" @manage="onManage" @done="placeOpen = false" />
      </template>
    </UModal>
  </section>
</template>

<style>
.ask-head {
  max-width: 54rem;
}
/* the place: a field-like button, the edge of a control (3:1) */
.ask-place {
  display: inline-flex;
  min-height: 2.75rem;
  max-width: 100%;
  align-items: center;
  gap: 0.5rem;
  padding: 0.375rem 0.875rem;
  border-radius: 999px;
  border: 1px solid var(--ui-border-accented);
  background: var(--ui-bg);
  font-weight: 700;
  color: var(--ui-text-highlighted);
  transition: border-color 150ms;
}
.ask-place:hover {
  border-color: var(--ui-primary);
}
/* a suggestion: a pill with the question in it; pressed, it is the colour of action */
.ask-chip {
  display: inline-flex;
  min-height: 2.75rem;
  max-width: 100%;
  align-items: center;
  gap: 0.5rem;
  padding: 0.5rem 1rem;
  border-radius: 1.375rem;
  border: 1px solid var(--ui-border-accented);
  background: var(--ui-bg);
  font-weight: 600;
  line-height: 1.3;
  color: var(--ui-text-toned);
  transition: border-color 150ms, background-color 150ms, color 150ms;
}
.ask-chip:hover:not([aria-disabled="true"]) {
  border-color: var(--ui-primary);
  color: var(--ui-text-highlighted);
}
/* while the place the reader asked about is looked up, or could not be: nothing can be asked until it is, or another is chosen */
.ask-chip[aria-disabled="true"] {
  opacity: 0.55;
  cursor: not-allowed;
}
.ask-chip[aria-pressed="true"] {
  border-color: var(--ui-primary);
  background: var(--ui-primary);
  color: var(--ui-text-inverted);
}
.ask-chip[aria-pressed="true"]:hover {
  color: var(--ui-text-inverted);
}
@media (forced-colors: active) {
  .ask-chip[aria-pressed="true"] {
    border-color: Highlight;
    background: Highlight;
    color: HighlightText;
    forced-color-adjust: none;
  }
}
.ask-answer {
  margin-top: 1.25rem;
}
.ask-answer > .answer {
  padding: 1.25rem;
  border-radius: 1.25rem;
  border: 1px solid var(--ui-border);
  background: var(--ui-bg);
  box-shadow: 0 1px 2px rgb(11 26 51 / 0.04), 0 8px 24px -16px rgb(11 26 51 / 0.2);
}
@media (min-width: 40rem) {
  .ask-answer > .answer {
    padding: 1.75rem;
  }
}
.dark .ask-answer > .answer {
  box-shadow: none;
}
.ask-idle {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  color: var(--ui-text-muted);
}
</style>
