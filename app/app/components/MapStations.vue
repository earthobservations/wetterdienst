<script setup lang="ts">
import { useResizeObserver } from '@vueuse/core'
import * as L from 'leaflet'
import markerIcon2x from 'leaflet/dist/images/marker-icon-2x.png'
import markerIcon from 'leaflet/dist/images/marker-icon.png'
import markerShadow from 'leaflet/dist/images/marker-shadow.png'
import { computed, onBeforeUnmount, ref, useTemplateRef, watch } from 'vue'
import { GROUPING } from '~/utils/map-cluster'
import { OSM_ATTRIBUTION, OSM_TILES } from '~/utils/map-tiles'
import { nameZoomButtons } from '~/utils/map-zoom-names'

const props = defineProps<{
  stations: any[]
  selectedStations: any[]
  multiple?: boolean
  /** A list that changes under the reader, filtered by what they type, leaves the map where it is (GH-5367) */
  holdCenter?: boolean
}>()
// `ready` once the map is there with its markers: the picker, which moves the focus into the map that a switch
// to it asked for, waits for it
const emit = defineEmits(['update:selectedStations', 'ready'])

// <LMap use-global-leaflet> and useLMarkerCluster() (from @nuxtjs/leaflet) both
// read `window.L` directly rather than importing leaflet themselves. Setting it
// here -- inside this already-lazy-loaded component -- rather than in a global
// plugin keeps leaflet code-split into this chunk instead of bundled into every
// page's initial load.
if (import.meta.client && !window.L)
  window.L = L

// The marker images are the ones Leaflet ships, imported through the bundler so the app serves them
// itself: no marker is requested from a third party. The selected marker is the same image tinted
// green by CSS (`.wd-marker-selected`, below) and drawn larger, so it is told apart without colour too.
const defaultIcon = L.icon({
  iconUrl: markerIcon,
  iconRetinaUrl: markerIcon2x,
  shadowUrl: markerShadow,
  iconSize: [25, 41],
  iconAnchor: [12, 41],
  popupAnchor: [1, -34],
  shadowSize: [41, 41],
})
const selectedIcon = L.icon({
  // the 2x image: at 33x54 the 1x one would be stretched and blurred
  iconUrl: markerIcon2x,
  iconRetinaUrl: markerIcon2x,
  shadowUrl: markerShadow,
  iconSize: [33, 54],
  iconAnchor: [16, 54],
  popupAnchor: [1, -45],
  shadowSize: [54, 54],
  className: 'wd-marker-selected',
})

/** The zoom from which every station of the picker is its own marker: the map tool's (GROUPING), so that the two separate at the same zoom */
const PICKER_SEPARATE_FROM = GROUPING.separateFrom
/** The radius of a group of the picker at a zoom, in pixels: the map tool's (GROUPING, GH-4241) outside the separation zoom, so that a place looks alike on every map, and one pixel from it, which only markers on one place share */
const pickerClusterRadius = (zoom: number): number => zoom < PICKER_SEPARATE_FROM ? GROUPING.radius : 1

const { t } = useI18n()

const map = ref(null) as any
let markerClusterGroup: any = null
const markersMap: Map<string, any> = new Map()

const centerOnSelectedStations = ref(false)
// The newest list's markers could not be built: leaflet.markercluster failed to load, as when a
// redeploy has replaced its chunk under an open tab, or the network dropped. Null while it has not
// failed, else the failure's number, so a newer list that fails too is told again
const markersFailure = ref<number | null>(null)
let markersFailures = 0

function isSelected(stationId: string) {
  return props.selectedStations.some((s: any) => s.station_id === stationId)
}

// A station without a position, e.g. a postcode of dwd/derived climate_correction_factor, has
// no place on the map: it is left off it, and out of its centre and bounds.
const mappedStations = computed(() => props.stations.filter(hasPosition))
// The selected stations the map can centre on.
const mappedSelectedStations = computed(() => props.selectedStations.filter(hasPosition))

/** The centre while no station has a position */
const NO_STATIONS_CENTER: [number, number] = [51.1657, 10.4515]

const mapCenter = computed<[number, number]>(() => {
  const stations = mappedStations.value
  if (!stations.length)
    return NO_STATIONS_CENTER
  const latSum = stations.reduce((a, s) => a + s.latitude, 0)
  const lngSum = stations.reduce((a, s) => a + s.longitude, 0)
  return [latSum / stations.length, lngSum / stations.length]
})

