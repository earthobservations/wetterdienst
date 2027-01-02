<script setup lang="ts">
import type { PlaceMatch } from '#shared/utils/places'
import type { NamedStation } from '~/composables/useStationNameSearch'
import type { DataRequest } from '~/utils/data-request'
import type { KostraQuantity, KostraVersion } from '~/utils/kostra'
import type { Point } from '~/utils/map-tool'
import { defineAsyncComponent } from 'vue'
import KostraChart from '~/components/KostraChart.vue'
import KostraTable from '~/components/KostraTable.vue'
import MapNotLoaded from '~/components/MapNotLoaded.vue'
import PlaceField from '~/components/PlaceField.vue'
import ProviderCredit from '~/components/ProviderCredit.vue'
import SavePlace from '~/components/SavePlace.vue'
import SegmentedControl from '~/components/SegmentedControl.vue'
import ToolExamples from '~/components/ToolExamples.vue'
import ToolPlaceholder from '~/components/ToolPlaceholder.vue'
import UseMyLocation from '~/components/UseMyLocation.vue'
import { KOSTRA_CURRENT_VERSION, KOSTRA_UNITS, KOSTRA_VERSIONS, kostraQuery, linkPoint, linkVersion, pointText, queryOfPoint, queryOfVersion } from '~/utils/kostra'
import { draftOfTown } from '~/utils/saved-places'
import { TOUR_FETCH_SCOPE } from '~/utils/tour-scope'

// The Heavy-rainfall tool (GH-4500): DWD's design rainfall (KOSTRA-DWD) of a point in Germany, the rain of a duration that comes
// back every N years, which drains and retention basins are sized with. The point is chosen by a place's name or the name of a DWD precipitation
// station (`PlaceField` with its `stations` group, GH-4663: the stations answer where the search of places does not), "Use my
// location" (`UseMyLocation`, rounded to about 1 km in the browser) or a click on the small map. A searched or clicked point is kept in the link
// (`?lat=&lon=`), so that the page can be shared: a link, the back button and those two ways of choosing go through it. The position is the
// exception: it is kept in the memory of the page and never in the link (`ownPoint`), and the link has it only from the Share control of the page (GH-4786).
//
// What the page shows is the table of the cell of DWD's grid that holds the point: the durations (5 minutes to 7 days) by 9 return periods
// (1 to 100 years), as the depth in mm or the intensity in l/(s·ha) with DWD's uncertainty of each value, one depth-duration curve for each
// return period, and the cell outlined on the map. The values are DWD's estimates for the cell, not measurements at the point.
// A point outside DWD's grid (outside Germany and a border of about 10 km, or in the sea) is told in words, not as a failure.
//
// The version of KOSTRA-DWD (GH-4593) is chosen with a switch and kept in the link (`?version=2010R`; the current one, 2020, is the link's
// default and is left out): 2020 has 22 durations, the depth, the intensity and the uncertainty; its predecessor 2010R has 18 durations, on a
// coarser grid, the depth, an intensity the backend derives from it, and no uncertainty, which the page says in words. One version is shown
// at a time.

// The tour's own copy of the tool (GH-5035): it starts from the example in place of the address, writes no address, and asks for its lists under keys of its
// own, so that the reader's tool beside it keeps what it holds
const props = defineProps<{
  /** The query of the example the tour shows, as a shared link has it */
  example?: Record<string, string>
  /** What the lists of this copy are asked for under */
  fetchScope?: string
}>()
const emit = defineEmits<{
  /** Whether there is a result where the empty area was */
  selection: [chosen: boolean]
  /** The reader presses "Show me how" */
  tour: []
}>()
provide(TOUR_FETCH_SCOPE, props.fetchScope)

const { t } = useI18n()
const route = useRoute()
const router = useRouter()

// the address, or for the tour's copy a query of its own that starts from the example
const ownQuery = shallowRef<Record<string, any>>(props.example ?? {})
const query = computed<Record<string, any>>(() => props.example ? ownQuery.value : route.query)
function replaceQuery(next: Record<string, any>) {
  if (props.example)
    ownQuery.value = next
  else
    void router.replace({ query: next }).catch(() => {})
}

