<script setup lang="ts">
import type { Station } from '#shared/types/api'
import type { PlaceMatch } from '#shared/utils/places'
import type { EstimateFacts } from '~/utils/compare-estimate'
import type { CompareSource, SideLetter } from '~/utils/compare-link'
import type { Point } from '~/utils/map-tool'
import type { PlaceInLink } from '~/utils/place-link'
import type { NearStation } from '~/utils/place-stations'
import CompareEstimate from '~/components/CompareEstimate.vue'
import SavePlace from '~/components/SavePlace.vue'
import { COMPARE_NETWORKS } from '~/utils/compare-link'
import { STATION_LIST_PARAMETERS } from '~/utils/compare-measures'
import { distanceKm, formatDistance } from '~/utils/map-tool'
import { PLACE_REACH_KM, stationForPlace, withinReach } from '~/utils/place-stations'
import { draftOfStation, draftOfTown } from '~/utils/saved-places'
import { stationShortLabel } from '~/utils/station'

const props = defineProps<{
  letter: SideLetter
  source: CompareSource
  /** Whether the side can be taken away: with more than two sides */
  removable?: boolean
  stations: Station[]
  /** The station that stands for a position */
  standFor?: (point: Point) => { station: Station, closer?: { station: Station, why: 'wmo' | 'record' }, short?: { from: number, to: number } } | null
  loading: boolean
  failed: boolean
  /** The station of the side, which is the place's closest where the reader chose a place */
  station: Station | null
  /** The place the reader chose, and the stations near it, closest first */
  place: PlaceInLink | null
  near: NearStation<Station>[]
  /** A station of a link that has no monthly values: said beside the picker */
  unknown?: string | null
  /** For a place of DWD's: whether it is compared by its closest station or by an estimate (GH-5424) */
  method?: 'station' | 'estimate'
  estimate?: EstimateFacts | null
  /** The years of the period */
  years?: number
  /** What was made of the place: the station in use is not the closest because its record is too short, or none has a record long enough (GH-4826) */
  note?: { kind: 'closer', closer: NearStation<Station>, from: number, to: number } | { kind: 'short', from: number, to: number } | { kind: 'wmo', closer: NearStation<Station> } | null
}>()

const emit = defineEmits<{
  /** A station chosen in the picker: the place before it, if any, is no longer the side's */
  pickStation: [station: Station | null]
  /** A station chosen under the place, which stays the side's place */
  pickNear: [station: Station]
  pickPlace: [place: PlaceMatch]
  remove: []
  method: [method: 'station' | 'estimate', closest?: boolean]
}>()

const estimated = computed(() => props.method === 'estimate')

/** What the list of the stations is asked for, for the other names of a place (GH-5108): DWD's alone, whose list is small enough to be asked */
const NAME_QUERY = { provider: 'dwd', network: 'observation', parameters: STATION_LIST_PARAMETERS }
/**
 * The picker's selection: a list made anew with the station and with the place alone, since the side's map fits to each new one. With the place too: the
 * picker's field keeps the place that was clicked until the selection is told anew, also where its station is the one the side has
 */
const selected = computed(() => {
  void props.place
  // an estimate is no station: nothing is picked on the map
  return props.station && !estimated.value ? [props.station] : []
})
const network = computed(() => COMPARE_NETWORKS[props.source])

// One side of the comparison (GH-4826): the station picker (a station by its name or on the map, or a place by its name, which the page turns into the nearest station that
// has the monthly values, within `PLACE_REACH_KM`), and under it what was chosen, named: the station, how high it stands and, for a place, how far it is and the other
// stations near it, which a reader can choose instead. A place with no station in reach is told, never stretched to the nearest.
const { t, locale } = useI18n()
const headingId = useId()

const closest = computed(() => stationForPlace(props.near))
const nearest = computed(() => props.near[0] ?? null)
/** The stations listed under a place: the ones within reach, or the nearest alone where none is */
const listed = computed(() => closest.value ? props.near.filter(entry => withinReach(entry.distanceKm)) : props.near.slice(0, 1))
const distance = (km: number) => formatDistance(km, locale.value)
const height = (station: Station) => station.elevation == null ? t('compare.honesty.heightUnknown') : t('compare.honesty.height', { height: Math.round(station.elevation) })
const difference = (entry: NearStation<Station>) => entry.heightDifference == null || entry.heightDifference === 0 ? '' : `${entry.heightDifference > 0 ? '+' : '−'}${Math.abs(entry.heightDifference)} m`

