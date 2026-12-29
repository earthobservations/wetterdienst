<script setup lang="ts">
import type { Station, ValuesResponse } from '#shared/types/api'
import type { RequestError } from '~/utils/request-error'
import Meteogram from '~/components/Meteogram.vue'
import { fetchRetrying } from '~/utils/fetch-retry'
import { FORECAST_QUANTITIES, meteogramUnitsKey, meteogramValuesSettings, MOSMIX_METEOGRAM } from '~/utils/meteogram'
import { backendFailure, describeRequestError, failureOfFetch } from '~/utils/request-error'
import { unitsOfAnswer } from '~/utils/units'
import { withinDeadline } from '~/utils/within-deadline'

// the request of the forecast page, which the map's panel and the widget make as well
const MOSMIX = MOSMIX_METEOGRAM

// the widget is a frame for other sites and no page to find: one URL, with no prefix of a language (GH-4669)
defineI18nRoute(false)

const { t } = useI18n()
const localePath = useAppLocalePath()

// the title says which page this is: WCAG 2.4.2, and what a screen reader announces after a navigation
useHead({ title: () => t('nav.meteogram') })
const route = useRoute()
const stationId = computed(() => route.query.station as string | undefined)
const themeParam = computed(() => route.query.theme as string | undefined)

const colorMode = useColorMode()
// The scheme of the widget's `?theme=` is the widget's alone (GH-3619). The colour-mode module saves a
// `preference` to localStorage, which the whole origin shares, so a widget embedded with `?theme=dark` would
// have switched the app's scheme for whoever opened it. A forced mode is its page's, as `colorMode` of
// `definePageMeta` is: the module puts the class on <html> and saves nothing, and puts the saved preference
// back with the next navigation. That navigation also covers a change of the query, so the scheme is set
// again after each (the route's path is read for that).
watchEffect(() => {
  void route.fullPath
  if (themeParam.value === 'dark' || themeParam.value === 'light') {
    colorMode.forced = true
    // typed read-only, as the module's own watcher is what sets it for a preference
    ;(colorMode as { value: string }).value = themeParam.value
  }
})

const station = ref<Station | null>(null)
const values = ref<any[]>([])
// the unit of each parameter of the values, as the answer says (GH-3980)
const units = ref<Record<string, string>>({})
// from the first moment where a station is asked for, so that the loading line is there while it is looked up (GH-5230)
const pending = ref(!!stationId.value)

// The widget follows the app settings' units (GH-3980), as the forecast page does: it has no unit parameter of its own,
// and an embedding page that wants another unit than the app's settings has none to ask for. Embedded in an iframe of
// another site the browser may keep no settings for it, and the app's defaults (or the server's, `GET /api/settings`)
// are what it shows. The settings are read at each request, and a change of them while a forecast is shown fetches it again.
const { settings: appSettings } = useSettings()
const unitSettings = computed(() => ({ units: appSettings.value.units, convertUnits: appSettings.value.convertUnits }))
const unitsAsked = computed(() => meteogramUnitsKey(unitSettings.value, FORECAST_QUANTITIES))
// the request that is the latest: the answer of an earlier one, which a change of the units has left behind, is not shown
let valuesTicket = 0
// why the request failed, as data: the message is written at render, in the language of the moment
const failure = ref<RequestError | null>(null)
const error = computed(() => failure.value ? describeRequestError(failure.value, t) : null)

async function loadStation(id: string) {
  try {
    // given up after a while (GH-5199): one that neither answers nor fails held the loading line until a reload
    const res = await withinDeadline(signal => $fetch<{ stations: Station[] }>('/api/stations', {
      query: {
        provider: MOSMIX.provider,
        network: MOSMIX.network,
        parameters: `${MOSMIX.resolution}/${MOSMIX.dataset}`,
        stations: id,
      },
      ...API_FETCH,
      signal,
    }))
    station.value = (res.stations ?? [])[0] ?? null
    // the backend answers a station id it does not know with no station, not with a failure
    if (!station.value)
      failure.value = { kind: 'stationNotFound' }
  }
  catch (e: any) {
    // a failed lookup says nothing of whether the station exists: told by the backend's answer, or that the request failed where none came
    failure.value = failureOfFetch(e)
  }
}

// A failure that is not "no such station" has a Retry (GH-4964) that repeats what failed: the lookup of the station, or its values for the station that was found. It is
// pressed once (`useRetry`) and the loading line stands in for the notice while it is under way
const { busy: retryBusy, retry: retryFailed } = useRetry(async () => {
  failure.value = null
  if (station.value) {
    await fetchValues(station.value)
    return
  }
  pending.value = true
  try {
    // the station found is the page's: its values are asked for by the watcher below
    await loadStation(stationId.value!)
  }
  finally {
    // a station that was found has its values asked for by the watcher below, which holds the loading line until they are in
    if (!station.value)
      pending.value = false
  }
})
const failureNotice = useTemplateRef<HTMLElement>('failureNotice')
// asked again when the connection returns (GH-4866), as the Retry would; an id the backend does not know has none
useRetryWhenOnline(() => !!failure.value && failure.value.kind !== 'stationNotFound' && !pending.value, retryFailed)
const mainRegion = useTemplateRef<HTMLElement>('mainRegion')
// a Retry that works takes its notice, and the focus in it, away: the focus goes on to the widget's content
useFocusAfterRetry(() => !!error.value, failureNotice, mainRegion, { retrying: () => retryBusy.value })