// the map's code, Leaflet with it, is loaded apart from the page: the panel is there before the map is
const StationMap = defineAsyncComponent({
  loader: () => import('~/components/StationMap.vue'),
  errorComponent: MapNotLoaded,
})

// ---- the point -----------------------------------------------------------------------------------------------------

/**
 * The point of the link (`?lat=&lon=`), which holds a point the reader searched for or clicked on the map, so that the page can be shared
 */
const linked = computed(() => linkPoint(query.value))
/**
 * The position from "Use my location": kept in the memory of this page only and never written to the link (the reader's own place is not put into an
 * address that is copied, bookmarked and kept in a history; a link to it is made by Share, on the reader's press). A reload is without it.
 */
const ownPoint = ref<Point | null>(null)
/** The point the page is about: the link's where it has one, else the position's */
const point = computed(() => linked.value ?? ownPoint.value)

/** The version of the link (`?version=`), the current one where the link names none */
const version = computed<KostraVersion>({
  get: () => linkVersion(query.value),
  set: (next) => {
    const { version: _version, ...rest } = query.value
    replaceQuery({ ...rest, ...queryOfVersion(next) })
  },
})
const versionOptions = computed(() => KOSTRA_VERSIONS.map(value => ({
  value,
  label: `${value} (${value === KOSTRA_CURRENT_VERSION ? t('kostra.versionCurrent') : t('kostra.versionOlder')})`,
})))

/** How the point was chosen, for what the panel says of it: a link says nothing, a place or a station has its name, the map and the position are told as that */
type Source = 'link' | 'place' | 'station' | 'map' | 'position'
const source = ref<Source>('link')
const placeName = ref('')
/** The place and the station that were chosen, as the search gave them: what the Save control keeps (GH-4793) */
const placeFound = ref<PlaceMatch | null>(null)
const stationFound = ref<NamedStation | null>(null)
/** The DWD station that was chosen, for what the panel says of the point: its name and number */
const stationChosen = ref<{ name: string, id: string } | null>(null)
const positionStatus = ref('')

/** Where the map is to move to, once for each `count` (a place, the position, the point of a link: not a click on the map, which is where the reader looks) */
const goTo = ref<{ latitude: number, longitude: number, count: number, zoom: number } | null>(null)
let moves = 0
/** The zoom of the map's view, from its own events: a click far out also brings the cell into view */
const mapZoom = ref(0)
const VIEW_ZOOM = 11
const CLICK_ZOOM = 9

function moveTo(at: Point, zoom = VIEW_ZOOM) {
  goTo.value = { latitude: at.latitude, longitude: at.longitude, count: ++moves, zoom }
}

// the points the reader chose some other way, counted: a position the browser gives only after one does not take its place (GH-5200)
let readerChoices = 0
let choicesAtPress = 0
/** The point this page is writing into the link and has not seen there yet: any other that the link comes to have is a choice from outside */
let onItsWay: Point | null = null

/** The point of the link that `setPoint` wrote last, as the link holds it: a point of the link that is another one was not chosen here */
let chosenAt: Point | null = null

function setPoint(at: Point, from: Source) {
  source.value = from
  const written = queryOfPoint(at)
  chosenAt = { latitude: Number(written.lat), longitude: Number(written.lon) }
  if (from !== 'position')
    positionStatus.value = ''
  if (from !== 'place') {
    placeName.value = ''
    placeFound.value = null
  }
  if (from !== 'station') {
    stationChosen.value = null
    stationFound.value = null
  }
  const same = linked.value?.latitude === chosenAt.latitude && linked.value.longitude === chosenAt.longitude
  onItsWay = from === 'position' || same ? null : chosenAt
  // replaced, not pushed: each point is not a page of the history, and the link always holds the one in view
  if (from === 'position') {
    // the position is in this page's memory and out of the link: a point the link held before is taken out of it
    ownPoint.value = at
    const { lat: _lat, lon: _lon, ...rest } = query.value
    replaceQuery(rest)
    return
  }
  // the position, if there is one, goes when the link has the new point (`watch(linked)`), not before: until then the page is about the position, and
  // not for a moment about nothing
  replaceQuery({ ...query.value, ...queryOfPoint(at) })
}