/** How far the station of the side is from the place: the station in use, which is the closest only where the reader has not chosen another */
const stationDistance = computed(() => {
  const place = props.place
  const station = props.station
  if (!place || !station || station.latitude == null || station.longitude == null)
    return closest.value?.distanceKm ?? 0
  return distanceKm(place, { latitude: station.latitude, longitude: station.longitude })
})

/** What the folded line names: the station, after the place it stands for where the reader chose one */
const foldedName = computed(() => {
  const name = props.station ? props.station.name ?? props.station.station_id : ''
  // a place stands with its station and how far that is: the years can move it
  if (estimated.value)
    return name
  return props.place && props.station ? `${props.place.name} (${name}, ${distance(stationDistance.value)})` : name
})
const summary = computed(() => {
  if (!props.place)
    return ''
  // a station the link names that is not in the list is the page's to say (`unknown`): no other station is named for the side
  if (props.unknown)
    return ''
  if (!nearest.value) {
    // the stations are on their way, or could not be loaded: the place gets its station when they are in
    if (props.failed)
      return t(props.source === 'dwd' ? 'compare.stationsFailed' : 'compare.ghcn.stationsFailed')
    return props.loading ? t('compare.stationsPending') : t(props.source === 'dwd' ? 'compare.noStationAtAll' : 'compare.ghcn.noStationAtAll', { place: props.place.name })
  }
  // the station in use is named whatever the reach: a reader who chose the nearest one beyond it has chosen it
  if (props.station && props.note?.kind === 'closer')
    return t(props.source === 'dwd' ? 'compare.placeCloser' : 'compare.ghcn.placeCloser', { place: props.place.name, station: stationShortLabel(props.station), distance: distance(stationDistance.value), closer: stationShortLabel(props.note.closer.station), closerDistance: distance(props.note.closer.distanceKm), from: props.note.from, to: props.note.to })
  if (props.station && props.note?.kind === 'wmo')
    return t('compare.ghcn.placeWmo', { place: props.place.name, station: stationShortLabel(props.station), distance: distance(stationDistance.value), closer: stationShortLabel(props.note.closer.station), closerDistance: distance(props.note.closer.distanceKm) })
  if (props.station && props.note?.kind === 'short')
    return t('compare.placeTooShort', { place: props.place.name, reach: PLACE_REACH_KM, station: stationShortLabel(props.station), distance: distance(stationDistance.value), from: props.note.from, to: props.note.to })
  if (props.station)
    return t('compare.placeClosest', { place: props.place.name, station: stationShortLabel(props.station), distance: distance(stationDistance.value) })
  if (!closest.value)
    return t(props.source === 'dwd' ? 'compare.noStationNear' : 'compare.ghcn.noStationNear', { reach: PLACE_REACH_KM, place: props.place.name, station: stationShortLabel(nearest.value.station), distance: distance(nearest.value.distanceKm) })
  return t('compare.placeClosest', { place: props.place.name, station: stationShortLabel(closest.value.station), distance: distance(closest.value.distanceKm) })
})

/** What the Save control keeps (GH-4793): the place where the side has one, else its station */
const saveDraft = computed(() => props.place ? draftOfTown(props.place) : props.station ? draftOfStation(props.station, network.value) : null)

const picker = useTemplateRef<{ choseByHand: () => void, told: () => string }>('picker')
// On a phone a side that is chosen folds to one line, so that the figures are not a screen away (GH-4871); a side with no station, and one just given a place,
// stands open
const narrow = useMediaQuery('(max-width: 639px)')
const expanded = ref(false)
// (a side with no estimate stays open, where why and the way back are)
const noEstimate = computed(() => estimated.value && !!props.estimate?.empty)
const folded = computed(() => narrow.value && !!props.station && !expanded.value && !noEstimate.value)
const foldedHeight = computed(() => estimated.value ? '' : props.station?.elevation == null ? t('compare.honesty.heightUnknown') : `${Math.round(props.station.elevation)} m`)

