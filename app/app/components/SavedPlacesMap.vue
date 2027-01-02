<script setup lang="ts">
import type { SavedPlace } from '~/utils/saved-places'
import * as L from 'leaflet'
import { OSM_TILES } from '~/utils/map-tiles'
import 'leaflet/dist/leaflet.css'

// One marker for each saved place, named, fitted so that all are seen (GH-4793, local draft). The list beside it does all that the map does.
const props = defineProps<{ places: SavedPlace[], label: string }>()
const emit = defineEmits<{ choose: [id: string] }>()

const container = useTemplateRef<HTMLDivElement>('container')
let map: L.Map | null = null
let marks: L.LayerGroup | null = null

function draw() {
  if (!map)
    return
  marks?.remove()
  marks = L.layerGroup().addTo(map)
  for (const place of props.places) {
    const marker = L.marker([place.latitude, place.longitude], {
      icon: L.divIcon({ className: 'saved-place-mark', iconSize: [16, 16], iconAnchor: [8, 8] }),
      title: place.name,
      alt: place.name,
    })
    const text = document.createElement('span')
    text.textContent = place.name
    marker.bindTooltip(text, { permanent: true, direction: 'right', offset: [8, 0], className: 'saved-place-name' })
    marker.on('click keypress', () => emit('choose', place.id))
    marker.addTo(marks)
  }
  map.fitBounds(L.latLngBounds(props.places.map(place => [place.latitude, place.longitude] as L.LatLngTuple)), { paddingTopLeft: [32, 32], paddingBottomRight: [144, 32], maxZoom: 9 })
}

onMounted(() => {
  // the wheel scrolls the page until the map is clicked
  map = L.map(container.value!, { scrollWheelZoom: false })
  map.on('click', () => map?.scrollWheelZoom.enable())
  L.tileLayer(OSM_TILES, { attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>' }).addTo(map)
  draw()
})
watch(() => props.places, draw)
onBeforeUnmount(() => map?.remove())
</script>

<template>
  <div ref="container" role="region" :aria-label="label" class="z-0 overflow-hidden rounded-xl border border-default" />
</template>

<style>
.saved-place-mark {
  border-radius: 9999px;
  border: 3px solid #fff;
  background: #0b1f3a;
  box-shadow: 0 0 0 1px #0b1f3a;
}
/* a long name does not run off a narrow map */
.saved-place-name {
  max-width: 8rem;
  overflow: hidden;
  text-overflow: ellipsis;
}
</style>
