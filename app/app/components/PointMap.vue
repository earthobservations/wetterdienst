<script setup lang="ts">
import MapNotLoaded from '~/components/MapNotLoaded.vue'

// The map the point of an interpolation or a summary is chosen on in the Explorer (GH-5204), closed until the reader opens it, so that no tiles are
// fetched before. A click picks the point; for a keyboard the map is moved with the arrow keys and zoomed with + and -, and "Use the centre of the
// map" picks what the cross in its middle stands on. The place field, the station and the coordinate boxes do the same job.

const props = defineProps<{
  latitude?: number
  longitude?: number
  /** What the map shows while there is no point: the box of the network's extent, or for a world-wide network the area of its stations */
  extent?: [[number, number], [number, number]]
}>()
const emit = defineEmits<{ pick: [latitude: number, longitude: number] }>()

/** A point typed out of range is none: the map would draw it somewhere else on the globe */
const placed = computed(() => Math.abs(props.latitude ?? Infinity) <= 90 && Math.abs(props.longitude ?? Infinity) <= 180
  ? { latitude: props.latitude, longitude: props.longitude }
  : {})

const LiveEstimateMap = defineAsyncComponent({ loader: () => import('~/components/LiveEstimateMap.vue'), errorComponent: MapNotLoaded })

const { t } = useI18n()
const id = useId()
const open = ref(false)

const words = computed(() => ({
  map: t('estimateMap.chooseMap'),
  point: t('estimateMap.point'),
  weight: '',
  zoomIn: t('mapTool.zoomIn'),
  zoomOut: t('mapTool.zoomOut'),
}))
const EMPTY = { rows: [], shares: null }

const map = shallowRef<{ centre: () => [number, number] | null }>()
function pickCentre() {
  const centre = map.value?.centre()
  if (centre)
    emit('pick', ...centre)
}
</script>

<template>
  <div class="space-y-2" data-testid="point-map">
    <UButton
      :label="open ? t('estimateMap.hideChoose') : t('estimateMap.choose')"
      icon="i-ph-map-trifold"
      color="neutral"
      variant="outline"
      size="sm"
      :aria-expanded="open"
      :aria-controls="open ? id : undefined"
      data-testid="point-map-toggle"
      @click="open = !open"
    />
    <div v-if="open" :id="id" class="space-y-2">
      <div class="point-map relative h-72 sm:h-96 overflow-hidden rounded-lg border border-default">
        <LiveEstimateMap
          ref="map" picker :request="{ mode: 'summary', ...placed }" :stations="[]" :view="EMPTY" :reach="false"
          :extent="extent" :words="words" @pick="(latitude: number, longitude: number) => emit('pick', latitude, longitude)"
        />
        <!-- where "Use the centre of the map" picks, shown while the keyboard is on the map or on that button -->
        <span class="point-map-centre" aria-hidden="true" />
      </div>
      <UButton
        :label="t('estimateMap.useCentre')" icon="i-ph-crosshair" size="sm" color="neutral" variant="outline" class="point-map-use"
        data-testid="point-map-centre" :disabled="!map" @click="pickCentre"
      />
    </div>
  </div>
</template>

<style>
.point-map-centre {
  position: absolute;
  inset-block-start: 50%;
  inset-inline-start: 50%;
  width: 1.25rem;
  height: 1.25rem;
  translate: -50% -50%;
  pointer-events: none;
  display: none;
  background:
    linear-gradient(#0b1a33, #0b1a33) center / 100% 2px no-repeat,
    linear-gradient(#0b1a33, #0b1a33) center / 2px 100% no-repeat;
  border-radius: 9999px;
  box-shadow: 0 0 0 2px #fff;
}
.point-map:has(:focus-visible) .point-map-centre,
.point-map:has(~ .point-map-use:focus-visible) .point-map-centre,
.point-map:has(~ .point-map-use:hover) .point-map-centre {
  display: block;
}
</style>
