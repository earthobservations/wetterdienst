<script setup lang="ts">
import type { PlaceMatch } from '#shared/utils/places'
import type { HighlightMenu } from '~/composables/useReaderHighlight'
import type { NamedStation } from '~/composables/useStationNameSearch'
import { isPlaceQuery } from '#shared/utils/places'
import { PLACES_DEBOUNCE_MS } from '~/composables/usePlacesSearch'
import { STATION_NAME_DEBOUNCE_MS } from '~/composables/useStationNameSearch'
import { yearOf } from '~/utils/map-tool'
import { retryRow } from '~/utils/retry-row'

// A field that finds a place by its name (GH-3791), for a tool that takes a point and not a station (the Explorer's interpolation and summary): the places
// are OpenStreetMap's, asked for through the app's server as everywhere else (`usePlacesSearch`: from three letters, after a pause, never a position), with the
// credit under the list. It is a combobox (the menu of Nuxt UI, Reka's combobox): the field keeps the focus, the arrow keys move the option, Enter takes it,
// and a polite status says how many places there are. A place chosen is handed over (`pick`) and the field is empty again.
//
// With `stations` (GH-4663: the heavy rainfall, which is for Germany) the list has a second group, DWD's precipitation stations whose name matches
// (`useStationNameSearch`, the backend's own search by name, closed stations too: only the position matters), and a station chosen is handed over
// (`pickStation`). The two are asked for apart: where the search of places fails, times out or is switched off, the stations still answer and the row
// of the places says so (and the polite status), instead of the whole list being the failure.
const props = defineProps<{
  /** The visible label of the field */
  label: string
  /** Whether DWD's precipitation stations are a group of the list */
  stations?: boolean
  /** What the line under the field says, where the field fills in no coordinates */
  help?: string
  /** Whether the field shows its placeholder again after a pick, where the tool shows what was picked elsewhere and may remove it */
  empties?: boolean
}>()
const emit = defineEmits<{ pick: [place: PlaceMatch], pickStation: [station: NamedStation] }>()

const { t } = useI18n()
const term = ref('')
const { places, current: placesCurrent, failed, pending, off, retry } = usePlacesSearch(term)
const { stations: stationsFound, current: stationsCurrent, failed: stationsFailed, pending: stationsPending } = useStationNameSearch(term, { enabled: () => !!props.stations })

const typed = computed(() => term.value.trim())
const placeholder = computed(() => t(props.stations ? 'place.fieldPlaceholderStations' : 'place.fieldPlaceholder'))
const STATION_PREFIX = 'station:'
/** A station whose record ended more than a year ago has stopped: the list lags a running station by days, up to two months */
const YEAR_MS = 365 * 86_400_000
function stationDescription(station: NamedStation) {
  const end = station.end_timestamp ? Date.parse(station.end_timestamp) : Number.NaN
  const ended = !Number.isNaN(end) && Date.now() - end > YEAR_MS ? t('shell.stationEnded', { year: yearOf(station.end_timestamp) }) : null
  return [station.region, t('place.stationId', { id: station.station_id }), ended].filter(Boolean).join(' · ')
}

// the answer of the text before stays in the list until the next one is there (a list that goes with every key flickers), and is no choice: its rows are disabled,
// which the arrow keys and Enter skip, so that Enter, pressed within the pause after a text that was typed over, takes no place of the text before (GH-4775)
// and, as the stations below, gone at once with a text that is no name any more (a position, two letters)
const placeItems = computed(() => !isPlaceQuery(term.value)
  ? []
  : places.value.map(place => ({
      label: place.name,
      description: [t(`shell.placeKinds.${place.kind}`), place.region].filter(Boolean).join(' · '),
      value: place.id,
      icon: 'i-ph-map-pin',
      disabled: !placesCurrent.value,
    })))
// the stations of the text before are gone with a text that is no name any more (a position, two letters), at once and not a pause later
const stationItems = computed(() => !props.stations || !isPlaceQuery(term.value)
  ? []
  : stationsFound.value.map(station => ({
      label: station.name ?? station.station_id,
      description: stationDescription(station),
      value: `${STATION_PREFIX}${station.station_id}`,
      icon: 'i-ph-drop',
      disabled: !stationsCurrent.value,
    })))

