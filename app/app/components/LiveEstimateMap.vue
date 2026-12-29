<script setup lang="ts">
import type { DayView, LiveMode, LiveStation } from '~/utils/live-estimate'
import { useResizeObserver } from '@vueuse/core'
import * as L from 'leaflet'
import { onBeforeUnmount, onMounted, watch } from 'vue'
import { hullOf } from '~/utils/live-estimate'
import { stationMarkSvg } from '~/utils/live-estimate-marks'
import { OSM_ATTRIBUTION, OSM_TILES } from '~/utils/map-tiles'
import { nameZoomButtons } from '~/utils/map-zoom-names'

// The map of the live example of the documentation (GH-5175) and of the Explorer's interpolation and summary (GH-5204): the point, the stations, and
// for an interpolation the neighbours and weights the value of the chosen time comes from. A click picks a point. Leaflet's own keys (arrows, + and -) move the map, and "Use the centre of the map" picks the
// point for a keyboard. On a touch screen a drag scrolls the page and does not move the map, which is zoomed by its buttons, save on a map the
// point is chosen on (`picker`).

const props = defineProps<{
  /** The point asked for and the method; a map the point is chosen on may have no point yet */
  request: { mode: LiveMode, latitude?: number, longitude?: number }
  stations: LiveStation[]
  view: Pick<DayView, 'rows' | 'shares'>
  /** No day has a value: the area the stations with a reading span is drawn, so that the point is seen to lie outside */
  reach: boolean
  /** The id of the station compared, which the point stands on */
  compared?: string
  /** A click on a station's mark compares it: without this the mark takes no click of its own */
  comparable?: boolean
  /** The id of the station whose comparison is asked for and shown, which a click does not ask again */
  current?: string
  /** The map's own words, which the page that draws it gives: its name, the point's, and what a station's share is called */
  words: { map: string, point: string, weight: string, zoomIn?: string, zoomOut?: string }
  /**
   * The map the point is chosen on: it is dragged on a touch screen as well, as there is nothing else to move it to another part of the world with,
   * and it is not framed anew when the point moves, but only brought to a point out of sight
   */
  picker?: boolean
  /** A click on the map picks no point, so it has no cursor that says so */
  readOnly?: boolean
  /** What a map with no point and no station shows, `[[south, west], [north, east]]` */
  extent?: [[number, number], [number, number]]
}>()

const emit = defineEmits<{ pick: [latitude: number, longitude: number], compare: [stationId: string] }>()

const root = useTemplateRef<HTMLElement>('root')
const { isDark } = useChartTheme()

let map: L.Map | undefined
let layer: L.LayerGroup | undefined
/** The keys Leaflet moves and zooms by, and those that press its zoom buttons */
const MOVING_KEYS = new Set(['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight', '+', '-', '=', 'Enter', ' '])
/** The reader has moved or zoomed the map since it was last framed */
let touched = false

const round = (degrees: number) => Math.round(degrees * 1e4) / 1e4
/** Germany, where the app's first provider is */
const HOME: [[number, number], [number, number]] = [[47.2, 5.8], [55.1, 15.1]]

/** The point, or null while there is none */
function point(): [number, number] | null {
  const { latitude, longitude } = props.request
  return latitude === undefined || longitude === undefined ? null : [latitude, longitude]
}

/** A station as the map places it: on the point's side of the date line, so that one just across it is beside the point */
function placeOf(station: LiveStation): [number, number] {
  const longitude = props.request.longitude ?? station.longitude
  return [station.latitude, station.longitude + 360 * Math.round((longitude - station.longitude) / 360)]
}

/** What a station's mark says to a screen reader and on hover */
function describe(slot: number): string {
  const row = props.view.rows[slot]!
  const weight = props.request.mode === 'interpolation' && !row.leftOut && props.words.weight ? `${props.words.weight} ` : ''
  return `${row.station.name}: ${weight}${row.role}`
}