/** "Forget my position" in the "Stored" control: where the point is the position, the page forgets it too, so that no marker, table or link of it is left */
function onForgotten() {
  if (source.value !== 'position')
    return
  ownPoint.value = null
  source.value = 'link'
  positionStatus.value = ''
}

// a link that comes to the page while it holds a position (the back button, a link opened in the page) is the point now, and the position is gone
watch(linked, (now, before) => {
  const written = onItsWay
  onItsWay = null
  if (!now)
    return
  // a link that brings another point, which this page did not write, is a choice (GH-5200); one that keeps it (the version's) is none
  if ([before, written].every(known => !known || now.latitude !== known.latitude || now.longitude !== known.longitude)) {
    readerChoices++
    // and the map goes to it, as it does for a link the page opens on (an example pressed is such a link, GH-4789)
    moveTo(now)
  }
  ownPoint.value = null
  if (source.value === 'position') {
    source.value = 'link'
    positionStatus.value = ''
  }
  // a point that is not the one this page wrote for the place, the station or the click (a link opened in the page) is a point of the link: it has no name, and the
  // panel and the Save control do not keep naming what was chosen before it (GH-4793)
  const wrote = chosenAt
  if (source.value !== 'link' && wrote && (now.latitude !== wrote.latitude || now.longitude !== wrote.longitude)) {
    source.value = 'link'
    placeName.value = ''
    placeFound.value = null
    stationChosen.value = null
    stationFound.value = null
  }
})

function onPlace(place: PlaceMatch) {
  readerChoices++
  const at = { latitude: place.latitude, longitude: place.longitude }
  setPoint(at, 'place')
  placeName.value = [place.name, place.region].filter(Boolean).join(', ')
  placeFound.value = place
  moveTo(at)
}
function onStation(station: NamedStation) {
  readerChoices++
  const at = { latitude: station.latitude, longitude: station.longitude }
  setPoint(at, 'station')
  stationChosen.value = { name: [station.name ?? station.station_id, station.region].filter(Boolean).join(', '), id: station.station_id }
  stationFound.value = station
  moveTo(at)
}
function onLocate() {
  choicesAtPress = readerChoices
}
function onPosition(at: Point) {
  if (readerChoices !== choicesAtPress)
    return
  setPoint(at, 'position')
  positionStatus.value = t('kostra.positionUsed')
  moveTo(at)
}
function onPick(at: Point) {
  readerChoices++
  setPoint(at, 'map')
  // a cell is 5 km: at the zoom of a country it is a dot, so the map comes in to where it is seen; nearer in it stays where it is
  if (mapZoom.value < CLICK_ZOOM - 1)
    moveTo(at, CLICK_ZOOM)
}

// a link opens on its point
if (point.value)
  moveTo(point.value)

// ---- the answer ----------------------------------------------------------------------------------------------------

const kostra = useKostra(point, version)

// ---- the link to the point, on a press --------------------------------------------------------------------------------

// The Share control of the page (GH-4786) copies the address with the point: the position of "Use my location" is written into a link on the reader's press
// of Share alone, never into the address that is bookmarked and kept in a history, and the control says so where the point is the reader's own position
// (not the tour's copy, whose addition would take the place of the reader's)
if (!props.example) {
  provideShareAddition({
    query: () => point.value ? queryOfPoint(point.value) : {},
    ownPosition: () => linked.value === null && ownPoint.value !== null,
  })
}
// "Get this data" (GH-4801): where there is a table, the request it is the answer to
const dataRequest = computed<DataRequest | null>(() => point.value && kostra.status.value === 'success' ? { operation: 'kostra', query: kostraQuery(point.value, version.value) } : null)
const table = computed(() => kostra.table.value)

/**
 * What the Save control keeps (GH-4793): the place or the station that named the point, as a place. A point that was clicked on the map, one that a link
 * brought and the reader's own position have no name of their own, and the position is never an entry: nothing is offered for them.
 */