// With stations the items are two groups (an array of arrays, as the menu takes them), each a `role="group"` labelled by its own heading, as the station
// picker has it. The list is short (five of each at most), so it is not virtualised, which a heading needs to be valid. Each group is there for any text
// that can be a name, and has a row that says what it is doing or why it has nothing (looking, unavailable, nothing found, as a row that cannot be chosen),
// so that the places, which come last and may fail, do not move the stations under the pointer.
const debouncedPlaces = refDebounced(typed, PLACES_DEBOUNCE_MS)
const debouncedStations = refDebounced(typed, STATION_NAME_DEBOUNCE_MS)
const wantsName = computed(() => !!props.stations && isPlaceQuery(typed.value))
/** Whether the places are being asked for, or are about to be (the search waits a moment after the last key) */
const placesBusy = computed(() => pending.value || debouncedPlaces.value !== typed.value)
const stationsBusy = computed(() => stationsPending.value || debouncedStations.value !== typed.value)
/** A row of a group that is no choice, as high as a place or a station (two lines: 3.25 rem), so that the row that takes its place moves nothing under it */
const statusRow = (label: string, icon: string) => ({ label, value: '', icon, disabled: true, ui: { item: 'min-h-[3.25rem]' }, description: '' })
const placesRows = computed(() => {
  if (placeItems.value.length)
    return placeItems.value
  // switched off is told before looking: a search that is not made is never "looking for places"
  if (off.value)
    return [statusRow(t('place.searchOff'), 'i-ph-prohibit')]
  if (placesBusy.value)
    return [statusRow(t('ask.placeSearching'), 'i-ph-circle-notch')]
  return [failed.value ? statusRow(t('place.placesUnavailable'), 'i-ph-warning') : statusRow(t('shell.searchEmpty'), 'i-ph-magnifying-glass')]
})

const menu = useTemplateRef<HighlightMenu>('menu')
const open = ref(false)
const { highlightFirst, startOver } = useReaderHighlight(menu, { text: term, open, awaiting: () => placeItems.value.some(item => item.disabled) })

// places that could not be searched (a failure, or a request that ran out of time, GH-4829) have a Retry: a row of the list, the one thing to choose where there are
// no stations, which the arrow keys reach and Enter takes; it keeps the list open. The row comes last, so that Enter goes to a station where there is one.
const placesDown = computed(() => failed.value && placesCurrent.value && !off.value && isPlaceQuery(term.value))
const retryRows = computed(() => placesDown.value ? [retryRow(t('common.retry'), pending.value, retry, () => startOver())] : [])
const stationsRows = computed(() => {
  if (stationItems.value.length)
    return stationItems.value
  if (stationsBusy.value)
    return [statusRow(t('place.searchingStations'), 'i-ph-circle-notch')]
  return [stationsFailed.value ? statusRow(t('place.searchFailed'), 'i-ph-warning') : statusRow(t('shell.searchEmpty'), 'i-ph-magnifying-glass')]
})
const items = computed(() => !props.stations
  ? placesDown.value ? [...placesRows.value, ...retryRows.value] : placeItems.value
  : wantsName.value
    ? [
        [{ type: 'label' as const, label: t('shell.placesGroup') }, ...placesRows.value],
        [{ type: 'label' as const, label: t('place.stationsGroup') }, ...stationsRows.value],
        ...(retryRows.value.length ? [retryRows.value] : []),
      ]
    : [])

// the field shows nothing chosen: the place chosen is shown by the tool, under it. A pick is judged by the answers of the text it was made in, so the text is cleared
// here, once the pick is read, and not by the menu (`reset-search-term-on-select` is off): Nuxt UI 4.13 clears it before it hands the pick on
const model = computed({
  // `null` is a value of the field's own, which holds it empty; with `undefined` the menu keeps what was picked
  get: () => (props.empties ? null : undefined) as typeof placeItems.value[number] | undefined,
  set: (item: typeof placeItems.value[number] | undefined) => {
    if (item?.value.startsWith(STATION_PREFIX)) {
      const station = stationsCurrent.value ? stationsFound.value.find(found => `${STATION_PREFIX}${found.station_id}` === item.value) : undefined
      if (station) {
        emit('pickStation', station)
        term.value = ''
      }
      return
    }
    const match = placesCurrent.value ? places.value.find(place => place.id === item?.value) : undefined
    if (match) {
      emit('pick', match)
      term.value = ''
    }
  },
})

