<script setup lang="ts">
import type { TableColumn } from '@nuxt/ui'
import type { Station } from '#shared/types/api'
import type { DataSettings } from '~/types/data-settings.type'
import type { ParameterSelectionState } from '~/types/parameter-selection-state.type'
import type { StationMode, StationSelectionState } from '~/types/station-selection-state.type'
import type { FittingWindow } from '~/utils/row-window'
import DataViewer from '~/components/DataViewer.vue'
import DateRangeSelector from '~/components/DateRangeSelector.vue'
import InterpolationSummarySelection from '~/components/InterpolationSummarySelection.vue'
import LoadingProgress from '~/components/LoadingProgress.vue'
import ParameterSelection from '~/components/ParameterSelection.vue'
import StationSelection from '~/components/StationSelection.vue'
import ToolExamples from '~/components/ToolExamples.vue'
import { STATION_DISTANCE_DEFAULTS } from '~/types/data-settings.type'
import { comparePath, MAX_SIDES, MIN_SIDES } from '~/utils/compare-link'
import { addressSettings, selectedRadii, settingsAddress } from '~/utils/explorer-address'
import { recordsWithinFiles, startWithinFiles } from '~/utils/file-window'
import { placeOfQuery } from '~/utils/place-link'
import { defaultRange, HIGH_RESOLUTION_MAX_VALUES, lastDaysRange, listRecords, spanWindow } from '~/utils/row-window'
import { MAX_STATION_DISTANCE, serverDataSettings } from '~/utils/server-settings'
import { TOUR_FETCH_SCOPE } from '~/utils/tour-scope'
import { requestUnitTargets } from '~/utils/unit-targets'

// The tour's own copy of the tool (GH-5035): it starts from the example in place of the address, writes no address, and
// asks for its lists under keys of its own, so that the reader's tool beside it keeps what it holds
const props = defineProps<{
  /** The query of the example the tour shows, as a shared link has it */
  example?: Record<string, string>
  /** What the lists of this copy are asked for under */
  fetchScope?: string
}>()
const emit = defineEmits<{
  /** Whether a place is chosen, so that there is a result where the empty area was */
  selection: [chosen: boolean]
  /** The reader presses "Show me how" */
  tour: []
}>()
const { t, te } = useI18n()
const localePath = useAppLocalePath()
// the number fields format and parse in the language's tag (`de-LU` for `lb`, which Chrome has no data for): Nuxt UI gives
// them the bare code (GH-4037)
const formatLanguage = useFormatLanguage()

const stationTableColumns = computed<TableColumn<Station>[]>(() => [
  { accessorKey: 'station_id', header: t('stationTable.stationId') },
  { accessorKey: 'name', header: t('stationTable.name') },
  { accessorKey: 'region', header: t('stationTable.region') },
  { accessorKey: 'latitude', header: t('stationTable.latitude') },
  { accessorKey: 'longitude', header: t('stationTable.longitude') },
  { accessorKey: 'start_timestamp', header: t('stationTable.startDate') },
  { accessorKey: 'end_timestamp', header: t('stationTable.endDate') },
])

const route = useRoute()
const router = useRouter()

// the copy is made anew for another example, so this is read once
const initialQuery: Record<string, any> = props.example ?? route.query
provide(TOUR_FETCH_SCOPE, props.fetchScope)

function stationIdsFromQuery(q: Record<string, any>): string[] {
  return q.stations ? q.stations.toString().split(',').filter(Boolean) : []
}

function modeFromQuery(q: Record<string, any>): StationMode {
  if (q.mode === 'interpolation')
    return 'interpolation'
  if (q.mode === 'summary')
    return 'summary'
  return 'station'
}

function fromQuery(q: Record<string, any>): ParameterSelectionState {
  return {
    selection: {
      provider: q.provider?.toString(),
      network: q.network?.toString(),
      resolution: q.resolution?.toString() as Resolution | undefined,
      dataset: q.dataset?.toString(),
      parameters: q.parameters
        ? q.parameters.toString().split(',').filter(Boolean)
        : [],
    },
  }
}

function toQuery(
  paramSel: ParameterSelectionState,
  stationSel: StationSelectionState,
  linkedStationId?: string,
  linkedStationIds: string[] = [],
): Record<string, string> {
  const q: Record<string, string> = {}
  if (paramSel.selection.provider)
    q.provider = paramSel.selection.provider
  if (paramSel.selection.network)
    q.network = paramSel.selection.network
  if (paramSel.selection.resolution)
    q.resolution = paramSel.selection.resolution
  if (paramSel.selection.dataset)
    q.dataset = paramSel.selection.dataset
  // those a link asked for, while the dataset they are for is still to be chosen
  const parameters = paramSel.selection.parameters.length ? paramSel.selection.parameters : paramSel.selection.wanted ?? []
  if (parameters.length)
    q.parameters = parameters.join(',')
  q.mode = stationSel.mode
  // The stations, in every mode (GH-4790): the picker is on screen in the station mode only, and a link opened
  // in another mode, or a switch to it, must not lose them. Those still waiting to be restored (the picker has
  // not answered its list yet, or is not mounted) are written as they came, until a selection takes their place
  if (stationSel.selection.stations.length) {
    q.stations = stationSel.selection.stations.map(s => s.station_id).join(',')
  }
  else if (linkedStationIds.length) {
    q.stations = linkedStationIds.join(',')
  }
  if (stationSel.mode === 'interpolation' || stationSel.mode === 'summary') {
    q.interpolationSource = stationSel.interpolation.source
    if (stationSel.interpolation.source === 'manual') {
      if (stationSel.interpolation.latitude !== undefined)
        q.lat = stationSel.interpolation.latitude.toString()
      if (stationSel.interpolation.longitude !== undefined)
        q.lon = stationSel.interpolation.longitude.toString()
      // the place the coordinates are the position of (GH-3791), so that a shared link shows it without asking the search of places again
      if (stationSel.interpolation.place) {
        q.placeName = stationSel.interpolation.place.name
        if (stationSel.interpolation.place.region)
          q.placeRegion = stationSel.interpolation.place.region
      }
    }
    else if (stationSel.interpolation.station) {
      q.interpolationStation = stationSel.interpolation.station.station_id
    }
    // the link's station, not yet restored: written as it came rather than dropped (GH-2392)
    else if (linkedStationId) {
      q.interpolationStation = linkedStationId
    }
    // outside the branch: the box is shown for either source and sent for either, and an elevation
    // the user typed over a station's is theirs rather than the station's, and the station restored
    // from the link keeps it
    if (stationSel.interpolation.elevation !== undefined)
      q.elevation = stationSel.interpolation.elevation.toString()
  }
  if (stationSel.dateRange.startDate)
    q.startDate = stationSel.dateRange.startDate
  if (stationSel.dateRange.endDate)
    q.endDate = stationSel.dateRange.endDate
  return q
}

// The shape and the two switches written, whatever they are: one left out is read back as the server's default, which
// may not be the value the link was copied with (GH-2359). The other settings are written where they are not the
// server's own (`settingsAddress`, GH-4842)
function dataSettingsToQuery(settings: DataSettings): Record<string, string> {
  return {
    // the names and units are the app settings', and are not in the address, except where a link that carried
    // them still holds them (GH-3878): a link keeps the meaning it was shared with, and one without them follows the
    // app settings of whoever opens it
    ...(settings.humanize === undefined ? {} : { humanize: String(settings.humanize) }),
    ...(settings.convertUnits === undefined ? {} : { convertUnits: String(settings.convertUnits) }),
    shape: settings.shape,
    skipEmpty: String(settings.skipEmpty),
    dropNulls: String(settings.dropNulls),
  }
}

const parameterSelectionState = ref<ParameterSelectionState>(fromQuery(initialQuery))
function numberFromQuery(value: unknown): number | undefined {
  // a repeated key arrives as an array, and `1e400` parses to Infinity, which travels back into
  // the URL and on to the API as a number no answer can be given for
  const first = Array.isArray(value) ? value[0] : value
  const parsed = Number.parseFloat(String(first ?? ''))
  return Number.isFinite(parsed) ? parsed : undefined
}