const root = useTemplateRef<HTMLElement>('root')
function focusIn(selector: string) {
  void nextTick(() => root.value?.querySelector<HTMLElement>(selector)?.focus())
}
function fold(open: boolean) {
  expanded.value = open
  focusIn(open ? 'button[aria-haspopup="listbox"]' : '[data-testid^="compare-change-"]')
}

function onPicked(picked: Station[]) {
  const folds = picked.length > 0 && narrow.value
  const before = picker.value?.told()
  // the side stays open until it is known whether the picker has something to say of the pick: it tells of one made by a position or a saved place only after it
  if (folds)
    expanded.value = true
  emit('pickStation', picked[0] ?? null)
  if (!folds)
    return
  void nextTick(() => {
    const after = picker.value?.told()
    if (!after || after === before)
      fold(false)
  })
}
function onPickedPlace(place: PlaceMatch) {
  // the stations near the place are chosen from under it
  expanded.value = true
  emit('pickPlace', place)
}

const methodItems = computed(() => [{ value: 'station' as const, label: t('compare.estimate.closest') }, { value: 'estimate' as const, label: t('compare.estimate.estimate') }])
/** The side stays open on a phone while the reader switches: the switch is in it */
function choose(method: 'station' | 'estimate', closest = false) {
  // chosen outside the picker: a position it is still waiting for is not used (GH-5229). A click on what is already chosen chooses nothing
  if (method !== (props.method ?? 'station'))
    picker.value?.choseByHand()
  expanded.value = true
  emit('method', method, closest)
}
/** The way back from no estimate: its button goes with it, so the focus goes to the switch */
function useClosest() {
  choose('station', true)
  focusIn('[data-testid="compare-way"] [aria-checked="true"]')
}
defineExpose({ useClosest })

const list = useTemplateRef<HTMLElement>('list')
/** A station chosen under the place: its button is gone for the badge, so the focus goes to its row, which a screen reader reads as the one in use */
function chooseNear(station: Station) {
  // chosen outside the picker: a position it is still waiting for is not used (GH-5229)
  picker.value?.choseByHand()
  emit('pickNear', station)
  void nextTick(() => list.value?.querySelector<HTMLElement>('[aria-current="true"]')?.focus())
}
</script>