const saveDraft = computed(() => {
  if (source.value === 'place' && placeFound.value)
    return draftOfTown(placeFound.value)
  // a precipitation station (`daily/more_precip`) need not have the climate summary that Ask the weather reads, so it is kept as a place by its position, never
  // as a station of the network: the other tools then find the nearest station of their own
  if (source.value === 'station' && stationFound.value)
    return draftOfTown({ name: stationFound.value.name ?? stationFound.value.station_id, region: stationFound.value.region ?? null, latitude: stationFound.value.latitude, longitude: stationFound.value.longitude })
  return null
})
const corners = computed(() => table.value?.cell.corners ?? null)
const status = computed(() => kostra.status.value)

const chosenQuantity = ref<KostraQuantity>('depth')
/** The quantity shown: the one chosen, unless the version has no intensity (2010R gives the depth alone) */
const quantity = computed<KostraQuantity>({
  get: () => table.value && !table.value.hasIntensity ? 'depth' : chosenQuantity.value,
  set: (next) => { chosenQuantity.value = next },
})
const quantityOptions = computed(() => [
  { value: 'depth' as const, label: `${t('kostra.quantity.depth')} (${KOSTRA_UNITS.depth})` },
  { value: 'intensity' as const, label: `${t('kostra.quantity.intensity')} (${KOSTRA_UNITS.intensity})` },
])

const resultId = useId()
const noteId = useId()
const cellCentre = computed(() => table.value
  ? `${table.value.cell.latitude.toFixed(4)}, ${table.value.cell.longitude.toFixed(4)}`
  : '')

/** What the panel says of the point */
const pointSummary = computed(() => {
  if (!point.value)
    return ''
  const coordinates = pointText(point.value)
  switch (source.value) {
    case 'place': return `${placeName.value} (${coordinates})`
    case 'station': return stationChosen.value ? t('kostra.pointStation', { name: stationChosen.value.name, id: stationChosen.value.id, point: coordinates }) : coordinates
    case 'position': return t('kostra.pointPosition', { point: coordinates })
    case 'map': return t('kostra.pointMap', { point: coordinates })
    default: return coordinates
  }
})

watch(() => point.value !== null, chosen => emit('selection', chosen), { immediate: true })

// what the tour waits for, and what it does (GH-5035)
const tableArea = ref<HTMLElement | null>(null)
defineExpose({
  tourStatus: computed(() => ({
    ready: status.value === 'success',
    failure: status.value === 'error'
      ? [t('kostra.failed'), kostra.detail.value].filter(Boolean).join(' ')
      : status.value === 'outside' ? t('kostra.outside') : null,
  })),
  showLongestReturn: () => {
    const box = tableArea.value?.querySelector('.kostra-table-scroll')
    if (!box)
      return
    box.scrollLeft = box.scrollWidth
    // and the row of 60 minutes is brought under the heads, where the box has been scrolled away from it or is too low for it (GH-4870)
    const row = box.querySelector('tr[data-minutes="60"]')
    const head = box.querySelector('thead')
    if (row && head)
      box.scrollTop += row.getBoundingClientRect().top - head.getBoundingClientRect().bottom
  },
  tourRetry: () => {
    if (status.value !== 'pending' && status.value !== 'error')
      return false
    void kostra.retry()
    return true
  },
})
</script>