// the map pans to a centre that changes: with `holdCenter` only the first list moves it
const center = ref(mapCenter.value)
watch(mapCenter, (now, before) => {
  if (!props.holdCenter || before === NO_STATIONS_CENTER)
    center.value = now
})

const mapBounds = computed(() => {
  const stations = centerOnSelectedStations.value ? mappedSelectedStations.value : mappedStations.value
  if (!stations.length)
    return null
  // Leaflet extends the bounds by each position in turn, where Math.min(...latitudes) threw past
  // about 120k stations (65,536 in Safari), as NOAA GHCN daily lists
  return L.latLngBounds(stations.map(s => [s.latitude, s.longitude]))
})

// Counts the calls to createMarkers(), and the map's removal, so that a call overtaken by either
// while it waits can tell.
let markersGeneration = 0
onBeforeUnmount(() => {
  markersGeneration++
})

async function createMarkers() {
  const generation = ++markersGeneration
  const leafletMap = map.value?.leafletObject
  if (!leafletMap)
    return
  // The previous list's markers go first, even when the new list has none to show: left in
  // place, a dataset whose stations have no position would show, and select, another's.
  if (markerClusterGroup) {
    leafletMap.removeLayer(markerClusterGroup)
    markerClusterGroup = null
    markersMap.clear()
  }
  const stations = mappedStations.value
  if (!stations.length) {
    markersFailure.value = null
    return
  }
  // useLMarkerCluster() adds the cluster to the map it is handed itself, as soon as
  // leaflet.markercluster has loaded, before it returns. It is handed a stand-in that ignores the
  // add: the cluster is added below, once this call is known to be still the current one.
  let result
  try {
    result = await useLMarkerCluster({
      leafletObject: { addLayer: () => leafletMap } as unknown as L.Map,
      // the groups of the map tool (GH-4079) split up at the same zoom: from it a group is only what lies on one place, within a
      // pixel. Not `disableClusteringAtZoom`, which would draw such markers over each other, past the zoom where a click on
      // their group spiderfies them (`spiderfyOnMaxZoom`, on by default). The radius is the map tool's (GROUPING.radius)
      options: { maxClusterRadius: pickerClusterRadius, spiderfyOnMaxZoom: true },
      markers: stations.map(station => ({
        name: station.name,
        lat: station.latitude,
        lng: station.longitude,
        options: {
          title: stationLabel(station),
          // the name of the marker for a screen reader: Leaflet's default, "Marker", is the same for all
          alt: stationLabel(station),
          // leaflet's own default icon looks its images up by the path of its CSS, which a bundler breaks
          icon: defaultIcon,
        },
      })),
    })
  }
  catch (error) {
    console.error('The station markers could not be built', error)
    // told on the map for the newest list only: an older list's failure says nothing about the map
    // shown
    if (generation === markersGeneration)
      markersFailure.value = ++markersFailures
    return
  }
  // The list changed, or the map was removed (its section collapsed, the page left), while
  // leaflet.markercluster was loading: the cluster is an older list's, or has no map to go on -- a
  // removed map has no panes to draw it on.
  if (generation !== markersGeneration)
    return
  markersFailure.value = null
  markerClusterGroup = result.markerCluster
  leafletMap.addLayer(markerClusterGroup)
  result.markers.forEach((marker, index) => {
    const station = stations[index]
    if (station) {
      markersMap.set(station.station_id, marker)
      marker.on('click', () => {
        let newSelection
        if (props.multiple) {
          if (isSelected(station.station_id)) {
            newSelection = props.selectedStations.filter((s: any) => s.station_id !== station.station_id)
          }
          else {
            newSelection = [...props.selectedStations, station]
          }
        }
        else {
          newSelection = [station]
        }
        emit('update:selectedStations', newSelection)
      })
    }
  })
}

function updateMarkerIcons() {
  if (!markerClusterGroup)
    return
  markersMap.forEach((marker, stationId) => {
    const icon = isSelected(stationId) ? selectedIcon : defaultIcon
    marker.setIcon(icon)
  })
  markerClusterGroup.refreshClusters()
}