const stationSelectionState = ref<StationSelectionState>({
  mode: modeFromQuery(initialQuery),
  selection: { stations: [] },
  interpolation: {
    source: (initialQuery.interpolationSource as 'manual' | 'station') || 'manual',
    // read back what `toQuery` writes for a point given by coordinates, so a shared link
    // reproduces the answer it was copied from. A point given by a station is written as an id,
    // which the picker restores (see `initialInterpolationStationId`)
    latitude: numberFromQuery(initialQuery.lat),
    longitude: numberFromQuery(initialQuery.lon),
    elevation: numberFromQuery(initialQuery.elevation),
    // the place the link names for the coordinates (GH-3791): only for a point given by coordinates
    place: initialQuery.interpolationSource === 'station' ? undefined : placeOfQuery(initialQuery) ?? undefined,
  },
  dateRange: {
    startDate: initialQuery.startDate?.toString(),
    endDate: initialQuery.endDate?.toString(),
  },
})
// Who the date range belongs to (GH-3457). The page starts it for a selection whose whole record is more
// than the server sends as one answer: the newest window that fits, with a note that says so
// (`defaultWindow`). The rule, in one place:
// - dates the user typed or picked, or applied from a refusal, are theirs (`rangeEdited`) and are never
//   written over, whatever the selection does after, and a link that carries dates is theirs as well;
// - a range the user cleared stays cleared (`rangeCleared`, in the link as `range=all`) while the
//   selection stays within one dataset, so that asking for everything is a choice that is kept;
// - otherwise the range is the page's, and is worked out again each time the stations, parameters,
//   shape or the server's limits change: it may move, shrink, or go empty where the whole record fits.
// A different dataset (provider, network, resolution, dataset) starts over, as it empties the stations.
const rangeEdited = ref(Boolean(initialQuery.startDate || initialQuery.endDate))
const rangeCleared = ref(initialQuery.range === 'all' && !rangeEdited.value)
// whether a required date that is missing is said (GH-4868)
const showRequired = ref(false)
// the dates are the last days the page filled in, where no station says when its record begins: said under the fields, as they are no choice of the reader's
const datesFilled = ref(false)
// the window the page chose and the user has not touched: what the note under the date fields says
const defaultWindow = ref<Pick<FittingWindow, 'unit' | 'count'> | null>(null)
const serverLimits = useServerLimits()

const initialStationIds = ref<string[]>(stationIdsFromQuery(initialQuery))
// The station the link names as the point (GH-2392). It has to be fetched before it can be
// selected, which the picker does with its list, as `initialStationIds` is restored in station
// mode; restored, it names its own position, and the elevation stays the link's. Until the list has
// answered, and when it fails, the id is kept in the link. A list without it, or with it but without
// a position, which the picker does not offer, leaves the point unset, and the id leaves the link
const initialInterpolationStationId = ref<string | undefined>(
  initialQuery.interpolationSource === 'station' && typeof initialQuery.interpolationStation === 'string'
    ? initialQuery.interpolationStation || undefined
    : undefined,
)

// DWD DMO's `icon` is published as two runs, and which one is read is the request's `lead_time`
// (GH-2227): the short run (the backend's default) carries the 1-hourly precipitation, radiation and
// snow, the long one the 3-hourly ones in their place, and a parameter the run does not carry is
// refused. `icon_eu` publishes only the short run, so the choice is offered for `icon` alone, and it
// is sent, and kept in the URL, only where it is offered
type LeadTime = 'short' | 'long'
const leadTime = ref<LeadTime>(initialQuery.leadTime === 'long' ? 'long' : 'short')
const offersLeadTime = computed(() => {
  const { provider, network, dataset } = parameterSelectionState.value.selection
  return provider === 'dwd' && network === 'dmo' && dataset === 'icon'
})
const selectedLeadTime = computed(() => offersLeadTime.value ? leadTime.value : undefined)
const leadTimeOptions = computed(() => [
  { value: 'short' as const, label: t('explorer.leadTimeShort') },
  { value: 'long' as const, label: t('explorer.leadTimeLong') },
])

// Data settings: wetterdienst's defaults, the server's in their place once it reports them, and the
// link's over both. The names and units are not among them: they are the app settings', and a link's `humanize` and
// `convertUnits` override them for this view only where they differ (see `applyLinkChoices`, GH-3878)
const startingSettings = ref<DataSettings>({
  shape: 'long',
  skipEmpty: false,
  skipThreshold: 0.95,
  skipCriteria: 'min',
  dropNulls: true,
  useNearbyStationDistance: 1.0,
  stationDistanceHomogeneous: STATION_DISTANCE_DEFAULTS.homogeneous,
  stationDistanceHeterogeneous: STATION_DISTANCE_DEFAULTS.heterogeneous,
  useStationDistancePerParameter: {},
})
const settingsFromLink: Partial<DataSettings> = addressSettings(initialQuery)
// What the link carries of the names and the conversion, read now: the address is rewritten as the page's state settles
const linkChoices = {
  humanize: initialQuery.humanize == null ? undefined : initialQuery.humanize.toString() === 'true',
  convertUnits: initialQuery.convertUnits == null ? undefined : initialQuery.convertUnits.toString() === 'true',
}
const { settings: appSettings, seeded } = useSettings()
const shapeFromLink = initialQuery.shape?.toString()
if (shapeFromLink === 'long' || shapeFromLink === 'wide')
  settingsFromLink.shape = shapeFromLink
if (initialQuery.skipEmpty != null)
  settingsFromLink.skipEmpty = initialQuery.skipEmpty.toString() === 'true'
if (initialQuery.dropNulls != null)
  settingsFromLink.dropNulls = initialQuery.dropNulls.toString() !== 'false'
const dataSettings = ref<DataSettings>({ ...structuredClone(toRaw(startingSettings.value)), ...settingsFromLink })

// The names and the conversion a link carries are an override of the app settings only where they differ from them
// (GH-3878): an address the page wrote before wrote both at any value, `humanize=true&convertUnits=true` in nearly
// every one, which is no choice of the link's. One that is no override leaves the address, so that the page read again
// from it (a visit to the settings and back) is not given a choice that was never the link's. A first visit's settings
// are compared once the server has answered for the app settings, so that a link is held against the values they start
// from, not against the app's defaults.
function applyLinkChoices() {
  const app = { humanize: appSettings.value.friendlyLabels, convertUnits: appSettings.value.convertUnits }
  for (const key of ['humanize', 'convertUnits'] as const) {
    if (linkChoices[key] !== undefined && linkChoices[key] !== app[key])
      dataSettings.value[key] = linkChoices[key]
  }
  const { humanize: _humanize, convertUnits: _convertUnits, ...rest } = router.currentRoute.value.query
  const kept = {
    ...(dataSettings.value.humanize === undefined ? {} : { humanize: String(dataSettings.value.humanize) }),
    ...(dataSettings.value.convertUnits === undefined ? {} : { convertUnits: String(dataSettings.value.convertUnits) }),
  }
  // the address as it is now: the watcher drops these keys once the selection has settled, and the reader may have left
  if (route.query.humanize != null || route.query.convertUnits != null)
    void router.replace({ query: { ...rest, ...kept } }).catch(() => {})
}
// the example names no choice of the names or the units, and the address is not this copy's to tidy
if (!props.example) {
  if (appSettings.value.seededFromServer)
    applyLinkChoices()
  else
    void seeded.then(applyLinkChoices)
}

// The readable names, the unit conversion and the unit targets are the app settings' (GH-3878): `DataViewer` reads
// them for each request, and the Explorer says here what they are, with a link to the page that changes them.

// the name of a unit in the catalog (`units.degree_celsius`) ends in its symbol, "Degrees Celsius (°C)": the symbol is
// what the summary line writes, the unit's name as it is where the catalog has no symbol for one
function unitSymbolOf(unit: string): string {
  if (!te(`units.${unit}`))
    return unit
  const label = t(`units.${unit}`)
  return /\(([^)]+)\)\s*$/.exec(label)?.[1] ?? label
}