<template>
  <div class="page-body">
    <ToolExamples v-if="!example && !point" tool="kostra" />
    <div class="kostra-tool">
      <!-- the point: its name, "Use my location", and what is told of it; beside the map on a wide screen, over it on a phone -->
      <section class="kostra-card kostra-panel" aria-labelledby="kostra-point-title" data-testid="kostra-panel">
        <h2 id="kostra-point-title" class="kostra-card-title">
          <UIcon name="i-ph-map-pin" class="kostra-card-icon" />
          {{ t('kostra.pointTitle') }}
        </h2>
        <PlaceField :label="t('kostra.placeLabel')" stations @pick="onPlace" @pick-station="onStation" />
        <UseMyLocation use="kostra" :status="positionStatus" @press="onLocate" @position="onPosition" @forgotten="onForgotten" />
        <p class="kostra-note" data-testid="kostra-map-hint">
          {{ t('kostra.mapHint') }}
        </p>
        <!-- the version of the statistics: the current one, or the previous (GH-4593); in the link, so that a shared point has its version -->
        <SegmentedControl v-model="version" :options="versionOptions" :label="t('kostra.versionSwitch')" :controls="resultId" data-testid="kostra-version" />
        <p v-if="point" class="kostra-point" role="status" data-testid="kostra-point">
          <span class="font-semibold">{{ t('kostra.pointLabel') }}{{ t('common.colon') }}</span> {{ pointSummary }}
        </p>
        <SavePlace v-if="point" :draft="saveDraft" class="self-start" />
        <!-- the request of the table on screen (GH-4801): its point and version, which the table is the answer to -->
        <GetDataButton v-if="dataRequest" :request="dataRequest" size="sm" class="self-start" />
      </section>

      <div class="kostra-map-stage" data-testid="kostra-stage-map">
        <ClientOnly>
          <StationMap
            :stations="[]"
            :selected="null"
            :place="null"
            :label="t('kostra.mapLabel')"
            no-fullscreen
            :position="point"
            :position-label="t('kostra.pointMarker')"
            :box="corners"
            :go-to="goTo"
            @pick="onPick"
            @view="mapZoom = $event.zoom"
          />
        </ClientOnly>
      </div>
    </div>

    <!-- the answer: told as it comes, in the tree from the start so that a screen reader hears it arrive -->
    <section :id="resultId" ref="tableArea" class="kostra-result" aria-labelledby="kostra-result-title" :aria-busy="status === 'pending'" data-testid="kostra-result" :data-example-result="status === 'idle' ? undefined : ''">
      <h2 id="kostra-result-title" class="sr-only">
        {{ t('kostra.resultTitle') }}
      </h2>

      <ToolPlaceholder v-if="status === 'idle'" tool="kostra">
        <TourStartButton v-if="!example" place="empty" @press="emit('tour')" />
      </ToolPlaceholder>

      <p v-else-if="status === 'pending'" class="kostra-notice" role="status" data-testid="kostra-loading">
        <UIcon name="i-ph-circle-notch" class="size-5 shrink-0 motion-safe:animate-spin" />
        {{ t('kostra.loading') }}
      </p>

      <!-- a point outside DWD's grid is a fact about the place, told in words and not as a failure -->
      <div v-else-if="status === 'outside'" class="kostra-notice" role="status" data-testid="kostra-outside">
        <UIcon name="i-ph-map-pin-line" class="size-5 shrink-0" />
        <p>{{ t('kostra.outside') }}</p>
      </div>

      <div v-else-if="status === 'error'" class="flex flex-col items-start gap-2" data-testid="kostra-failed">
        <p class="kostra-notice kostra-failure" role="alert">
          <UIcon name="i-ph-warning" class="size-5 shrink-0" />
          <span>{{ t('kostra.failed') }} <span v-if="kostra.detail.value" class="block text-sm" data-testid="kostra-failed-detail">{{ kostra.detail.value }}</span></span>
        </p>
        <UButton :label="t('common.retry')" icon="i-ph-arrow-clockwise" size="sm" color="neutral" variant="outline" data-testid="kostra-retry" @click="kostra.retry()" />
      </div>

      <template v-else-if="table">
        <div class="kostra-head">
          <div>
            <h3 class="kostra-result-title">
              {{ t('kostra.resultHeading') }}
            </h3>
            <p class="kostra-note" data-testid="kostra-cell">
              <span class="font-medium" data-testid="kostra-edition">{{ table.edition }}</span>{{ ' · ' }}{{ t('kostra.cell', { cell: table.cell.indexRc, centre: cellCentre }) }}
            </p>
          </div>
          <SegmentedControl v-if="table.hasIntensity" v-model="quantity" :options="quantityOptions" :label="t('kostra.quantitySwitch')" :controls="resultId" />
        </div>

        <p :id="noteId" class="kostra-estimate" data-testid="kostra-estimate">
          <UIcon name="i-ph-info" class="size-4 shrink-0 mt-0.5" aria-hidden="true" />
          <span>{{ t('kostra.estimateNote') }}</span>
        </p>

        <KostraChart :table="table" :quantity="quantity" :described-by="noteId" />

        <KostraTable :table="table" :quantity="quantity" />

        <p v-if="!table.hasUncertainty" class="kostra-note" data-testid="kostra-no-uncertainty-note">
          {{ t('kostra.noUncertaintyNote', { edition: table.edition }) }}
        </p>
        <p v-if="table.hasUncertainty" class="kostra-note" data-testid="kostra-uncertainty-note">
          {{ t('kostra.uncertaintyNote') }}
        </p>

        <ProviderCredit provider="dwd" fallback="Deutscher Wetterdienst" :terms="table.credit" data-testid="kostra-credit" />
      </template>
    </section>
  </div>