async function fetchValues(s: Station) {
  const ticket = ++valuesTicket
  pending.value = true
  failure.value = null
  values.value = []
  const params = new URLSearchParams({
    provider: MOSMIX.provider,
    network: MOSMIX.network,
    parameters: MOSMIX.parameters.map(p => `${MOSMIX.resolution}/${MOSMIX.dataset}/${p}`).join(','),
    stations: s.station_id,
    ...meteogramValuesSettings(unitSettings.value),
  })
  try {
    // given up after a while, its body with it (GH-5230): one that neither answers nor fails held the loading line until a reload
    const answer = await withinDeadline(async (signal) => {
      const res = await fetchRetrying(`/api/values?${params}`, { signal, wanted: () => ticket === valuesTicket })
      if (!res.ok)
        return { failed: backendFailure(res.status, res.statusText, await res.json().catch(() => null)) }
      return { json: await readJsonAnswer<ValuesResponse>('/api/values', res) }
    })
    if (ticket !== valuesTicket)
      return
    if (answer.failed) {
      failure.value = answer.failed
      return
    }
    units.value = unitsOfAnswer(answer.json)
    values.value = answer.json.values ?? []
  }
  catch (e: any) {
    if (ticket === valuesTicket)
      failure.value = failureOfFetch(e)
  }
  finally {
    if (ticket === valuesTicket)
      pending.value = false
  }
}

// the station, or the units: one request for either, or both together
watch([station, unitsAsked], ([s]) => {
  if (s)
    void fetchValues(s)
})

onMounted(async () => {
  if (!stationId.value)
    return
  await loadStation(stationId.value)
  // a station that was found has its values asked for by the watcher above, which holds the loading line until they are in
  if (!station.value)
    pending.value = false
})
</script>

<template>
  <div class="min-h-screen bg-white dark:bg-gray-950 flex flex-col">
    <!-- Minimal header -->
    <div class="flex items-center justify-between px-4 py-2 border-b border-gray-100 dark:border-gray-800 bg-white/90 dark:bg-gray-950/90 backdrop-blur-sm shrink-0">
      <div class="flex items-center gap-2 min-w-0">
        <img src="/icon.svg" alt="Wetterdienst" class="w-5 h-5 shrink-0">
        <span class="text-sm font-semibold text-gray-700 dark:text-gray-200 truncate">
          {{ station ? station.name : t('meteogram.title') }}
        </span>
        <span v-if="station" class="text-xs text-gray-500 dark:text-gray-400 shrink-0">({{ station.station_id }})</span>
      </div>
      <a
        :href="localePath(station ? `/meteogram?station=${station.station_id}` : '/meteogram')"
        target="_blank"
        rel="noopener"
        class="inline-flex items-center gap-1 text-xs text-primary-700 hover:text-primary-800 dark:text-primary-400 dark:hover:text-primary-300 shrink-0 ml-2"
        :title="t('widget.openFull')"
      >
        {{ t('common.open') }}
        <UIcon name="i-ph-arrow-square-out" class="w-3 h-3" />
      </a>
    </div>

    <!-- Content: the page's main landmark; the one of app.vue's shell is not around the widget (Lighthouse, landmark-one-main) -->
    <main ref="mainRegion" tabindex="-1" class="flex-1 overflow-hidden outline-none">
      <i18n-t v-if="!stationId" keypath="widget.noStation" tag="div" class="flex items-center justify-center h-full py-16 text-gray-600 dark:text-gray-400 text-sm" scope="global">
        <template #param>
          <code class="mx-1 px-1 bg-gray-100 dark:bg-gray-800 rounded">?station=XXXXX</code>
        </template>
      </i18n-t>

      <div v-else-if="pending" class="flex items-center justify-center gap-2 py-16 text-gray-500 dark:text-gray-400 text-sm">
        <UIcon name="i-ph-circle-notch" class="w-4 h-4 animate-spin text-primary-600 dark:text-primary-500" />
        {{ t('widget.loading') }}
      </div>

      <!-- small and embedded: the text wraps and the Retry stands under it, in a frame as narrow as 320 px and as low as the notice -->
      <div v-else-if="error" ref="failureNotice" class="flex flex-col items-center justify-center gap-3 px-4 py-8 text-center" data-testid="widget-failure">
        <p role="alert" class="min-w-0 break-words text-sm text-red-600 dark:text-red-400">
          {{ error }}
        </p>
        <!-- an id the backend does not know is not a failure to try again -->
        <RetryButton v-if="failure?.kind !== 'stationNotFound'" data-testid="widget-retry" @retry="retryFailed" />
      </div>

      <div v-else-if="station && values.length > 0" class="p-3">
        <Meteogram
          :values="values"
          :station-name="station.name"
          :station-coords="{ latitude: station.latitude, longitude: station.longitude }"
          :widget="true"
          :units="units"
        />
      </div>

      <UEmpty
        v-else-if="station && !pending"
        size="sm"
        icon="i-ph-cloud-slash"
        :title="t('widget.noData')"
      />
    </main>

    <!-- Attribution footer -->
    <div class="shrink-0 px-4 py-1.5 border-t border-gray-100 dark:border-gray-800 text-center">
      <a
        href="https://github.com/earthobservations/wetterdienst"
        target="_blank"
        rel="noopener"
        class="text-[10px] text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-300"
      >
        {{ t('widget.poweredBy') }}
      </a>
    </div>
  </div>
</template>