// What the next request asks for, as the settings line tells it: the link's own choice where it brought one, else
// the app settings'
const effectiveNames = computed(() => dataSettings.value.humanize ?? appSettings.value.friendlyLabels)
const effectiveConvert = computed(() => dataSettings.value.convertUnits ?? appSettings.value.convertUnits)
const settingsSummary = computed(() => {
  const targets = requestUnitTargets(appSettings.value.units)
  const units = ['temperature', 'pressure', 'speed'].map(type => unitSymbolOf(targets[type]!)).join(', ')
  return [
    effectiveNames.value ? t('explorer.settingsNamesOn') : t('explorer.settingsNamesOff'),
    effectiveConvert.value ? t('explorer.settingsUnitsOn', { units }) : t('explorer.settingsUnitsOff'),
  ].join(' · ')
})
// a link of an earlier version of the page, or one shared from it, names the choice itself (see `settingsFromLink`)
const linkOverridesSettings = computed(() => dataSettings.value.humanize !== undefined || dataSettings.value.convertUnits !== undefined)
function useAppSettings() {
  dataSettings.value.humanize = undefined
  dataSettings.value.convertUnits = undefined
}

// the settings the user has changed, ever: one changed and changed back is still theirs. The
// server's, written by `seedSettings`, are not
const changedSettings = new Set<keyof DataSettings>()
let seeding = false
watch(() => ({ ...dataSettings.value }), (now, before) => {
  if (seeding)
    return
  for (const key of Object.keys(now) as (keyof DataSettings)[]) {
    if (now[key] !== before[key])
      changedSettings.add(key)
  }
  if (now.shape !== before.shape)
    void reseedForShape(now.shape)
}, { flush: 'sync' })

/**
 * Each of `reported` in place of a setting the user has not changed and the link does not name, or
 * names but `overLink` holds.
 */
function seedSettings(reported: Partial<DataSettings>, overLink?: ReadonlySet<keyof DataSettings>) {
  const settings: Partial<Record<keyof DataSettings, unknown>> = dataSettings.value
  seeding = true
  for (const key of Object.keys(reported) as (keyof DataSettings)[]) {
    if ((!(key in settingsFromLink) || overLink?.has(key)) && !changedSettings.has(key))
      settings[key] = reported[key]
  }
  seeding = false
}

// whether `startingSettings` are the server's: until then what the link names, and what the user set, is kept in the
// address whatever wetterdienst's own is
let serverAnswered = false
const isPinned = (key: keyof DataSettings) => !serverAnswered && (key in settingsFromLink || changedSettings.has(key))

// The server's defaults (GH-2359), once it reports them: each takes the place of a setting the link
// does not name and the user has not changed while the answer was on its way. A server without
// the endpoint, or one that fails, leaves wetterdienst's. The request still names every setting, so
// a copied link or API URL asks for the same on any server. Whether there was an answer
const seededFromServer = useServerSettings().then((server) => {
  if (!server)
    return false
  const reported = serverDataSettings(server)
  seedSettings(reported)
  Object.assign(startingSettings.value, reported)
  serverAnswered = true
  return true
})

// the settings whose value in effect the shape decides: the wide shape turns drop_nulls off
const SHAPE_SETTINGS: ReadonlySet<keyof DataSettings> = new Set(['dropNulls'])
let shapeAsked = 0

// A shape the user switches to has its own server settings (GH-2398): the server's, for that shape,
// take the place of the ones it reported for the shape before, under the same rule as its first
// answer, but for the settings the shape decides. The link's value of one of those was for the
// link's shape, so the new shape's takes its place too, and only one the user changed stays
// (GH-2400). They are asked after the first answer, so they are laid over it, and only of a
// backend that gave one. A backend that refuses the parameter, or fails, leaves the settings as
// they are, as does the answer to a switch the user has made again since
async function reseedForShape(shape: DataSettings['shape']) {
  const asked = ++shapeAsked
  if (!await seededFromServer)
    return
  const server = await serverSettingsFor({ shape })
  if (asked === shapeAsked && server)
    seedSettings(serverDataSettings(server), SHAPE_SETTINGS)
}

const parameterSelectionRef = ref<InstanceType<typeof ParameterSelection> | null>(null)

// A link's radius for a parameter that is not selected once the selection has been checked against the network is none of its settings: sent, one for a name the
// backend does not know would fail the request (GH-4842)
// until then the address keeps them as the link named them. `post`: the selection has reached the page by then, which a `pre` watcher of the page's runs before
let radiiUnchecked = !!settingsFromLink.useStationDistancePerParameter
if (radiiUnchecked) {
  const stop = watch(() => parameterSelectionRef.value?.settled, (settled) => {
    if (!settled)
      return
    radiiUnchecked = false
    dataSettings.value.useStationDistancePerParameter = selectedRadii(dataSettings.value.useStationDistancePerParameter, parameterSelectionState.value.selection.parameters)
    void nextTick(() => stop())
  }, { flush: 'post' })
}

// Track parameter distance entries with stable IDs
const parameterDistanceEntries = ref<Array<{ id: string, paramName: string, distance: number }>>([])

// Sync with dataSettings.interpolationStationDistance
watch(() => dataSettings.value.useStationDistancePerParameter, (newVal) => {
  // Update entries from the object, but keep stable IDs
  const existingIds = new Set(parameterDistanceEntries.value.map(e => e.paramName))
  const newParams = Object.keys(newVal).filter(k => !existingIds.has(k))

  // Add new params
  newParams.forEach((param) => {
    parameterDistanceEntries.value.push({
      id: `${param}_${Date.now()}`,
      paramName: param,
      distance: newVal[param] ?? 20,
    })
  })

  // Remove deleted params, keeping rows that have not been named yet
  parameterDistanceEntries.value = parameterDistanceEntries.value.filter(e =>
    !e.paramName || newVal[e.paramName] !== undefined,
  )

  // Update distances
  parameterDistanceEntries.value.forEach((entry) => {
    entry.distance = newVal[entry.paramName] ?? entry.distance
  })
}, { deep: true, immediate: true })

// Reference to DataViewer for accessing exposed stats
const dataViewerRef = ref<InstanceType<typeof DataViewer> | null>(null)

// Reference to DateRangeSelector for validation
const dateRangeSelectorRef = ref<InstanceType<typeof DateRangeSelector> | null>(null)

// Track initial parameter values to detect actual changes vs initialization
const initialParamKey = `${initialQuery.provider}|${initialQuery.network}|${initialQuery.resolution}|${initialQuery.dataset}`
const lastParamKey = ref(initialParamKey)

// Clear station selection when parameter selection changes (but not on initial load)
watch(
  () => [
    parameterSelectionState.value.selection.provider,
    parameterSelectionState.value.selection.network,
    parameterSelectionState.value.selection.resolution,
    parameterSelectionState.value.selection.dataset,
  ],
  (newVals) => {
    const newKey = newVals.join('|')
    if (newKey === lastParamKey.value)
      return
    lastParamKey.value = newKey
    stationSelectionState.value = {
      mode: stationSelectionState.value.mode,
      selection: { stations: [] },
      interpolation: { source: 'manual' },
      dateRange: {},
    }
    initialStationIds.value = []
    initialInterpolationStationId.value = undefined
    // another dataset: the range was for the old one
    rangeEdited.value = false
    rangeCleared.value = false
    defaultWindow.value = null
    // a run chosen for one product is not carried over to the next one that offers the choice
    leadTime.value = 'short'
    showRequired.value = false
  },
)

// after the reset above: a link of parameters that the long run alone carries (the glossary's) is read with that run
watch(() => parameterSelectionState.value.selection.longRunOnly, (long) => {
  if (long)
    leadTime.value = 'long'
})

// A removed network the link named stays in the address while the reader is told of it (GH-5282), so that a reload or Back tells it again, and does not take the
// address for one of the provider alone and choose the network that is left
function removedAddress() {
  const [provider, network] = parameterSelectionRef.value?.removedAsked?.split('/') ?? []
  return provider ? { provider, ...(network ? { network } : {}) } : {}
}

