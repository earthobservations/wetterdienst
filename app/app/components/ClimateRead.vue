<script setup lang="ts" generic="T">
import type { ResponseWarning, Station, StatisticsResponse } from '#shared/types/api'
import type { ClimateSource } from '~/utils/climate-model'
import type { ProviderTerms } from '~/utils/provider-credit'
import { API_FETCH } from '~/utils/api-answer'
import { describeFetchError } from '~/utils/api-error'

// One view of the climate of a place (GH-4791): the `statistics` requests it needs of the station, what is shown while they are out, where they fail and where
// the provider did not deliver everything, and under the view (the slot) what is to be said of the source. A view that is not shown asks for nothing; one that
// has its answer keeps it.

/** One request of `statistics`, given up with the read it belongs to */
export type ClimateStatistics = (query: Record<string, string>) => Promise<StatisticsResponse>

const props = defineProps<{
  station: Station
  source: ClimateSource
  active: boolean
  /** The view's requests: what is made of the answers, and the answers themselves, whose source and warnings are told */
  read: (statistics: ClimateStatistics, source: ClimateSource, station: string) => Promise<{ data: T, answers: StatisticsResponse[] }>
  /** Whether the station has climate stripes to link to */
  stripes: boolean
  /** What the test ids of the view start with */
  testid: string
}>()
defineSlots<{ default: (props: { data: T, station: Station, source: ClimateSource, partial: boolean }) => unknown }>()

const { t } = useI18n()
const localePath = useAppLocalePath()

interface Loaded { station: Station, source: ClimateSource, data: T, provider: ProviderTerms | null, warnings: ResponseWarning[] }
const loaded = shallowRef<Loaded | null>(null)
const loading = ref(false)
const failure = ref<string | null>(null)
/** How often the read has failed, so that a Retry that fails too is announced again */
const failures = ref(0)
let controller: AbortController | null = null
/** The station that is shown or asked for */
let asked: string | null = null

/** With `retrying`, what is on the screen stays, with its busy Retry, until there is an answer */
async function load(retrying = false) {
  const station = props.station
  const source = props.source
  controller?.abort()
  asked = station.station_id
  if (!retrying) {
    failure.value = null
    loaded.value = null
  }
  const mine = controller = new AbortController()
  loading.value = true
  try {
    const { data, answers } = await props.read(query => $fetch<StatisticsResponse>('/api/statistics', { query, ...API_FETCH, signal: mine.signal }), source, station.station_id)
    if (controller !== mine)
      return
    failure.value = null
    const provider = answers.find(answer => answer.metadata?.provider)?.metadata?.provider
    loaded.value = {
      station,
      source,
      data,
      provider: provider ? { attribution: provider.attribution ?? null, license: provider.license ?? null } : null,
      // what a reader must know of the answer: an outage, a cut answer or the mirror of NOAA's data, not the notes of `statistics` on its own rules
      warnings: answers.flatMap(answer => answer.metadata?.warnings ?? []).filter(warning => ['file-skipped', 'timeout-partial', 'source-fallback'].includes(warning.code)).filter((warning, index, all) => all.findIndex(other => other.code === warning.code) === index),
    }
  }
  catch (error) {
    if (controller === mine && !mine.signal.aborted) {
      // (a Retry of a partial answer that fails leaves what there is on the screen, and says so beside it)
      failure.value = describeFetchError(error)
      failures.value++
    }
  }
  finally {
    if (controller === mine)
      loading.value = false
  }
}
watch([() => props.station.station_id, () => props.active], ([station, active]) => {
  if (station === asked) {
    // one that failed is asked again when it is shown again: the connection may be back since
    if (active && failure.value && !loaded.value)
      void load()
    return
  }
  if (active) {
    void load()
    return
  }
  // another station while the view is away: what it had is of the one before
  controller?.abort()
  asked = null
  loaded.value = null
  failure.value = null
}, { immediate: true })
const { busy: retrying, retry } = useRetry(() => load(true))
useRetryWhenOnline(() => props.active && !!failure.value, retry)
onBeforeUnmount(() => controller?.abort())

/** The provider did not deliver a file, or the server did not read everything in time: what is missing is no fact about the station */
const partial = computed(() => !!loaded.value?.warnings.some(warning => warning.code === 'file-skipped' || warning.code === 'timeout-partial'))

// for the tour (GH-4791): whether the view is there or what failed, and the asking again in place. A partial answer may
// lack what a step marks, so it is a failure to the tour
const outage = computed(() => t(loaded.value?.source === 'ghcn' ? 'compare.ghcn.outage' : 'compare.honesty.outage'))
defineExpose({
  tourStatus: computed(() => ({ drawn: !!loaded.value && !partial.value, failure: failure.value ?? (partial.value ? outage.value : null) })),
  tourRetry: () => {
    if (!loading.value && !failure.value && !partial.value)
      return false
    void load()
    return true
  },
})

// the notices with a Retry take themselves away where it works: the focus goes on to what it was for
const resultBox = useTemplateRef<HTMLElement>('resultBox')
const readNotice = useTemplateRef<HTMLElement>('readNotice')
useFocusAfterRetry(() => !!failure.value && !loaded.value, readNotice, resultBox)
const partialNotice = useTemplateRef<HTMLElement>('partialNotice')
useFocusAfterRetry(partial, partialNotice, resultBox)
</script>

<template>
  <div v-if="loading && !retrying" role="status" data-example-result class="flex h-64 items-center justify-center gap-2 text-muted">
    <UIcon name="i-ph-circle-notch" class="animate-spin" />{{ t('common.loading') }}
  </div>
  <div v-else-if="failure && !loaded" ref="readNotice" data-example-result class="flex h-40 flex-col items-center justify-center gap-2 text-center">
    <div :key="failures" role="alert" class="flex flex-col gap-2">
      <span class="font-medium">{{ t('dataViewer.fetchError') }}</span>
      <span class="text-sm">{{ failure }}</span>
    </div>
    <RetryButton :busy="retrying" @retry="retry" />
  </div>
  <div v-else-if="loaded" ref="resultBox" tabindex="-1" class="flex flex-col gap-4" :data-testid="`${testid}-result`">
    <ResponseWarnings v-if="loaded.warnings.length" :warnings="loaded.warnings" />
    <div v-if="partial" ref="partialNotice" class="flex flex-col items-start gap-2" :data-testid="`${testid}-partial`">
      <p class="text-sm">
        {{ outage }}
      </p>
      <p v-if="failure" :key="failures" role="alert" class="text-sm text-error">
        {{ t('dataViewer.fetchError') }}{{ t('common.colon') }} {{ failure }}
      </p>
      <RetryButton :busy="retrying" @retry="retry" />
    </div>

    <slot :data="loaded.data" :station="loaded.station" :source="loaded.source" :partial="partial" />

    <p class="text-sm text-muted">
      {{ t(loaded.source === 'ghcn' ? 'climate.ghcnNote' : 'climate.preliminary') }}
    </p>
    <ProviderCredit :terms="loaded.provider" derived />
    <NuxtLink v-if="stripes" :to="localePath(`/stripes?${loaded.source === 'ghcn' ? 'provider=noaa&network=ghcn&' : ''}station=${loaded.station.station_id}`)" class="text-sm text-primary underline">
      {{ t('climate.openStripes') }}
    </NuxtLink>
  </div>
</template>