/** Where there are stations, why places are not in the list: the row of the places has it, and the polite status says it too (once the places are asked) */
const placesNote = computed(() => {
  if (!wantsName.value || placesBusy.value)
    return ''
  if (off.value)
    return t('place.searchOff')
  return failed.value ? t('place.placesUnavailable') : ''
})
/** That the stations could not be searched, said in the polite status where they are no longer asked */
const stationsNote = computed(() => wantsName.value && !stationsBusy.value && stationsFailed.value ? t('place.searchFailed') : '')
/** Why the list is empty, in the words of the list */
const emptyText = computed(() => {
  // with stations the groups say the rest themselves: the list is empty only where the text cannot be a name
  if (props.stations)
    return t('place.typeHint')
  if (off.value)
    return t('place.searchOff')
  if (!isPlaceQuery(typed.value))
    return t('place.typeHint')
  if (failed.value)
    return t('shell.placesFailed')
  return pending.value ? t('ask.placeSearching') : t('shell.searchEmpty')
})

/**
 * The room of the open list. Nuxt UI caps the content of a select menu at 15 rem (`max-h-[min(15rem,var(--reka-combobox-content-available-height))]`, the
 * search box and the credit included), which shows one place and one station: nothing clipped it, the popover is drawn outside the card. With two groups it has
 * room for about eight rows, and never more than the window leaves under the field (`--reka-combobox-content-available-height`, Reka's own measure, so that on a
 * phone the list stays inside the screen and the field is not covered). The field of the places alone keeps the default.
 */
const menuUi = computed(() => props.stations ? { content: 'max-h-[min(36rem,var(--reka-combobox-content-available-height,36rem))]' } : undefined)

// the rows that are a choice: the greyed rows of the text before are no result of this text (GH-4775)
const count = computed(() => [...placeItems.value, ...stationItems.value].filter(item => !item.disabled).length)
// what a screen reader is told, a moment after the last key. With stations: how many places and stations the text has, once the places are asked (they are the slow
// ones, so a station search that is still on does not hold the count back), and which of the two could not be searched; where nothing was found because one of them
// could not be searched, no count is told, which would sound like "0 results"
const announced = refDebounced(computed(() => {
  if (!isPlaceQuery(typed.value))
    return ''
  if (!props.stations)
    // nothing while the greyed places of the text before are listed: its own are being searched, which no "0 results" should say (GH-4775)
    return pending.value || placeItems.value.some(item => item.disabled) ? '' : failed.value ? t('shell.placesFailed') : t('shell.resultsCount', count.value)
  // nothing is told while the greyed stations of the text before are listed either: its own are being searched (GH-4775)
  if (placesBusy.value || stationItems.value.some(item => item.disabled))
    return ''
  const notes = [placesNote.value, stationsNote.value].filter(Boolean)
  // the notes are sentences: the count, where it is told, is one too
  return [count.value > 0 || !notes.length ? `${t('shell.resultsCount', count.value)}${notes.length ? '.' : ''}` : '', ...notes].filter(Boolean).join(' ')
}), 600)

// The first result is the one Enter takes: Reka highlights the first item when the list goes from none to some, but here the rows that say "looking" or
// "unavailable" are items too (they cannot be chosen, and the arrow keys and Enter skip them), and so are the rows of the text before (GH-4775: disabled until the
// answer of the text now is there), so the list is never none. Where a result comes that can be chosen, the first one is highlighted, unless the reader has put the
// highlight somewhere: the arrow keys and the pointer are told (`useReaderHighlight`, GH-4815, GH-4821: where the stations answered first and the reader arrowed to one
// of them, the places that arrive do not take the highlight back). While the greyed places of the text before are listed, Enter takes nothing the reader has not moved to.
const choices = computed(() => items.value.flat().map(item => 'value' in item && !item.disabled ? item.value : '').filter(Boolean).join('\n'))
watch(choices, (now) => {
  if (now)
    void highlightFirst()
}, { flush: 'post' })
</script>

<template>
  <UFormField :label="label" :help="help ?? t(stations ? 'place.fieldHelpStations' : 'place.fieldHelp')">
    <USelectMenu
      ref="menu"
      v-model="model"
      v-model:search-term="term"
      v-model:open="open"
      :items="items"
      :ignore-filter="true"
      :reset-search-term-on-select="false"
      :search-input="{ placeholder }"
      :placeholder="placeholder"
      :ui="menuUi"
      color="primary"
      class="w-full"
      data-testid="place-field"
    >
      <template #empty>
        {{ emptyText }}
      </template>
      <template #content-bottom>
        <PlacesCredit v-if="placeItems.length" class="border-t border-default px-3 py-2" />
      </template>
    </USelectMenu>
    <p class="sr-only" role="status" aria-live="polite" data-testid="place-field-results">
      {{ announced }}
    </p>
  </UFormField>
</template>
