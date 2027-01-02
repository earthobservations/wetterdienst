<script setup lang="ts">
import type { SavedPlace } from '~/utils/saved-places'
import * as L from 'leaflet'
import { OSM_ATTRIBUTION, OSM_TILES } from '~/utils/map-tiles'
import { nameZoomButtons } from '~/utils/map-zoom-names'
import 'leaflet/dist/leaflet.css'

// The map of "My places" (GH-4793): one marker for each saved place, fitted so that all are seen. A place's name shows while its marker has the pointer or
// the focus, so that names do not lie over one another or over other markers; a marker chosen is told to the page (`choose`), whose list does everything
// the map does. The tiles are OpenStreetMap's (`utils/map-tiles`), so the page tells in the privacy policy that they show roughly where the places are.
const props = defineProps<{ places: SavedPlace[], label: string }>()
const emit = defineEmits<{ choose: [id: string] }>()

const { t } = useI18n()
const reducedMotion = useMediaQuery('(prefers-reduced-motion: reduce)')
const container = useTemplateRef<HTMLDivElement>('container')
/** From a marker's middle to the far side of its name's offset and arrow, and the height a marker that has the focus is kept from the edge, in pixels */
const NAME_GAP = 16
const NAME_HEIGHT = 56
let map: L.Map | null = null
let marks: L.LayerGroup | null = null
/** The positions the view was last fitted to: a name or the order changing leaves the reader's view as it is */
let fitted = ''

/**
 * Puts an open name where it has room, as it is measured, since the map cuts off what reaches past its edge: over its marker (under it at the top edge),
 * else beside it, on the wider side, and shortened where that side does not hold it either
 */
function aim(marker: L.Marker) {
  const tooltip = marker.getTooltip()
  const box = tooltip?.getElement()
  const text = box?.querySelector<HTMLElement>('.saved-place-name-text')
  if (!map || !tooltip || !box || !text)
    return
  const { x, y } = map.latLngToContainerPoint(marker.getLatLng())
  const width = map.getSize().x
  text.style.maxWidth = ''
  const half = box.offsetWidth / 2
  let direction: 'top' | 'bottom' | 'left' | 'right'
  if (x >= half && x + half <= width) {
    direction = y >= box.offsetHeight + NAME_GAP ? 'top' : 'bottom'
  }
  else {
    direction = x <= width / 2 ? 'right' : 'left'
    const room = (direction === 'right' ? width - x : x) - NAME_GAP
    if (box.offsetWidth > room)
      text.style.maxWidth = `${room - (box.offsetWidth - text.offsetWidth)}px`
  }
  const offsets = { top: [0, -10], bottom: [0, 10], left: [-10, 0], right: [10, 0] } as const
  tooltip.options.direction = direction
  const [dx, dy] = offsets[direction]
  tooltip.options.offset = L.point(dx, dy)
  tooltip.update()
}

function draw() {
  if (!map || !props.places.length)
    return
  marks?.remove()
  // before the markers: one added to a map with no view has no element yet, to be named and to hear the keyboard
  const positions = props.places.map(place => `${place.latitude},${place.longitude}`).sort().join(';')
  if (positions !== fitted) {
    fitted = positions
    map.fitBounds(L.latLngBounds(props.places.map(place => [place.latitude, place.longitude] as L.LatLngTuple)), { padding: [32, 32], maxZoom: 9, animate: false })
  }
  marks = L.layerGroup().addTo(map)
  for (const place of props.places) {
    const marker = L.marker([place.latitude, place.longitude], {
      // 24 px to press (WCAG 2.5.8), the dot within it
      icon: L.divIcon({ className: 'saved-place-mark', iconSize: [24, 24], iconAnchor: [12, 12] }),
      riseOnHover: true,
      // the map's own, below: at once, and far enough in for the name
      autoPanOnFocus: false,
    })
    // as text: a name is the reader's and no markup
    const name = document.createElement('span')
    name.textContent = place.name
    name.className = 'saved-place-name-text'
    marker.bindTooltip(name, { className: 'saved-place-name' })
    marker.on('tooltipopen', () => aim(marker))
    marker.on('click', () => emit('choose', place.id))
    marker.addTo(marks)
    const element = marker.getElement()
    element?.setAttribute('aria-label', place.name)
    element?.addEventListener('focus', () => {
      map?.panInside(marker.getLatLng(), { padding: [32, NAME_HEIGHT], animate: false })
      aim(marker)
    })
    element?.addEventListener('keydown', (event) => {
      if (event.key !== 'Enter' && event.key !== ' ')
        return
      event.preventDefault()
      emit('choose', place.id)
    })
  }
}

// A press on a marker does not focus it: a focused marker is panned into view by Leaflet, from under the pointer before it is let go where it stands near
// the edge, and no click comes of it (as on the station map, GH-5443). Tab focuses a marker as before
function pressWithoutFocus(event: MouseEvent) {
  if (event.target instanceof Element && event.target.closest('.leaflet-marker-icon'))
    event.preventDefault()
}

onMounted(() => {
  container.value!.addEventListener('mousedown', pressWithoutFocus, true)
  // the wheel scrolls the page until the map is clicked
  map = L.map(container.value!, {
    scrollWheelZoom: false,
    zoomControl: false,
    attributionControl: false,
    zoomAnimation: !reducedMotion.value,
    fadeAnimation: !reducedMotion.value,
    markerZoomAnimation: !reducedMotion.value,
    inertia: !reducedMotion.value,
  })
  map.on('click', () => map?.scrollWheelZoom.enable())
  L.control.attribution({ position: 'bottomright', prefix: false }).addTo(map)
  L.control.zoom({ position: 'bottomright', zoomInTitle: t('mapTool.zoomIn'), zoomOutTitle: t('mapTool.zoomOut') }).addTo(map)
  L.tileLayer(OSM_TILES, { attribution: OSM_ATTRIBUTION, maxZoom: 19, className: 'saved-places-tiles' }).addTo(map)
  draw()
})
watch(() => props.places, draw)
watch(() => [t('mapTool.zoomIn'), t('mapTool.zoomOut')] as const, ([zoomIn, zoomOut]) => nameZoomButtons(container.value, zoomIn, zoomOut))
onBeforeUnmount(() => {
  container.value?.removeEventListener('mousedown', pressWithoutFocus, true)
  map?.remove()
})
</script>

<template>
  <div ref="container" role="region" :aria-label="label" class="saved-places-map isolate overflow-hidden rounded-xl border border-default" data-testid="places-map" />
</template>

<style>
.saved-places-map .saved-places-tiles {
  filter: saturate(0.35) brightness(1.03) contrast(0.92);
}
.saved-places-map .saved-place-mark {
  display: grid;
  place-items: center;
}
.saved-places-map .saved-place-mark::after {
  content: '';
  width: 10px;
  height: 10px;
  box-sizing: content-box;
  border-radius: 9999px;
  border: 3px solid #fff;
  background: var(--color-brand-700);
  box-shadow: 0 0 0 1px var(--color-brand-700);
}
.saved-places-map .saved-place-name-text {
  display: block;
  max-width: 12rem;
  overflow: hidden;
  text-overflow: ellipsis;
}
/* the tiles are calmed at night, as the other maps' are */
.dark .saved-places-map .leaflet-tile-pane {
  filter: brightness(0.7) contrast(1.1) saturate(0.7);
}
@media (forced-colors: active) {
  .saved-places-map .saved-place-mark::after {
    border-color: CanvasText;
  }
}
</style>
