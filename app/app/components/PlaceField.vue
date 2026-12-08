<script setup lang="ts">
import type { PlaceMatch } from '#shared/utils/places'
import type { NamedStation } from '~/composables/useStationNameSearch'
import { isPlaceQuery } from '#shared/utils/places'
import { yearOf } from '~/utils/map-tool'

// A field that finds a place by its name (GH-3791), for a tool that takes a point and not a station (the Explorer's interpolation and summary): the places
// are OpenStreetMap's, asked for through the app's server as everywhere else (`usePlacesSearch`: from three letters, after a pause, never a position), with the
// credit under the list. It is a combobox (the menu of Nuxt UI, Reka's combobox): the field keeps the focus, the arrow keys move the option, Enter takes it,
// and a polite status says how many places there are. A place chosen is handed over (`pick`) and the field is empty again.
//
// With `stations` (GH-4663: the heavy rainfall, which is for Germany) the list has a second group, DWD's precipitation stations whose name matches
// (`useStationNameSearch`, the backend's own search by name, closed stations too: only the position matters), and a station chosen is handed over
// (`pickStation`). The two are asked for apart: where the search of places fails, times out or is switched off, the stations still answer and a note
// under the list says so, instead of the whole list being the failure.
const props = defineProps<{
  /** The visible label of the field */
  label: string
  /** Whether DWD's precipitation stations are a group of the list */
  stations?: boolean
}>()
const emit = defineEmits<{ pick: [place: PlaceMatch], pickStation: [station: NamedStation] }>()

const { t } = useI18n()
const term = ref('')
const { places, failed, pending, off } = usePlacesSearch(term)
const { stations: stationsFound, failed: stationsFailed, pending: stationsPending } = useStationNameSearch(term, { enabled: () => !!props.stations })

const STATION_PREFIX = 'station:'
/** A station whose record ended more than a year ago has stopped: the list lags a running station by days, up to two months */
const YEAR_MS = 365 * 86_400_000
function stationDescription(station: NamedStation) {
  const end = station.end_timestamp ? Date.parse(station.end_timestamp) : Number.NaN
  const ended = !Number.isNaN(end) && Date.now() - end > YEAR_MS ? t('shell.stationEnded', { year: yearOf(station.end_timestamp) }) : null
  return [station.region, t('place.stationId', { id: station.station_id }), ended].filter(Boolean).join(' · ')
}

const placeItems = computed(() => places.value.map(place => ({
  label: place.name,
  description: [t(`shell.placeKinds.${place.kind}`), place.region].filter(Boolean).join(' · '),
  value: place.id,
  icon: 'i-ph-map-pin',
})))
// the stations of the text before are gone with a text that is no name any more (a position, two letters), at once and not a pause later
const stationItems = computed(() => !props.stations || !isPlaceQuery(term.value)
  ? []
  : stationsFound.value.map(station => ({
      label: station.name ?? station.station_id,
      description: stationDescription(station),
      value: `${STATION_PREFIX}${station.station_id}`,
      icon: 'i-ph-drop',
    })))

// With stations the items are two groups (an array of arrays, as the menu takes them), each a `role="group"` labelled by its own heading, as the station
// picker has it. The list is short (five of each at most), so it is not virtualised, which a heading needs to be valid.
const items = computed(() => props.stations
  ? [
      ...(placeItems.value.length ? [[{ type: 'label' as const, label: t('shell.placesGroup') }, ...placeItems.value]] : []),
      ...(stationItems.value.length ? [[{ type: 'label' as const, label: t('place.stationsGroup') }, ...stationItems.value]] : []),
    ]
  : placeItems.value)

// the field shows nothing chosen: the place chosen is shown by the tool, under it
const model = computed({
  get: () => undefined as typeof placeItems.value[number] | undefined,
  set: (item: typeof placeItems.value[number] | undefined) => {
    if (item?.value.startsWith(STATION_PREFIX)) {
      const station = stationsFound.value.find(found => `${STATION_PREFIX}${found.station_id}` === item.value)
      if (station)
        emit('pickStation', station)
      return
    }
    const match = places.value.find(place => place.id === item?.value)
    if (match)
      emit('pick', match)
  },
})

const typed = computed(() => term.value.trim())
const asking = computed(() => pending.value || (!!props.stations && stationsPending.value))
/** Where there are stations, why places are not in the list: the note under it, which says that the stations are what there is */
const note = computed(() => {
  if (!props.stations || !isPlaceQuery(typed.value) || asking.value)
    return ''
  if (off.value)
    return t('place.searchOff')
  return failed.value ? t('place.placesUnavailable') : ''
})
/** Why the list is empty, in the words of the list */
const emptyText = computed(() => {
  if (props.stations) {
    if (!isPlaceQuery(typed.value))
      return t('place.typeHint')
    if (asking.value)
      return t('ask.placeSearching')
    // "nothing found" is not told where a search that could not be made might have found something
    return stationsFailed.value || (failed.value && !placeItems.value.length) ? t('place.searchFailed') : t('shell.searchEmpty')
  }
  if (off.value)
    return t('place.searchOff')
  if (!isPlaceQuery(typed.value))
    return t('place.typeHint')
  if (failed.value)
    return t('shell.placesFailed')
  return pending.value ? t('ask.placeSearching') : t('shell.searchEmpty')
})

const count = computed(() => placeItems.value.length + stationItems.value.length)
// what a screen reader is told: how many places and stations the text has, and the note where the places could not be asked, a moment after the last key
const announced = refDebounced(computed(() => {
  if (!isPlaceQuery(typed.value) || asking.value)
    return ''
  if (props.stations)
    return note.value ? `${t('shell.resultsCount', count.value)}. ${note.value}` : t('shell.resultsCount', count.value)
  return failed.value ? t('shell.placesFailed') : t('shell.resultsCount', places.value.length)
}), 600)
</script>

<template>
  <UFormField :label="label" :help="t('place.fieldHelp')">
    <USelectMenu
      v-model="model"
      v-model:search-term="term"
      :items="items"
      :ignore-filter="true"
      :search-input="{ placeholder: t('place.fieldPlaceholder') }"
      :placeholder="t('place.fieldPlaceholder')"
      color="primary"
      class="w-full"
      data-testid="place-field"
    >
      <template #empty>
        {{ emptyText }}
      </template>
      <template #content-bottom>
        <p v-if="note" class="border-t border-default px-3 py-2 text-sm text-muted" data-testid="place-field-note">
          {{ note }}
        </p>
        <PlacesCredit v-if="placeItems.length" class="border-t border-default px-3 py-2" />
      </template>
    </USelectMenu>
    <p class="sr-only" role="status" aria-live="polite" data-testid="place-field-results">
      {{ announced }}
    </p>
  </UFormField>
</template>