<template>
  <section ref="root" :aria-labelledby="headingId" class="flex flex-col gap-3" :data-testid="`compare-side-${letter.toLowerCase()}`">
    <div v-if="folded" class="flex items-center gap-2" data-testid="compare-folded">
      <h3 :id="headingId" class="min-w-0 flex-1 text-sm">
        <CompareKey :side="letter" :name="foldedName" />
        {{ ' ' }}
        <span class="whitespace-nowrap text-muted">{{ foldedHeight }}</span>
      </h3>
      <UButton :label="t('compare.change')" :aria-label="t('compare.changeSide', { letter })" size="sm" color="neutral" variant="outline" :data-testid="`compare-change-${letter.toLowerCase()}`" @click="fold(true)" />
      <UButton
        v-if="removable" icon="i-ph-x" color="neutral" variant="ghost" size="sm" :aria-label="t('compare.removeSide', { letter })"
        :data-testid="`compare-remove-${letter.toLowerCase()}`" @click="emit('remove')"
      />
    </div>
    <div v-show="!folded" class="flex flex-col gap-3" :data-testid="`compare-side-${letter.toLowerCase()}-fields`">
      <div v-if="!folded" class="flex items-center gap-2">
        <h3 :id="headingId" class="flex-1 font-bold">
          <CompareKey :side="letter" :letter="false" :name="t('compare.sideHeading', { letter })" />
        </h3>
        <UButton v-if="narrow && station && !noEstimate" :label="t('compare.done')" size="sm" color="neutral" variant="outline" :data-testid="`compare-done-${letter.toLowerCase()}`" @click="fold(false)" />
        <UButton
          v-if="removable" icon="i-ph-x" color="neutral" variant="ghost" size="sm" :aria-label="t('compare.removeSide', { letter })"
          :data-testid="`compare-remove-${letter.toLowerCase()}`" @click="emit('remove')"
        />
      </div>
      <StationPicker
        ref="picker"
        tool="compare"
        :label="t('compare.pickerLabel', { letter })"
        :stations="stations"
        :selected="selected"
        :loading="loading"
        :error="failed"
        locate="list"
        :stand-for="standFor"
        :hold-map-center="source === 'ghcn'"
        :name-query="source === 'dwd' ? NAME_QUERY : undefined"
        :network="network"
        places
        :stations-label="t('place.stationsGroup')"
        @update:selected="onPicked"
        @update:place="onPickedPlace"
      />

      <p v-if="unknown" class="text-sm text-error" role="status" :data-testid="`compare-unknown-${letter.toLowerCase()}`">
        {{ t(source === 'dwd' ? 'compare.unknownStation' : 'compare.ghcn.unknownStation', { id: unknown }) }}
      </p>

      <div v-if="place" class="flex flex-col gap-2 rounded-lg border border-default p-3" :data-testid="`compare-place-${letter.toLowerCase()}`">
        <p class="flex flex-wrap items-baseline gap-x-2">
          <UIcon name="i-ph-map-pin" class="size-4 shrink-0 self-center text-primary-600 dark:text-primary-500" aria-hidden="true" />
          <span class="font-bold">{{ place.name }}</span>
          <span v-if="place.region" class="text-sm text-muted">{{ place.region }}</span>
          <SavePlace :draft="saveDraft" class="ms-auto self-center" />
        </p>
        <SegmentedControl
          v-if="source === 'dwd'" :model-value="method ?? 'station'" :options="methodItems" :label="t('compare.estimate.switchLabel', { place: place.name })" class="self-start" data-testid="compare-way"
          @update:model-value="choose($event)"
        />
        <CompareEstimate v-if="estimated" :place="place.name" :facts="estimate ?? null" :years="years ?? 0" @use-station="useClosest" />
        <p v-else class="text-sm" :class="closest ? 'text-muted' : 'text-toned'" role="status">
          {{ summary }}
        </p>
        <ul v-if="listed.length && !estimated" ref="list" class="flex flex-col divide-y divide-default" :aria-label="t(source === 'dwd' ? 'compare.nearLabel' : 'compare.ghcn.nearLabel', { place: place.name })">
          <li v-for="(entry, index) in listed" :key="entry.station.station_id" tabindex="-1" class="flex flex-col gap-1 py-2 text-sm focus-visible:outline-2" :aria-current="entry.station.station_id === station?.station_id ? 'true' : undefined">
            <span class="break-words font-medium">
              {{ stationShortLabel(entry.station) }}
              <span v-if="index === 0 && closest" class="ms-1 rounded-sm bg-elevated px-1.5 text-xs font-normal text-toned">{{ t('place.closestTag') }}</span>
            </span>
            {{ ' ' }}
            <span class="flex flex-wrap items-center gap-x-3 gap-y-1">
              <span class="tabular-nums text-muted">{{ distance(entry.distanceKm) }}</span>
              {{ ' ' }}
              <span class="tabular-nums text-muted">{{ height(entry.station) }}<template v-if="difference(entry)"> ({{ difference(entry) }})</template></span>
              {{ ' ' }}
              <UBadge v-if="entry.station.station_id === station?.station_id" color="primary" variant="subtle" size="md" class="ms-auto">
                {{ t('compare.inUse') }}
              </UBadge>
              <UButton
                v-else
                size="md"
                color="neutral"
                variant="outline"
                class="ms-auto"
                :label="t('compare.useStation')"
                :aria-label="t('compare.useStationOf', { station: stationShortLabel(entry.station), place: place.name })"
                @click="chooseNear(entry.station)"
              />
            </span>
          </li>
        </ul>
      </div>

      <div v-else-if="station" class="flex flex-wrap items-center gap-x-3 gap-y-2">
        <p class="min-w-0 text-sm text-muted" :data-testid="`compare-station-${letter.toLowerCase()}`">
          {{ stationShortLabel(station) }}<template v-if="station.region">
            {{ ', ' }}{{ station.region }}
          </template>{{ ', ' }}{{ height(station) }}
        </p>
        <SavePlace :draft="saveDraft" />
      </div>
    </div>
  </section>
</template>