// Leaflet draws the markers a little beyond what the map shows, and lets any of them take the focus by Tab:
// the focus then sits on a marker the map has clipped, out of sight (WCAG 2.4.7, 2.4.11). A marker that
// takes the focus is brought into the view, by the part of it that is hidden and a margin, and the page scrolls to it.
const FOCUS_MARGIN = 24
let focusMap: L.Map | null = null
function keepFocusedMarkerInView(event: FocusEvent) {
  const leafletMap = focusMap
  const marker = event.target
  if (!leafletMap || !(marker instanceof HTMLElement) || !marker.classList.contains('leaflet-marker-icon'))
    return
  const view = leafletMap.getContainer().getBoundingClientRect()
  const box = marker.getBoundingClientRect()
  const hidden = (low: number, high: number, viewLow: number, viewHigh: number) =>
    low < viewLow + FOCUS_MARGIN ? low - viewLow - FOCUS_MARGIN : high > viewHigh - FOCUS_MARGIN ? high - viewHigh + FOCUS_MARGIN : 0
  const dx = hidden(box.left, box.right, view.left, view.right)
  const dy = hidden(box.top, box.bottom, view.top, view.bottom)
  if (dx || dy)
    leafletMap.panBy([dx, dy], { animate: false })
  // and into the window: a map that reaches past the foot of the window (the picker has it high in a card, at its full
  // height) shows a marker the page has not scrolled to, which the browser did not know to do while the marker was
  // clipped by the map (WCAG 2.4.11). After the browser's own scroll to the focus, which would undo it where it comes later
  // (for a focus by keyboard only: a press focuses no marker, `pressWithoutFocus`)
  requestAnimationFrame(() => {
    if (marker.matches(':focus-visible'))
      marker.scrollIntoView?.({ block: 'nearest', inline: 'nearest' })
  })
}

// A press on a marker does not focus it: a focused marker is panned into view (by Leaflet, and above), from under the pointer before it is let go where it stands
// near the edge, and no click comes of it (GH-5443). Tab focuses a marker as before
function pressWithoutFocus(event: MouseEvent) {
  if (event.target instanceof Element && event.target.closest('.leaflet-marker-icon'))
    event.preventDefault()
}

let focusContainer: HTMLElement | null = null
function unlisten() {
  focusContainer?.removeEventListener('focusin', keepFocusedMarkerInView)
  focusContainer?.removeEventListener('mousedown', pressWithoutFocus, true)
}
onBeforeUnmount(() => {
  unlisten()
  focusMap = null
})

// Leaflet's zoom buttons are named "Zoom in" and "Zoom out" in every language, once, when its control is made (GH-4776): the catalog's names are
// set on them when the map is ready and whenever the language changes (the page is not mounted anew, GH-4669)
function nameZooms() {
  nameZoomButtons(focusContainer, t('mapTool.zoomIn'), t('mapTool.zoomOut'))
}
watch(() => [t('mapTool.zoomIn'), t('mapTool.zoomOut')], nameZooms)

// a map made while it is hidden (a folded side of the comparison) measured no size, and draws no markers until it is told to measure anew (GH-5443). Hidden again
// (no width), it keeps the size it had: measured at none, it would move its centre
const box = useTemplateRef<HTMLElement>('box')
useResizeObserver(box, ([entry]) => {
  if (entry?.contentRect.width)
    focusMap?.invalidateSize({ animate: false })
})

// a map that was set aside (the reader's tool while the tour shows its own, GH-5035) measured no size if the window changed meanwhile
onActivated(() => focusMap?.invalidateSize())

// `ready` hands over the Leaflet map itself: the template ref to the component is not set yet when it fires
async function onMapReady(readyMap?: L.Map) {
  unlisten()
  focusMap = readyMap ?? map.value?.leafletObject ?? null
  focusContainer = focusMap?.getContainer() ?? null
  focusContainer?.addEventListener('focusin', keepFocusedMarkerInView)
  focusContainer?.addEventListener('mousedown', pressWithoutFocus, true)
  nameZooms()
  await createMarkers()
  updateMarkerIcons()
  emit('ready')
}