// Update URL when parameter, station selection, or data settings change
watch(
  [
    parameterSelectionState,
    () => stationSelectionState.value.mode,
    () => stationSelectionState.value.selection.stations,
    () => stationSelectionState.value.interpolation,
    () => stationSelectionState.value.dateRange,
    rangeCleared,
    initialInterpolationStationId,
    initialStationIds,
    () => dataSettings.value.humanize,
    () => dataSettings.value.convertUnits,
    () => dataSettings.value.shape,
    () => dataSettings.value.skipEmpty,
    () => dataSettings.value.dropNulls,
    () => dataSettings.value.skipThreshold,
    () => dataSettings.value.skipCriteria,
    () => dataSettings.value.useNearbyStationDistance,
    () => dataSettings.value.stationDistanceHomogeneous,
    () => dataSettings.value.stationDistanceHeterogeneous,
    () => dataSettings.value.useStationDistancePerParameter,
    selectedLeadTime,
    () => parameterSelectionRef.value?.removedAsked,
  ],
  // A rejected navigation (e.g. superseded by a subsequent replace() before
  // this one resolves) would otherwise be an unhandled promise rejection.
  () => props.example
    ? undefined
    : router.replace({
        query: {
          ...toQuery(parameterSelectionState.value, stationSelectionState.value, initialInterpolationStationId.value, initialStationIds.value),
          ...removedAddress(),
          ...dataSettingsToQuery(dataSettings.value),
          ...settingsAddress(dataSettings.value, startingSettings.value, radiiUnchecked ? Object.keys(dataSettings.value.useStationDistancePerParameter) : parameterSelectionState.value.selection.parameters, isPinned),
          // a range cleared stays so in a link: with none, the page would start one (GH-3457)
          ...(rangeCleared.value && !stationSelectionState.value.dateRange.startDate && !stationSelectionState.value.dateRange.endDate ? { range: 'all' } : {}),
          // the default run is left out: unlike the data settings, it is no server setting, so a link
          // without it reads back the same run on any server
          ...(selectedLeadTime.value === 'long' ? { leadTime: 'long' } : {}),
        },
      }).catch(() => {}),
  { deep: true },
)

// Mode options for toggle
const modeOptions = computed(() => [
  { value: 'station' as const, label: t('explorer.modeStation'), icon: 'i-ph-map-pin' },
  { value: 'interpolation' as const, label: t('explorer.modeInterpolation'), icon: 'i-ph-crosshair' },
  { value: 'summary' as const, label: t('explorer.modeSummary'), icon: 'i-ph-chart-bar' },
])

/**
 * The stations to open in Compare: two to four chosen stations of DWD's observations with the climate summary, or of NOAA GHCN's daily data, none otherwise
 * (the comparison says where a station has no values)
 */
const compareChoice = computed(() => {
  const picked = stationSelectionState.value
  const { provider, network, resolution, dataset } = parameterSelectionState.value.selection
  const source = `${provider}/${network}` === 'dwd/observation' && dataset === 'climate_summary'
    ? 'dwd' as const
    : `${provider}/${network}` === 'noaa/ghcn' && resolution === 'daily' ? 'ghcn' as const : null
  if (picked.mode !== 'station' || !source)
    return null
  const ids = picked.selection.stations.map(station => station.station_id)
  return ids.length >= MIN_SIDES && ids.length <= MAX_SIDES ? { ids, source } : null
})

// show mode/station/datasource cards once a dataset is chosen; parameters are needed only for the actual fetch
const showModeSelection = computed(() => {
  return !!parameterSelectionState.value.selection.dataset
})

// High resolution thresholds that require date filtering
const HIGH_RESOLUTION_THRESHOLDS: Resolution[] = ['1_minute', '5_minutes', '10_minutes']

const isHighResolution = computed(() => {
  const resolution = parameterSelectionState.value.selection.resolution
  if (!resolution)
    return false
  return HIGH_RESOLUTION_THRESHOLDS.includes(resolution)
})

const isInterpolationMode = computed(() => stationSelectionState.value.mode === 'interpolation')
const isSummaryMode = computed(() => stationSelectionState.value.mode === 'summary')

// Date range is required for interpolation, summary, high resolution, or date_required providers
const dateRangeRequired = computed(() =>
  isInterpolationMode.value
  || isSummaryMode.value
  || isHighResolution.value
  || parameterSelectionState.value.selection.dateRequired === true,
)

// Check if station/interpolation/summary selection is complete
const hasLocationSelection = computed(() => {
  if (stationSelectionState.value.mode === 'station') {
    return stationSelectionState.value.selection.stations.length > 0
  }
  else {
    // Both interpolation and summary use the same interpolation selection
    const interp = stationSelectionState.value.interpolation
    if (interp.source === 'manual') {
      return interp.latitude !== undefined && interp.longitude !== undefined
    }
    else {
      return interp.station !== undefined
    }
  }
})

// The date range the page starts for the stations (see `rangeEdited` for who it belongs to). A point
// (interpolation, summary) has no rows to count, so it is the whole span of the stations' records, as a
// required range always was; a station selection is the window that fits what the server sends, or the
// whole span where that fits and a range is required, or no range where it is not.
function startDateRange() {
  const wasFilled = datesFilled.value
  datesFilled.value = false
  const state = stationSelectionState.value
  const stations = state.selection.stations
  if (!stations.length) {
    // a window was for stations that are no longer selected
    defaultWindow.value = null
    // and dates the page filled in go with what they were for: left in the address, a reload would read them as the reader's own
    if (wasFilled && !rangeEdited.value) {
      state.dateRange.startDate = undefined
      state.dateRange.endDate = undefined
    }
    // a point needs a range and has no station to say when: the last days (GH-4868)
    if (state.mode !== 'station' && !rangeEdited.value && hasLocationSelection.value)
      startLastDays()
    return
  }
  if (rangeEdited.value)
    return
  const range = state.dateRange
  const today = new Date().toISOString().slice(0, 10)
  const toDate = (iso: string | undefined | null) => iso ? iso.slice(0, 10) : null
  const wholeSpan = () => {
    const starts = stations.map(s => toDate(s.start_timestamp)).filter(Boolean) as string[]
    // Active stations have no end_timestamp — treat them as ending today
    const ends = stations.map(s => toDate(s.end_timestamp) ?? today)
    if (starts.length) {
      range.startDate = starts.reduce((a, b) => a < b ? a : b)
      range.endDate = ends.reduce((a, b) => a > b ? a : b)
      keepWithinFiles()
    }
  }
  const { provider, network, resolution, parameters } = parameterSelectionState.value.selection
  if (state.mode !== 'station' || !resolution || !parameters.length) {
    // the window a station selection started is not the range any more
    defaultWindow.value = null
    if (dateRangeRequired.value) {
      if (stations.some(s => s.start_timestamp))
        wholeSpan()
      else
        startLastDays()
    }
    return
  }
  if (rangeCleared.value && !dateRangeRequired.value) {
    // asking for everything is kept, also after a point (which requires a range) filled the fields
    range.startDate = undefined
    range.endDate = undefined
    defaultWindow.value = null
    return
  }
  const chosen = defaultRange({
    resolution,
    records: listRecords(stations, provider, network),
    parameterCount: parameters.length,
    tidy: dataSettings.value.shape !== 'wide',
    maxRows: serverLimits.value.max_rows,
    required: dateRangeRequired.value,
  })
  if (chosen.kind === 'window') {
    range.startDate = chosen.window.startDate
    range.endDate = chosen.window.endDate
    defaultWindow.value = chosen.window
    keepWithinFiles()
  }
  else if (chosen.kind === 'whole') {
    range.startDate = chosen.startDate
    range.endDate = chosen.endDate
    defaultWindow.value = null
    keepWithinFiles()
  }
  else if (dateRangeRequired.value) {
    // a range is asked for, and no station says where its record begins (GH-4868)
    startLastDays()
  }
  else {
    // what the page started before no longer holds, and nothing is the user's
    range.startDate = undefined
    range.endDate = undefined
    defaultWindow.value = null
    // the whole record, asked for without dates, can be more files than the server asks for: then a range after all
    const records = fileRecords(stations)
    const starts = records.map(record => record.start).filter(Boolean) as string[]
    if (starts.length) {
      const startDate = starts.reduce((a, b) => a < b ? a : b)
      const endDate = records.map(record => record.end ?? today).reduce((a, b) => a > b ? a : b)
      const input = { provider, network, resolution, records, stationCount: records.length, parameterCount: parameters.length, parameters, maxFiles: serverLimits.value.max_files, startDate, endDate }
      if (!recordsWithinFiles(input)) {
        // with dates, every station is read over them: the range is sized as the server counts that
        const within = startWithinFiles(input)
        range.startDate = within
        range.endDate = endDate
        defaultWindow.value = spanWindow(within, endDate, resolution)
      }
    }
  }
}