/** The neighbours the value of the day is blended from, as a ring around the point, and a line to each as thick as its weight */
function drawWeights(into: L.LayerGroup, byId: Map<string, LiveStation>) {
  const color = isDark.value ? '#9dc3ff' : '#2358a8'
  const at = point()
  if (!at)
    return
  const [latitude, longitude] = at
  const neighbours = (props.view.shares ?? [])
    .flatMap((share) => {
      const station = byId.get(share.id)
      return station ? [{ station, weight: share.weight }] : []
    })
    // in turn around the point, so that the ring does not cross itself
    .sort((a, b) => Math.atan2(a.station.latitude - latitude, placeOf(a.station)[1] - longitude) - Math.atan2(b.station.latitude - latitude, placeOf(b.station)[1] - longitude))
  if (props.reach) {
    // a station left out of a comparison spans nothing
    const corners = hullOf(props.view.rows.filter(row => row.value !== null && !row.leftOut).map(row => row.station))
    if (corners.length) {
      L.polygon(corners.map(placeOf), {
        color,
        weight: 1.5,
        dashArray: '6 6',
        fillOpacity: 0.08,
        interactive: false,
        className: 'live-estimate-reach',
      }).addTo(into)
    }
  }
  if (neighbours.length >= 3) {
    L.polygon(neighbours.map(({ station }) => placeOf(station)), {
      color,
      weight: 1,
      fillOpacity: 0.15,
      interactive: false,
      className: 'live-estimate-neighbours',
    }).addTo(into)
  }
  for (const { station, weight } of neighbours) {
    L.polyline([[latitude, longitude], placeOf(station)], {
      color,
      weight: 1 + 10 * weight,
      interactive: false,
      className: 'live-estimate-weight',
    }).addTo(into)
  }
}

function draw() {
  if (!map || !layer)
    return
  layer.clearLayers()
  const byId = new Map(props.stations.map(station => [station.id, station]))
  drawWeights(layer, byId)
  props.view.rows.forEach((row, slot) => {
    // a summary's taken station is the larger one; a station with no part in the value is hollow
    const compared = row.station.id === props.compared
    const size = compared || (props.request.mode === 'summary' && row.used) ? 28 : 18
    const hollow = !row.used && !compared
    // a station of an interpolation is clicked to compare it
    const clickable = props.comparable && row.station.id !== props.current
    const marker = L.marker(placeOf(row.station), {
      icon: L.divIcon({ html: stationMarkSvg(slot, isDark.value, size, hollow), className: clickable ? 'live-estimate-mark live-estimate-mark-compare' : 'live-estimate-mark', iconSize: [size, size] }),
      keyboard: false,
      // the browser's own tooltip, which is not the page's content on hover (WCAG 1.4.13); the name is set as text
      title: describe(slot),
      zIndexOffset: row.used ? 100 : 0,
    }).addTo(layer!)
    // where stations are compared a click on any mark is the mark's, so that the station compared does not set a point beside it
    if (props.comparable) {
      marker.on('click', () => {
        if (clickable)
          emit('compare', row.station.id)
      })
    }
  })
  const at = point()
  if (!at)
    return
  L.marker(at, {
    icon: L.divIcon({
      html: '<svg width="30" height="30" viewBox="0 0 30 30" aria-hidden="true"><g fill="none"><path stroke="#fff" stroke-width="5" d="M15 2v9M15 19v9M2 15h9M19 15h9"/><path stroke="#0b1a33" stroke-width="2" d="M15 2v9M15 19v9M2 15h9M19 15h9"/></g><circle cx="15" cy="15" r="3" fill="#0b1a33" stroke="#fff"/></svg>',
      className: 'live-estimate-point',
      iconSize: [30, 30],
    }),
    keyboard: false,
    title: props.words.point,
    interactive: false,
    // below the stations, so that the cross hides none of their marks
    zIndexOffset: -1000,
  }).addTo(layer)
}

/** Show the point and every station */
function fit() {
  if (!map)
    return
  touched = false
  const at = point()
  const places: [number, number][] = [...at ? [at] : [], ...props.stations.map(placeOf)]
  if (!places.length) {
    map.fitBounds(props.extent ?? HOME, { maxZoom: 8, animate: false })
    return
  }
  // with no station to frame, far enough out to show where the point lies. The margins clear what lies over the map, the zoom buttons on the left
  // and the attribution (17 px) at the bottom, and are no wider: 30 px above and below cost a whole zoom level near Frankfurt
  map.fitBounds(L.latLngBounds(places), { paddingTopLeft: [64, 16], paddingBottomRight: [20, 32], maxZoom: props.stations.length ? 11 : 8, animate: false })
}

/** Bring a point out of sight into it, as far out as the reader has the map */
function follow() {
  const at = point()
  if (map && at && !map.getBounds().contains(at))
    map.setView(at, map.getZoom(), { animate: false })
}

const nameZooms = () => nameZoomButtons(root.value, props.words.zoomIn ?? 'Zoom in', props.words.zoomOut ?? 'Zoom out')

