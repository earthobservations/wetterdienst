<script setup lang="ts">
import type { DayView, LiveRequest, LiveStation } from '~/utils/live-estimate'
import * as L from 'leaflet'
import { onBeforeUnmount, onMounted, watch } from 'vue'
import { hullOf } from '~/utils/live-estimate'
import { stationMarkSvg } from '~/utils/live-estimate-marks'
import { OSM_ATTRIBUTION, OSM_TILES } from '~/utils/map-tiles'

// The map of the live example of the documentation (GH-5175): the point, the stations, and for an interpolation the neighbours and weights the
// value of the chosen day comes from. A click picks a point. Leaflet's own keys (arrows, + and -) move the map, and "Use the centre of the map" picks the
// point for a keyboard. On a touch screen a drag scrolls the page and does not move the map, which is zoomed by its buttons.

const props = defineProps<{
  request: LiveRequest
  stations: LiveStation[]
  view: DayView
  /** No day has a value: the area the stations with a reading span is drawn, so that the point is seen to lie outside */
  reach: boolean
  /** The id of the station compared, which the point stands on */
  compared?: string
  /** A click on a station's mark compares it: without this the mark takes no click of its own */
  comparable?: boolean
  /** The id of the station whose comparison is asked for and shown, which a click does not ask again */
  current?: string
  /** The map's own words, which the page that draws it gives: its name, the point's, and what a station's share is called */
  words: { map: string, point: string, weight: string }
}>()

const emit = defineEmits<{ pick: [latitude: number, longitude: number], compare: [stationId: string] }>()

const root = useTemplateRef<HTMLElement>('root')
const { isDark } = useChartTheme()

let map: L.Map | undefined
let layer: L.LayerGroup | undefined

const round = (degrees: number) => Math.round(degrees * 1e4) / 1e4

/** What a station's mark says to a screen reader and on hover */
function describe(slot: number): string {
  const row = props.view.rows[slot]!
  const weight = props.request.mode === 'interpolation' && !row.leftOut ? `${props.words.weight} ` : ''
  return `${row.station.name}: ${weight}${row.role}`
}

/** The neighbours the value of the day is blended from, as a ring around the point, and a line to each as thick as its weight */
function drawWeights(into: L.LayerGroup, byId: Map<string, LiveStation>) {
  const color = isDark.value ? '#9dc3ff' : '#2358a8'
  const { latitude, longitude } = props.request
  const neighbours = (props.view.shares ?? [])
    .flatMap((share) => {
      const station = byId.get(share.id)
      return station ? [{ station, weight: share.weight }] : []
    })
    // in turn around the point, so that the ring does not cross itself
    .sort((a, b) => Math.atan2(a.station.latitude - latitude, a.station.longitude - longitude) - Math.atan2(b.station.latitude - latitude, b.station.longitude - longitude))
  if (props.reach) {
    // a station left out of a comparison spans nothing
    const corners = hullOf(props.view.rows.filter(row => row.value !== null && !row.leftOut).map(row => row.station))
    if (corners.length) {
      L.polygon(corners.map(station => [station.latitude, station.longitude] as [number, number]), {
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
    L.polygon(neighbours.map(({ station }) => [station.latitude, station.longitude] as [number, number]), {
      color,
      weight: 1,
      fillOpacity: 0.15,
      interactive: false,
      className: 'live-estimate-neighbours',
    }).addTo(into)
  }
  for (const { station, weight } of neighbours) {
    L.polyline([[latitude, longitude], [station.latitude, station.longitude]], {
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
    const marker = L.marker([row.station.latitude, row.station.longitude], {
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
  L.marker([props.request.latitude, props.request.longitude], {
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
  const bounds = L.latLngBounds([[props.request.latitude, props.request.longitude]])
  for (const station of props.stations)
    bounds.extend([station.latitude, station.longitude])
  // with no station to frame, far enough out to show where the point lies. The margins clear what lies over the map, the zoom buttons on the left
  // and the attribution (17 px) at the bottom, and are no wider: 30 px above and below cost a whole zoom level near Frankfurt
  map.fitBounds(bounds, { paddingTopLeft: [64, 16], paddingBottomRight: [20, 32], maxZoom: props.stations.length ? 11 : 8, animate: false })
}

onMounted(() => {
  map = L.map(root.value!, {
    scrollWheelZoom: false,
    // a double click would pick the point twice over, and zoom a map the answer then frames anew
    doubleClickZoom: false,
    dragging: !L.Browser.mobile,
    // a phone's pinch zooms the page, as everywhere in the text
    touchZoom: !L.Browser.mobile,
  })
  L.tileLayer(OSM_TILES, { attribution: OSM_ATTRIBUTION, maxZoom: 19 }).addTo(map)
  layer = L.layerGroup().addTo(map)
  map.on('click', event => emit('pick', round(event.latlng.lat), round(event.latlng.wrap().lng)))
  fit()
  draw()
})

onBeforeUnmount(() => map?.remove())

// a new answer (another point, other stations) is framed anew; another day of the same is only drawn
// (one string: an array would be a new one, and so a change, with every answer)
watch(() => `${props.request.latitude} ${props.request.longitude} ${props.stations.map(s => s.id).join()}`, () => {
  fit()
  draw()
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
.leaflet-dragging .live-estimate-map.leaflet-grab {
  cursor: grabbing;
}
.live-estimate-map .live-estimate-mark.leaflet-interactive {
  cursor: default;
}
.live-estimate-map .live-estimate-mark-compare.leaflet-interactive {
  cursor: pointer;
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