function fileRecords(stations: readonly { start_timestamp?: string | null, end_timestamp?: string | null }[]) {
  return stations.map(station => ({ start: station.start_timestamp?.slice(0, 10), end: station.end_timestamp?.slice(0, 10) }))
}

// a range the page fills in is not one the server refuses for its files (GH-5316)
function keepWithinFiles() {
  const { mode, selection, dateRange } = stationSelectionState.value
  if (!dateRange.startDate || !dateRange.endDate)
    return
  const { provider, network, resolution, parameters } = parameterSelectionState.value.selection
  const start = startWithinFiles({
    provider,
    network,
    resolution,
    records: mode === 'station' ? fileRecords(selection.stations) : [],
    // an interpolation reads four stations at least, a summary one
    stationCount: mode === 'station' ? selection.stations.length : 4,
    parameterCount: parameters.length,
    parameters,
    maxFiles: serverLimits.value.max_files,
    startDate: dateRange.startDate,
    endDate: dateRange.endDate,
  })
  if (resolution && start !== dateRange.startDate) {
    dateRange.startDate = start
    // said under the fields, as a window cut for its rows is: nobody is to take it for the whole record
    defaultWindow.value = spanWindow(start, dateRange.endDate, resolution)
  }
}

function startLastDays() {
  const { resolution, parameters, kind } = parameterSelectionState.value.selection
  const { mode, selection, dateRange } = stationSelectionState.value
  // stations that have all ended (`knmi`) have their last days where the record ends, not today. A point is none of them: stations may still be selected from before
  const stations = mode === 'station' ? selection.stations : []
  const ends = stations.map(station => station.end_timestamp ? Date.parse(station.end_timestamp.slice(0, 10)) : Number.NaN)
  const ended = ends.length && ends.every(Number.isFinite) ? Math.min(Math.max(...ends), Date.now()) : undefined
  // whatever was said of the range before is not said of this one
  defaultWindow.value = null
  const chosen = lastDaysRange({ resolution, stationCount: mode === 'station' ? stations.length : 1, parameterCount: parameters.length, tidy: mode !== 'station' || dataSettings.value.shape !== 'wide', future: kind === 'forecast', maxRows: serverLimits.value.max_rows, now: ended })
  dateRange.startDate = chosen.startDate
  dateRange.endDate = chosen.endDate
  keepWithinFiles()
  datesFilled.value = true
}

watch(
  [
    () => stationSelectionState.value.selection.stations,
    () => stationSelectionState.value.mode,
    dateRangeRequired,
    () => parameterSelectionState.value.selection.resolution,
    () => parameterSelectionState.value.selection.parameters,
    () => dataSettings.value.shape,
    serverLimits,
    hasLocationSelection,
    () => parameterSelectionState.value.selection.kind,
  ],
  startDateRange,
  { deep: true, immediate: true },
)

// the user typed or picked a date: the fields are theirs from now on (a field emptied by hand is a range cleared)
function onRangeEdited() {
  const { startDate, endDate } = stationSelectionState.value.dateRange
  defaultWindow.value = null
  // the dates are the reader's now, also where both were emptied: no note under empty fields
  datesFilled.value = false
  if (!startDate && !endDate) {
    // a range that is not required, emptied: asking for everything, which is kept. One that is required
    // cannot be empty, and is the page's to fill again at the next change, as it always was; whether
    // everything was asked for before it was required (a point) is not decided by emptying its fields
    if (!dateRangeRequired.value)
      rangeCleared.value = true
    rangeEdited.value = false
  }
  else {
    rangeEdited.value = true
    // a field emptied of a required range is no choice of everything; dates in both are an edit of it
    if (!dateRangeRequired.value || (startDate && endDate))
      rangeCleared.value = false
  }
}

function onRangeCleared() {
  rangeCleared.value = true
  rangeEdited.value = false
  defaultWindow.value = null
}

// the window that fits what the server refused (the table area's button): written as a user edit would,
// and asked for again, whatever Fetch says of it, as the refusal is why there is nothing to hold
async function applyRange(range: { startDate: string, endDate: string }) {
  stationSelectionState.value.dateRange.startDate = range.startDate
  stationSelectionState.value.dateRange.endDate = range.endDate
  onRangeEdited()
  await nextTick()
  dataViewerRef.value?.fetchData()
}

watch(hasLocationSelection, chosen => emit('selection', chosen), { immediate: true })

const stationSelectionRef = ref<InstanceType<typeof StationSelection> | null>(null)

// What the tour waits for, step by step, and what it sets (GH-5035)
defineExpose({
  tourStatus: computed(() => {
    const viewer = dataViewerRef.value
    return {
      dataReady: parameterSelectionRef.value?.settled ?? false,
      dataFailure: parameterSelectionRef.value?.failure ?? null,
      placeReady: stationSelectionState.value.selection.stations.length > 0 && !!stationSelectionState.value.dateRange.startDate,
      placeFailed: stationSelectionRef.value?.failed ?? false,
      // the values asked for have been answered, with rows or with none
      answered: !!viewer?.holdsSelection && !viewer.valuesPending,
      pending: !!viewer?.valuesPending,
      hasRows: viewer?.hasRows ?? false,
      chartFailed: viewer?.chartFailed ?? false,
      fetchFailure: viewer && !viewer.valuesPending ? viewer.fetchErrorMessage : null,
    }
  }),
  fetchValues: () => fetchData(),
  refetchValues: () => dataViewerRef.value?.fetchData(),
  // values that failed or are slow to come are asked for again, with the lists left as they are
  tourRetry: () => {
    const viewer = dataViewerRef.value
    if (!viewer || !(viewer.valuesPending || viewer.fetchErrorMessage))
      return false
    void viewer.fetchData()
    return true
  },
  showView: (view: 'table' | 'graph', options?: { compact?: boolean }) => dataViewerRef.value?.showView(view, options),
})

// Show date range selector after location is selected
const showDateRangeSelector = computed(() => hasLocationSelection.value)

// Validate date range
const isDateRangeValid = computed(() => {
  if (!dateRangeRequired.value)
    return true
  const { startDate, endDate } = stationSelectionState.value.dateRange
  if (!startDate || !endDate)
    return false

  const start = new Date(startDate)
  const end = new Date(endDate)
  if (end < start)
    return false

  // Check value limit for high resolution
  if (isHighResolution.value) {
    const diffMs = end.getTime() - start.getTime()
    const diffDays = diffMs / (1000 * 60 * 60 * 24)
    const resolution = parameterSelectionState.value.selection.resolution

    const valuesPerDay: Partial<Record<Resolution, number>> = {
      '1_minute': 1440,
      '5_minutes': 288,
      '10_minutes': 144,
    }

    const perDay = resolution ? (valuesPerDay[resolution] ?? 1) : 1
    const stationCount = stationSelectionState.value.mode === 'station'
      ? stationSelectionState.value.selection.stations.length
      : 1
    const paramCount = parameterSelectionState.value.selection.parameters.length

    const estimated = diffDays * perDay * stationCount * paramCount
    if (estimated > HIGH_RESOLUTION_MAX_VALUES)
      return false
  }

  return true
})

// Check if we can fetch
const canFetch = computed(() => {
  if (!dataViewerRef.value?.canFetchData)
    return false

  // Check minimum requirements
  if (!hasLocationSelection.value)
    return false
  if (dateRangeRequired.value && !isDateRangeValid.value)
    return false

  // Nothing new to fetch where the selection is what Fetch sent last, still under way or answered. The
  // viewer holds that, so a fetch that failed, Reset and a viewer mounted afresh offer Fetch again
  return !dataViewerRef.value.holdsSelection
})

function fetchData() {
  if (!canFetch.value || !dataViewerRef.value)
    return
  dataViewerRef.value.fetchData()
}