// a box that grows with the table beside it: Leaflet measures it only when the window changes, and would leave a strip without tiles
useResizeObserver(root, () => {
  map?.invalidateSize({ animate: false })
  // the result's map is framed anew for its new size; the others keep what the reader looks at
  if (props.readOnly && !touched)
    fit()
})

onMounted(() => {
  root.value!.addEventListener('pointerdown', () => touched = true)
  // the keys that move or zoom it, not Tab on the way past
  root.value!.addEventListener('keydown', (event) => {
    if (MOVING_KEYS.has(event.key))
      touched = true
  })
  const still = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false
  const moved = props.picker || !L.Browser.mobile
  map = L.map(root.value!, {
    scrollWheelZoom: false,
    // a map the point is chosen on is framed to an area with no point in it, which whole zoom levels miss by up to half
    zoomSnap: props.picker ? 0.25 : 1,
    // a double click would pick the point twice over, and zoom a map the answer then frames anew
    doubleClickZoom: false,
    dragging: moved,
    // a phone's pinch zooms the page, as everywhere in the text
    touchZoom: moved,
    zoomAnimation: !still,
    fadeAnimation: !still,
    markerZoomAnimation: !still,
  })
  L.tileLayer(OSM_TILES, { attribution: OSM_ATTRIBUTION, maxZoom: 19 }).addTo(map)
  layer = L.layerGroup().addTo(map)
  map.on('click', event => emit('pick', round(event.latlng.lat), round(event.latlng.wrap().lng)))
  nameZooms()
  fit()
  draw()
})
watch(() => [props.words.zoomIn, props.words.zoomOut], nameZooms)

onBeforeUnmount(() => map?.remove())

// a new answer (another point, other stations) is framed anew; another day of the same is only drawn
// (one string: an array would be a new one, and so a change, with every answer)
watch(() => `${props.request.latitude} ${props.request.longitude} ${props.stations.map(s => s.id).join()}`, () => {
  if (props.picker)
    follow()
  else
    fit()
  draw()
})
watch(() => JSON.stringify(props.extent), (_, before) => {
  // the first list to arrive, while the reader looks for their place, leaves the map where they moved it; one that replaces another is of
  // another source, whose area the map is framed to
  if (before)
    touched = false
  if (!point() && !touched)
    fit()
})
watch([() => props.view, () => props.comparable, () => props.current, isDark], draw)

defineExpose({
  centre(): [number, number] | null {
    const centre = map?.getCenter().wrap()
    return centre ? [round(centre.lat), round(centre.lng)] : null
  },
})
</script>

<template>
  <div
    ref="root"
    class="live-estimate-map"
    :class="{ 'live-estimate-map-read-only': readOnly, 'live-estimate-map-fractional': picker }"
    role="application"
    :aria-label="words.map"
  />
</template>

<style>
.live-estimate-map {
  height: 100%;
  width: 100%;
  z-index: 0;
}
/* a click sets the point, also while the map can be dragged; a click on a station's mark compares it in an interpolation, and sets the point in a
   summary */
.live-estimate-map.leaflet-container,
.live-estimate-map.leaflet-grab {
  cursor: crosshair;
}
.live-estimate-map.live-estimate-map-read-only.leaflet-container {
  cursor: grab;
}
.leaflet-dragging .live-estimate-map.leaflet-grab {
  cursor: grabbing;
}
.live-estimate-map .live-estimate-mark.leaflet-interactive {
  cursor: default;
}
.live-estimate-map .live-estimate-mark-compare.leaflet-interactive {
  cursor: pointer;
}
/* the picker is zoomed by a quarter, where the browser draws the tiles scaled and leaves hairlines between them: an edge of no colour hides them */
.live-estimate-map.live-estimate-map-fractional img.leaflet-tile {
  outline: 1px solid transparent;
}
/* the tiles are calmed at night, as a page's picture is */
.dark .live-estimate-map .leaflet-tile-pane {
  filter: brightness(0.7) contrast(1.1) saturate(0.7);
}
/* the zoom buttons at the app's size (24 px and more: WCAG 2.5.8), as on the station map */
.live-estimate-map .leaflet-bar a {
  width: 2.5rem;
  height: 2.5rem;
  line-height: 2.5rem;
  background: #ffffff;
  color: var(--color-ink-950);
  border-bottom-color: var(--color-ink-200);
  font-size: 1.25rem;
}
.live-estimate-map .leaflet-bar a:hover {
  background: var(--color-ink-100);
}
.live-estimate-mark,
.live-estimate-point {
  background: none;
  border: 0;
}
</style>