// What the control next to the zoom buttons does, as its name: it fits the map to the picked stations, and where
// it already does, back to all of them
const centerLabel = computed(() => centerOnSelectedStations.value
  ? t('map.centerAll')
  : (mappedSelectedStations.value.length === 1 ? t('map.centerSelected') : t('map.centerSelectedPlural')))

function toggleCenter() {
  centerOnSelectedStations.value = !centerOnSelectedStations.value
  if (map.value?.leafletObject && mapBounds.value) {
    map.value.leafletObject.fitBounds(mapBounds.value)
  }
}

watch(() => props.stations, async () => {
  await createMarkers()
  updateMarkerIcons()
})

watch(() => props.selectedStations, () => {
  updateMarkerIcons()
  // when user selects stations by clicking, indicate map is centered on selection -- for a selection
  // with a position, as one without leaves nothing to centre on. Centring already on stays on, so
  // its button still offers to fit the map to all stations.
  if (mappedSelectedStations.value.length > 0)
    centerOnSelectedStations.value = true
}, { deep: true })

// Follows the selection while the map is centred on it. Off, the map is left where the user put it:
// toggleCenter() fits it to all stations itself, and a selection without a position leaves
// centring off, where refitting on it zoomed out to all stations.
watch([
  () => centerOnSelectedStations.value,
  () => props.selectedStations,
], () => {
  if (!centerOnSelectedStations.value)
    return
  if (map.value?.leafletObject && mapBounds.value) {
    map.value.leafletObject.fitBounds(mapBounds.value)
  }
}, { deep: true })
</script>

<template>
  <div>
    <!-- mounted anew for each failure, so a newer list that fails too is announced again -->
    <p v-if="markersFailure !== null" :key="markersFailure" role="alert" class="mb-2 text-sm font-medium text-center text-red-600 dark:text-red-400">
      {{ t('map.markersNotShown') }}
    </p>
    <!-- isolated, so that Leaflet's panes (z-index up to 1000) stay under what lies over the map: the header, the tour's dimming (GH-5035) -->
    <div ref="box" class="relative isolate">
      <!-- a control of the map, beside Leaflet's zoom buttons, which it is drawn like; Tab reaches it before the map -->
      <button
        type="button"
        :aria-label="centerLabel"
        :title="centerLabel"
        :disabled="!mappedSelectedStations.length && !centerOnSelectedStations"
        data-testid="map-center"
        data-print="hide"
        class="wd-map-center"
        @click="toggleCenter"
      >
        <UIcon :name="centerOnSelectedStations ? 'i-ph-arrows-out' : 'i-ph-crosshair'" class="size-5" aria-hidden="true" />
      </button>
      <LMap
        ref="map"
        :zoom="6"
        :max-zoom="18"
        :center="center"
        :use-global-leaflet="true"
        style="height: clamp(260px, 55vh, 400px); width: 100%;"
        @ready="onMapReady"
      >
        <LTileLayer
          :url="OSM_TILES"
          :attribution="OSM_ATTRIBUTION"
          layer-type="base"
          name="OpenStreetMap"
        />
      </LMap>
    </div>
  </div>
</template>

<style>
@import 'leaflet.markercluster/dist/MarkerCluster.css';
@import 'leaflet.markercluster/dist/MarkerCluster.Default.css';

/* The control beside Leaflet's zoom buttons (a 34 px bar at 10 px from the corner, which this is drawn like). The map is a
   light surface in both colour schemes, so the control is too: its colours are not the page's */
.wd-map-center {
  position: absolute;
  top: 10px;
  left: 50px;
  z-index: 1000;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  border: 2px solid rgba(0, 0, 0, 0.2);
  border-radius: 4px;
  background: #fff;
  color: #1f2937;
  cursor: pointer;
}
.wd-map-center:hover:not(:disabled) {
  background: #f4f4f4;
}
.wd-map-center:focus-visible {
  outline: 2px solid #1d4ed8;
  outline-offset: 2px;
}
.wd-map-center:disabled {
  color: #6b7280;
  cursor: not-allowed;
}

/* The selected marker: Leaflet's blue marker (hue 208) turned to green (hue about 130), and outlined in dark.
   Leaflet puts the icon's class on its shadow image too, which stays as it is */
img.leaflet-marker-icon.wd-marker-selected {
  filter: hue-rotate(282deg) saturate(1.3) drop-shadow(0 0 1px #000);
}
</style>