// an example pressed is shown once its parameters and station are here, as a chart: its question is about a course, which a table of some hundred rows
// does not answer (GH-4789). The view is no part of the link, so a link that is opened keeps the table.
const phone = usePhone()
if (!props.example && useExampleRun().take('explorer')) {
  const stop = watch(canFetch, (ready) => {
    if (!ready)
      return
    stop()
    // not where the reader has chosen otherwise while a list was slow or failed: "Show" is theirs to press then
    const { resolution, dataset, parameters } = parameterSelectionState.value.selection
    const stations = stationSelectionState.value.selection.stations.map(station => station.station_id)
    if (resolution === initialQuery.resolution && dataset === initialQuery.dataset && parameters.join(',') === initialQuery.parameters && stations.join(',') === initialQuery.stations) {
      // on a phone with the chart's settings closed, so that the chart is in view
      dataViewerRef.value?.showView('graph', { compact: phone.value })
      fetchData()
    }
  })
}

// A required date that is missing is said once Show is pressed, not before (GH-4868): the button takes the press for that
const missingDates = computed(() => {
  const { startDate, endDate } = stationSelectionState.value.dateRange
  return !!dataViewerRef.value?.canFetchData && hasLocationSelection.value && dateRangeRequired.value && (!startDate || !endDate)
})

async function onShow(event: MouseEvent) {
  const pressed = event.currentTarget instanceof Element ? event.currentTarget : null
  if (missingDates.value) {
    showRequired.value = true
    await nextTick()
    dateRangeSelectorRef.value?.focusFields()
    return
  }
  const viewer = dataViewerRef.value
  if (!canFetch.value || !viewer)
    return
  // the result is brought into sight once it is there
  if (await viewer.fetchData()) {
    await nextTick()
    viewer.reveal(pressed)
  }
}

function clear() {
  dataViewerRef.value?.clearData()
}

// the button that gave the load up goes with it: the focus goes to Show, which started it and can again
const showRow = ref<HTMLElement | null>(null)
async function cancelLoading() {
  await dataViewerRef.value?.cancelFetch()
  await nextTick()
  const show = showRow.value?.querySelector<HTMLButtonElement>('[data-tour="show"]')
  // Show is off where the rows put back are those of what is selected now: then the rows have the focus
  if (show && !show.disabled)
    show.focus()
  else
    dataViewerRef.value?.focusResult()
}

// Get list of selected parameters for validation
const selectedParameters = computed(() => {
  return parameterSelectionState.value.selection.parameters
})

// Validate parameter names in station distance mapping. "default" used to be accepted here as a
// catch-all key; the two radii above carry that now, and the backend rejects the key.
function isValidParameter(paramName: string): boolean {
  // Check if parameter name matches any selected parameter
  return selectedParameters.value.some(p => p === paramName || p.toLowerCase() === paramName.toLowerCase())
}

// Helper functions for interpolation station distance mapping. A row exists in the UI before it
// has a name; it only reaches `useStationDistancePerParameter`, and thus the request, once one is
// typed -- the backend rejects a name that is not a canonical parameter, and a placeholder is not
// one.
function addParameterDistance() {
  const id = `param_${Date.now()}`
  // the server's heterogeneous radius, but not an infinite one, which a per-parameter radius sent
  // as JSON would be written as null for, and refused
  const heterogeneous = startingSettings.value.stationDistanceHeterogeneous
  parameterDistanceEntries.value.push({
    id,
    paramName: '',
    distance: Number.isFinite(heterogeneous) ? heterogeneous : STATION_DISTANCE_DEFAULTS.heterogeneous,
  })
}

function updateParameterName(id: string, oldKey: string, newKey: string) {
  if (oldKey === newKey)
    return

  const entry = parameterDistanceEntries.value.find(e => e.id === id)
  if (!entry)
    return

  // the input fires per keystroke, so a name being cleared passes through here. The row stays,
  // but it leaves the request rather than being sent under an empty name
  if (!newKey.trim()) {
    delete dataSettings.value.useStationDistancePerParameter[oldKey]
    entry.paramName = ''
    return
  }

  const value = dataSettings.value.useStationDistancePerParameter[oldKey] ?? entry.distance
  if (oldKey)
    delete dataSettings.value.useStationDistancePerParameter[oldKey]
  dataSettings.value.useStationDistancePerParameter[newKey] = value
  entry.paramName = newKey
}

// A cleared number input answers null or undefined, which `Number()` makes 0 or NaN. Both are kept
// as NaN, the empty field, which the request leaves out (a NaN would be sent as null and refused)
function distanceOf(value: unknown): number {
  return typeof value === 'number' ? value : Number.NaN
}

function updateParameterDistance(id: string, paramName: string, distance: number) {
  if (paramName)
    dataSettings.value.useStationDistancePerParameter[paramName] = distance
  const entry = parameterDistanceEntries.value.find(e => e.id === id)
  if (entry) {
    entry.distance = distance
  }
}

function removeParameterDistance(id: string, paramName: string) {
  if (paramName)
    delete dataSettings.value.useStationDistancePerParameter[paramName]
  parameterDistanceEntries.value = parameterDistanceEntries.value.filter(e => e.id !== id)
}
</script>