</template>

<style>
/* The layout of the tool: the point's panel and the map side by side from 72 rem (the radar's breakpoint), one column below it; the
   answer under both, the width of the page. */
.kostra-tool {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 1rem;
  align-items: stretch;
}
@media (min-width: 72rem) {
  .kostra-tool {
    grid-template-columns: minmax(20rem, 26rem) minmax(0, 1fr);
    gap: 2rem;
  }
}
.kostra-map-stage {
  position: relative;
  isolation: isolate;
  min-width: 0;
  height: clamp(16rem, 46dvh, 22rem);
}
@media (min-width: 72rem) {
  .kostra-map-stage {
    height: auto;
    min-height: 22rem;
  }
}
/* the narrow layout runs edge to edge: the map has the window's width */
@media screen and (width < 40rem) {
  .kostra-map-stage {
    margin-inline: calc(-1 * var(--bleed-start)) calc(-1 * var(--bleed-end));
    /* a grid item with a negative margin is not stretched by it: the width is said */
    width: calc(100% + var(--bleed-start) + var(--bleed-end));
  }
}
.kostra-card {
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: 0.75rem;
  padding: 0.875rem;
  border: 1px solid var(--ui-border);
  border-radius: calc(var(--ui-radius) * 2.5);
  background: var(--ui-bg);
}
.kostra-card-title {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  font-size: 1rem;
  font-weight: 700;
  color: var(--ui-text-highlighted);
}
.kostra-card-icon {
  width: 1.25rem;
  height: 1.25rem;
  color: var(--ui-text-toned);
}
.kostra-note {
  font-size: 0.875rem;
  color: var(--ui-text-muted);
}
.kostra-point {
  font-size: 0.875rem;
  color: var(--ui-text);
  overflow-wrap: anywhere;
}
@media screen and (width < 40rem) {
  .kostra-card {
    margin-inline: -1rem;
    padding-inline: 1rem;
    border-radius: 0;
    border-inline-width: 0;
  }
}
.kostra-result {
  display: flex;
  flex-direction: column;
  gap: 1rem;
  margin-top: 1.5rem;
  min-width: 0;
}
.kostra-head {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  justify-content: space-between;
  gap: 0.75rem 1.5rem;
}
.kostra-result-title {
  font-size: 1.125rem;
  font-weight: 700;
  color: var(--ui-text-highlighted);
}
.kostra-estimate {
  display: flex;
  align-items: flex-start;
  gap: 0.5rem;
  padding: 0.625rem 0.75rem;
  border: 1px solid var(--ui-border);
  border-radius: calc(var(--ui-radius) * 1.5);
  background: var(--ui-bg-muted, var(--ui-bg));
  font-size: 0.875rem;
  color: var(--ui-text);
}
.kostra-notice {
  display: flex;
  align-items: flex-start;
  gap: 0.5rem;
  padding: 0.875rem;
  border: 1px solid var(--ui-border);
  border-radius: calc(var(--ui-radius) * 2);
  font-size: 0.9375rem;
  color: var(--ui-text);
}
.kostra-failure {
  color: var(--ui-text-toned);
}
</style>