<template>
  <div class="page-body">
    <ToolExamples v-if="!example && !parameterSelectionState.selection.resolution && !stationSelectionState.selection.stations.length && !initialStationIds.length" tool="explorer" />
    <ToolWorkbench>
      <template #setup>
        <ParameterSelection ref="parameterSelectionRef" v-model="parameterSelectionState.selection" :lead-time="selectedLeadTime" auto-select-single data-tour="data" />

        <UCard v-if="offersLeadTime" data-testid="lead-time">
          <template #header>
            <div class="flex items-center gap-2">
              <UIcon name="i-ph-clock-counter-clockwise" class="text-primary-600 dark:text-primary-500 shrink-0" />
              <h2 class="text-lg font-bold">
                {{ t('explorer.leadTime') }}
              </h2>
            </div>
          </template>
          <div class="space-y-3">
            <!-- toggle buttons: the chosen one is told by `aria-pressed`, not by the fill alone (4.1.2, GH-3989) -->
            <FittingButtonGroup role="group" :aria-label="t('explorer.leadTime')">
              <UButton
                v-for="option in leadTimeOptions"
                :key="option.value"
                :label="option.label"
                color="neutral"
                :variant="leadTime === option.value ? 'solid' : 'ghost'"
                :aria-pressed="leadTime === option.value"
                size="sm"
                @click="leadTime = option.value"
              />
            </FittingButtonGroup>
            <p class="text-sm text-gray-500 dark:text-gray-400">
              {{ t('explorer.leadTimeHint') }}
            </p>
          </div>
        </UCard>

        <!-- Mode Selection -->
        <UCard v-if="showModeSelection">
          <template #header>
            <div class="flex items-center gap-2">
              <UIcon name="i-ph-stack" class="text-primary-600 dark:text-primary-500 shrink-0" />
              <h2 class="text-lg font-bold">
                {{ t('explorer.mode') }}
              </h2>
            </div>
          </template>
          <div class="space-y-3">
            <FittingButtonGroup role="group" :aria-label="t('explorer.mode')">
              <UButton
                v-for="option in modeOptions"
                :key="option.value"
                :icon="option.icon"
                :label="option.label"
                color="neutral"
                :variant="stationSelectionState.mode === option.value ? 'solid' : 'ghost'"
                :aria-pressed="stationSelectionState.mode === option.value"
                size="sm"
                @click="stationSelectionState.mode = option.value"
              />
            </FittingButtonGroup>
            <p class="text-sm text-gray-500 dark:text-gray-400">
              <span v-if="stationSelectionState.mode === 'interpolation'">{{ t('explorer.modeInterpolationDesc') }}</span>
              <span v-else-if="stationSelectionState.mode === 'summary'">{{ t('explorer.modeSummaryDesc') }}</span>
              <span v-else>{{ t('explorer.modeStationDesc') }}</span>
            </p>
            <UCollapsible v-if="stationSelectionState.mode !== 'station'">
              <UButton
                :label="t('explorer.modeHowItWorks')"
                icon="i-ph-info"
                variant="ghost"
                color="neutral"
                trailing-icon="i-ph-caret-down"
                size="xs"
              />
              <template #content>
                <p class="mt-2 text-sm text-gray-500 dark:text-gray-400 leading-relaxed">
                  <span v-if="stationSelectionState.mode === 'interpolation'">{{ t('explorer.modeInterpolationHow') }}</span>
                  <span v-else>{{ t('explorer.modeSummaryHow') }}</span>
                </p>
              </template>
            </UCollapsible>
          </div>
        </UCard>

        <!-- Data Settings -->
        <UCollapsible v-if="showModeSelection">
          <UButton
            :label="t('explorer.settings')"
            icon="i-ph-gear-six"
            variant="subtle"
            color="neutral"
            trailing-icon="i-ph-caret-down"
            block
            size="sm"
          />
          <template #content>
            <div class="pt-4 space-y-6">
              <!-- Names and units: the app settings', shown and linked, not a copy of them (GH-3878) -->
              <div
                class="p-4 rounded-lg border-2 border-gray-200 dark:border-gray-700 bg-gray-50 dark:bg-gray-800/50 space-y-2"
                data-testid="app-settings-summary"
              >
                <p class="text-sm flex flex-wrap items-center gap-x-2 gap-y-1">
                  <UIcon name="i-ph-gear-six" class="w-4 h-4 text-primary-600 dark:text-primary-500" aria-hidden="true" />
                  <span data-testid="app-settings-summary-text">{{ settingsSummary }}</span>
                  <span aria-hidden="true">—</span>
                  <NuxtLink :to="localePath('/settings')" class="underline text-primary-700 dark:text-primary-400">
                    {{ t('explorer.settingsChange') }}
                  </NuxtLink>
                </p>
                <div v-if="linkOverridesSettings" class="text-xs text-muted space-y-1" data-testid="app-settings-override">
                  <p>{{ t('explorer.settingsLinkOverride') }}</p>
                  <UButton
                    :label="t('explorer.settingsUseMine')"
                    variant="subtle"
                    color="neutral"
                    size="xs"
                    @click="useAppSettings"
                  />
                </div>
              </div>

              <!-- Values-specific settings -->
              <div
                v-if="stationSelectionState.mode === 'station'"
                class="p-4 rounded-lg border-2 border-primary-200 dark:border-primary-800 bg-primary-50 dark:bg-primary-950/30"
              >
                <div class="flex items-center gap-2 mb-3">
                  <UIcon name="i-ph-table" class="w-4 h-4 text-primary-600 dark:text-primary-500" />
                  <div class="text-sm font-semibold text-gray-900 dark:text-white">
                    {{ t('explorer.valuesOptions') }}
                  </div>
                </div>
                <div class="space-y-3">
                  <div class="flex items-center gap-4">
                    <span id="explorer-shape-label" class="text-sm">{{ t('explorer.shape') }}{{ t('common.colon') }}</span>
                    <UFieldGroup role="group" aria-labelledby="explorer-shape-label">
                      <UButton
                        :label="t('explorer.shapeLong')"
                        color="neutral"
                        :variant="dataSettings.shape === 'long' ? 'solid' : 'ghost'"
                        :aria-pressed="dataSettings.shape === 'long'"
                        size="xs"
                        @click="dataSettings.shape = 'long'"
                      />
                      <UButton
                        :label="t('explorer.shapeWide')"
                        color="neutral"
                        :variant="dataSettings.shape === 'wide' ? 'solid' : 'ghost'"
                        :aria-pressed="dataSettings.shape === 'wide'"
                        size="xs"
                        @click="dataSettings.shape = 'wide'"
                      />
                    </UFieldGroup>
                  </div>
                  <div class="flex flex-wrap gap-4">
                    <UCheckbox v-model="dataSettings.skipEmpty" :label="t('explorer.skipEmpty')" />
                    <UCheckbox v-model="dataSettings.dropNulls" :label="t('explorer.dropNulls')" />
                  </div>
                  <div v-if="dataSettings.skipEmpty" class="flex items-center gap-4">
                    <span id="explorer-skip-criteria-label" class="text-sm">{{ t('explorer.skipCriteria') }}{{ t('common.colon') }}</span>
                    <UFieldGroup role="group" aria-labelledby="explorer-skip-criteria-label">
                      <UButton
                        v-for="criteria in ['min', 'mean', 'max']"
                        :key="criteria"
                        :label="criteria"
                        color="neutral"
                        :variant="dataSettings.skipCriteria === criteria ? 'solid' : 'ghost'"
                        :aria-pressed="dataSettings.skipCriteria === criteria"
                        size="xs"
                        @click="dataSettings.skipCriteria = criteria as 'min' | 'mean' | 'max'"
                      />
                    </UFieldGroup>
                    <label class="text-sm">{{ t('explorer.threshold') }}{{ t('common.colon') }}</label>
                    <UInputNumber
                      v-model="dataSettings.skipThreshold"
                      :locale="formatLanguage"
                      :min="0.05"
                      :max="1"
                      :step="0.05"
                      size="sm"
                      class="w-28"
                    />
                  </div>
                </div>
              </div>

              <!-- Interpolation & Summary settings -->
              <div
                v-if="stationSelectionState.mode === 'interpolation' || stationSelectionState.mode === 'summary'"
                class="p-4 rounded-lg border-2 border-primary-200 dark:border-primary-800 bg-primary-50 dark:bg-primary-950/30"
              >
                <div class="flex items-center gap-2 mb-3">
                  <UIcon name="i-ph-crosshair" class="w-4 h-4 text-primary-600 dark:text-primary-500" />
                  <div class="text-sm font-semibold text-gray-900 dark:text-white">
                    {{ t('explorer.interpolationOptions') }}
                  </div>
                </div>
                <div class="space-y-3">
                  <!-- interpolation only: a summary takes the nearest station anyway (GH-2333) -->
                  <div v-if="isInterpolationMode" class="space-y-2">
                    <div class="flex items-center gap-4">
                      <label class="text-sm font-medium">{{ t('explorer.nearbyDistance') }}{{ t('common.colon') }}</label>
                      <UInputNumber
                        v-model="dataSettings.useNearbyStationDistance"
                        :locale="formatLanguage"
                        :min="0"
                        :step="0.1"
                        size="sm"
                        class="w-32"
                      />
                      <span class="text-sm text-gray-500 dark:text-gray-400">km</span>
                    </div>
                    <p class="text-xs text-gray-500 dark:text-gray-400">
                      {{ t('explorer.nearbyDistanceHint') }}
                    </p>
                  </div>

                  <UCollapsible>
                    <UButton
                      :label="t('explorer.advancedSettings')"
                      variant="ghost"
                      color="neutral"
                      trailing-icon="i-ph-caret-down"
                      size="xs"
                    />
                    <template #content>
                      <div class="pt-3 space-y-4">
                        <!-- Station Distance Mapping -->
                        <div class="space-y-2">
                          <label class="text-sm font-medium">{{ t('explorer.stationDistanceByParam') }}{{ t('common.colon') }}</label>
                          <p class="text-xs text-gray-500 dark:text-gray-400 mb-2">
                            {{ t('explorer.stationDistanceHint') }}
                          </p>

                          <!-- The two default radii, one per kind of parameter -->
                          <div class="flex items-center gap-2">
                            <span class="text-xs text-gray-600 dark:text-gray-400 w-32">{{ t('explorer.stationDistanceHomogeneous') }}{{ t('common.colon') }}</span>
                            <UInputNumber
                              v-model="dataSettings.stationDistanceHomogeneous"
                              :locale="formatLanguage"
                              :min="0"
                              :max="MAX_STATION_DISTANCE"
                              :step="1"
                              :placeholder="String(startingSettings.stationDistanceHomogeneous)"
                              size="xs"
                              class="w-28"
                            />
                            <span class="text-xs text-gray-500 dark:text-gray-400">km</span>
                          </div>
                          <div class="flex items-center gap-2">
                            <span class="text-xs text-gray-600 dark:text-gray-400 w-32">{{ t('explorer.stationDistanceHeterogeneous') }}{{ t('common.colon') }}</span>
                            <UInputNumber
                              v-model="dataSettings.stationDistanceHeterogeneous"
                              :locale="formatLanguage"
                              :min="0"
                              :max="MAX_STATION_DISTANCE"
                              :step="1"
                              :placeholder="String(startingSettings.stationDistanceHeterogeneous)"
                              size="xs"
                              class="w-28"
                            />
                            <span class="text-xs text-gray-500 dark:text-gray-400">km</span>
                          </div>

                          <!-- One list for every row: it used to be rendered inside the loop, so each
                         row repeated the same element id -->
                          <datalist id="parameter-suggestions">
                            <option v-for="p in selectedParameters" :key="p" :value="p" />
                          </datalist>

                          <!-- Parameter-specific distances -->
                          <div
                            v-for="entry in parameterDistanceEntries"
                            :key="entry.id"
                            class="flex items-center gap-2"
                          >
                            <UInput
                              :model-value="entry.paramName"
                              list="parameter-suggestions"
                              placeholder="parameter_name"
                              size="xs"
                              class="w-32"
                              :color="isValidParameter(entry.paramName) ? 'neutral' : 'error'"
                              :highlight="!isValidParameter(entry.paramName)"
                              @update:model-value="updateParameterName(entry.id, entry.paramName, String($event))"
                            />
                            <UInputNumber
                              :locale="formatLanguage"
                              :model-value="entry.distance"
                              :min="0"
                              :max="MAX_STATION_DISTANCE"
                              :step="1"
                              placeholder="20"
                              size="xs"
                              class="w-28"
                              @update:model-value="updateParameterDistance(entry.id, entry.paramName, distanceOf($event))"
                            />
                            <span class="text-xs text-gray-500 dark:text-gray-400">km</span>
                            <UButton
                              icon="i-ph-trash"
                              :aria-label="t('explorer.removeParameterDistance', { parameter: entry.paramName })"
                              color="error"
                              variant="ghost"
                              size="xs"
                              @click="removeParameterDistance(entry.id, entry.paramName)"
                            />
                            <UTooltip v-if="!isValidParameter(entry.paramName)" :text="t('explorer.paramNotSelected')">
                              <UIcon name="i-ph-warning-circle" class="text-red-600 dark:text-red-400 w-4 h-4" />
                            </UTooltip>
                          </div>

                          <!-- Add new parameter button -->
                          <div class="flex items-center gap-2">
                            <UButton
                              :label="t('explorer.addParameter')"
                              icon="i-ph-plus"
                              color="neutral"
                              variant="ghost"
                              size="xs"
                              @click="addParameterDistance"
                            />
                            <span v-if="selectedParameters.length > 0" class="text-xs text-gray-500 dark:text-gray-400">
                              {{ t('explorer.available') }}{{ t('common.colon') }} {{ selectedParameters.join(', ') }}
                            </span>
                          </div>
                        </div>
                      </div>
                    </template>
                  </UCollapsible>
                </div>
              </div>
            </div>
          </template>
        </UCollapsible>
      </template>
      <template #result>
        <!-- Where and when, beside what: the data source and its map take the wide column, where the map has room
             for its markers (WCAG 2.5.8), and the results follow under it -->
        <!-- Place and period -->
        <UCard v-if="showModeSelection" data-tour="place">
          <template #header>
            <div class="flex items-center gap-2">
              <UIcon name="i-ph-map-pin" class="text-primary-600 dark:text-primary-500 shrink-0" />
              <h2 class="text-lg font-bold">
                {{ t('cardTitle.placeAndPeriod') }}
              </h2>
            </div>
          </template>

          <div class="space-y-6">
            <StationSelection
              v-if="stationSelectionState.mode === 'station'"
              ref="stationSelectionRef"
              v-model="stationSelectionState.selection"
              v-model:initial-station-ids="initialStationIds"
              :parameter-selection="parameterSelectionState.selection"
              :multiple="true"
              tool="explorer"
            />
            <InterpolationSummarySelection
              v-else
              v-model="stationSelectionState.interpolation"
              v-model:initial-station-id="initialInterpolationStationId"
              :parameter-selection="parameterSelectionState.selection"
            />

            <USeparator v-if="showDateRangeSelector" />

            <DateRangeSelector
              v-if="showDateRangeSelector"
              ref="dateRangeSelectorRef"
              v-model="stationSelectionState.dateRange"
              :required="dateRangeRequired"
              :resolution="parameterSelectionState.selection.resolution"
              :station-count="stationSelectionState.mode === 'station' ? stationSelectionState.selection.stations.length : 1"
              :parameter-count="parameterSelectionState.selection.parameters.length"
              :default-window="defaultWindow"
              :show-required="showRequired"
              :filled="datesFilled && !rangeEdited"
              @edited="onRangeEdited"
              @cleared="onRangeCleared"
            />

            <USeparator v-if="showDateRangeSelector" />

            <!-- the progress is in one box with its buttons, whose gap it takes only while something is shown -->
            <div v-if="showDateRangeSelector || dataViewerRef?.valuesPending" class="flex flex-col gap-4">
              <div v-if="showDateRangeSelector" ref="showRow" class="flex flex-col sm:flex-row gap-2">
                <UButton :label="t('common.fetch')" icon="i-ph-play" color="primary" :disabled="!canFetch && !missingDates" class="w-full" data-tour="show" @click="onShow" />
                <UButton :label="t('common.clear')" icon="i-ph-x" variant="outline" class="w-full" @click="clear" />
              </div>

              <LoadingProgress
                :active="!!dataViewerRef?.valuesPending" :label="dataViewerRef?.loadingLabel ?? ''" :run="dataViewerRef?.loadingRequest" :count="dataViewerRef?.stationProgress"
                @cancel="cancelLoading" @focus-lost="dataViewerRef?.focusResult()"
              />
            </div>
          </div>
        </UCard>
        <UCollapsible
          v-if="stationSelectionState.mode === 'station' && stationSelectionState.selection.stations.length > 0"
        >
          <UButton
            :label="t('explorer.stationsDetails')"
            variant="subtle"
            color="neutral"
            trailing-icon="i-ph-caret-down"
            block
          />
          <template #content>
            <div class="pt-4">
              <UTable
                :data="stationSelectionState.selection.stations"
                :columns="stationTableColumns"
              >
                <!-- a position keeps its point in every language: it is copied into a map or a query (GH-2971) -->
                <template #latitude-cell="{ row }">
                  {{ row.original.latitude?.toFixed(4) ?? '-' }}
                </template>
                <template #longitude-cell="{ row }">
                  {{ row.original.longitude?.toFixed(4) ?? '-' }}
                </template>
                <template #start_timestamp-cell="{ row }">
                  {{ row.original.start_timestamp?.slice(0, 10) ?? '-' }}
                </template>
                <template #end_timestamp-cell="{ row }">
                  {{ row.original.end_timestamp?.slice(0, 10) ?? '-' }}
                </template>
              </UTable>
            </div>
          </template>
        </UCollapsible>

        <!-- two to four stations of DWD's observations, or of GHCN, are compared (GH-4826, GH-4871, GH-5367), on a page of their own and no mode of this one -->
        <UButton
          v-if="compareChoice"
          :to="localePath(comparePath(compareChoice.ids, compareChoice.source))"
          :label="t('compare.openInCompare')" icon="i-ph-scales" color="neutral" variant="subtle" block data-testid="explorer-open-compare"
        />

        <UCollapsible v-if="dataViewerRef?.valueDetails?.groups.length">
          <UButton
            :label="t('explorer.valuesDetails')"
            variant="subtle"
            color="neutral"
            trailing-icon="i-ph-caret-down"
            block
          />
          <template #content>
            <div class="pt-4">
              <ValueDetails :details="dataViewerRef.valueDetails" />
            </div>
          </template>
        </UCollapsible>

        <DataViewer
          v-if="hasLocationSelection" ref="dataViewerRef" :parameter-selection="parameterSelectionState.selection"
          :station-selection="stationSelectionState" :settings="dataSettings" :lead-time="selectedLeadTime"
          @apply-range="applyRange"
        />
        <!-- where the result will be, until a place is chosen: the column of the result is not an empty hole -->
        <ToolPlaceholder v-else tool="explorer">
          <!-- on a phone the button stands beside the link to the documentation, above the tool -->
          <TourStartButton v-if="!example" place="empty" @press="emit('tour')" />
        </ToolPlaceholder>
      </template>
    </ToolWorkbench>
  </div>
</template>
