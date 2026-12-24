<script setup lang="ts">
import type { ProviderNetworkCoverageAnswer } from '#shared/types/api'
import { CATALOGUE_TIMEOUT_MS, gaveUpWaiting } from '~/utils/within-deadline'

// The resolutions and datasets of one network, with the parameters of each: the coverage of that network (`GET /api/coverage`), which the list of
// providers does not carry. It is part of the provider's page, so it is read and drawn on the server (GH-4668): a crawler reads which resolutions, datasets
// and parameters a provider has in the HTML, and the browser takes the answer from the page's payload. Only what the page shows is kept (`transform`): the
// answer is some 100 kilobytes for a large network, with a unit and a description for every parameter, and the payload of the page carries what is kept.
// The description (the backend's, in English) is shown for a small network, whose list is short; a large network (DWD's observations have 246 parameters,
// the phenology 404) lists the names.
const props = defineProps<{
  provider: string
  network: string
  /** The kind of data of the network (`observation`, `forecast`, `derived`), for the sentence that sums the network up */
  kind: string
  /** Who publishes it, as the network's copyright says */
  source: string
  /** How many parameters the network has (`GET /api/providers`) */
  parameters: number
  /** Whether this server can read the network (it has the credentials the network asks for): the stations of one it cannot are no link to offer */
  readable?: boolean
}>()

/** The networks up to this many parameters list each with its description, and have their lists open: they are short */
const SMALL_NETWORK = 60

const { t, te } = useI18n()
const { resolutionLabel, datasetLabel, parameterLabel } = useParameterLabel()
const small = props.parameters <= SMALL_NETWORK

/** The datasets of each resolution, with their parameters, in the order the backend lists them */
function namesOf(answer: ProviderNetworkCoverageAnswer): Array<{ name: string, datasets: Array<{ name: string, parameters: Array<{ name: string, description: string | null }> }> }> {
  return Object.entries(answer?.resolutions ?? {}).map(([name, resolution]) => ({
    name,
    datasets: Object.entries(resolution?.datasets ?? {}).map(([dataset, content]) => ({
      name: dataset,
      parameters: content.parameters.map(parameter => ({ name: parameter.name, description: small ? parameter.description ?? null : null })),
    })),
  }))
}

const { data, status, pending, error, refresh } = useFetch('/api/coverage', {
  key: () => `network-coverage/${props.provider}/${props.network}`,
  query: { provider: props.provider, network: props.network },
  watch: false,
  transform: namesOf,
  ...API_FETCH_FOR_PAGE,
  // the browser gives the answer up too, as for the list of providers (`useProviders`, GH-5079)
  ...(import.meta.client ? { timeout: CATALOGUE_TIMEOUT_MS } : {}),
})

// what the server could not get is asked for again by the browser
onMounted(() => {
  if (error.value)
    void refresh()
})

const resolutions = computed(() => data.value ?? [])
// the network in a sentence: its kind of data, who publishes it, and the numbers and names of what it offers
const summary = computed(() => t('providers.networkSummary', {
  network: props.network,
  kind: te(`seo.kinds.${props.kind}`) ? t(`seo.kinds.${props.kind}`) : props.kind,
  // "©" is the mark of the line the network's copyright is, not a word of the sentence
  source: props.source.replace(/^©\s*/, ''),
  parameters: resolutions.value.reduce((sum, resolution) => sum + resolution.datasets.reduce((inner, dataset) => inner + dataset.parameters.length, 0), 0),
  datasets: resolutions.value.reduce((sum, resolution) => sum + resolution.datasets.length, 0),
  resolutions: resolutions.value.map(resolution => resolutionLabel(resolution.name)).join(', '),
}))
// `resolution/dataset` of the first dataset, which the example of the stations asks for
const firstDataset = computed(() => {
  const resolution = resolutions.value.find(entry => entry.datasets.length > 0)
  return resolution ? `${resolution.name}/${resolution.datasets[0]!.name}` : ''
})
const failure = computed(() => error.value ? describeFetchError(error.value) : '')
// asked again when the connection returns (GH-4866), as the Retry would
useRetryWhenOnline(() => !!failure.value && !pending.value, () => refresh())
</script>

<template>
  <div class="network-coverage" :data-network="network">
    <UAlert
      v-if="failure"
      color="error"
      variant="subtle"
      icon="i-ph-warning-circle"
      :title="t('common.requestFailed')"
      :description="gaveUpWaiting(error) ? undefined : failure"
      :actions="[{ label: t('common.retry'), onClick: () => refresh() }]"
    />
    <UEmpty v-else-if="status !== 'success'" loading :title="t('common.loading')" />
    <template v-else>
      <p class="mb-3 text-sm text-gray-600 dark:text-gray-400">
        {{ summary }}
      </p>
      <dl class="grid grid-cols-1 sm:grid-cols-[minmax(8rem,12rem)_1fr] gap-x-4 gap-y-3 text-sm">
        <template v-for="resolution in resolutions" :key="resolution.name">
          <dt class="font-medium">
            {{ resolutionLabel(resolution.name) }}
          </dt>
          <dd class="text-gray-600 dark:text-gray-400">
            <ul class="space-y-1">
              <li v-for="dataset in resolution.datasets" :key="dataset.name">
                <!-- the parameters of a dataset are in the page, behind the dataset's name: open for a small network, which a reader sees whole, and a list to open for a large one -->
                <details :open="small">
                  <summary class="cursor-pointer">
                    {{ datasetLabel(dataset.name) }}
                    <span class="text-xs text-gray-500 dark:text-gray-400">({{ dataset.parameters.length }})</span>
                  </summary>
                  <ul class="space-y-1 pt-1 ps-4">
                    <li v-for="parameter in dataset.parameters" :key="parameter.name">
                      <span class="font-medium">{{ parameterLabel(parameter.name) }}</span><template v-if="parameter.description">
                        {{ t('common.colon') }} {{ parameter.description }}
                      </template>
                    </li>
                  </ul>
                </details>
              </li>
            </ul>
          </dd>
        </template>
      </dl>
      <!-- the same data without the app: the answers of the REST API for this network, which a link opens -->
      <ul class="mt-3 list-disc space-y-1 ps-5 text-sm" :aria-label="t('providers.examplesTitle')">
        <li>
          <a :href="`/api/coverage?provider=${provider}&network=${network}`" rel="nofollow" class="text-primary-700 dark:text-primary-500 underline hover:no-underline">{{ t('providers.exampleCoverage', { network }) }}</a>
        </li>
        <li v-if="firstDataset && readable !== false">
          <a :href="`/api/stations?provider=${provider}&network=${network}&parameters=${firstDataset}&all=true`" rel="nofollow" class="text-primary-700 dark:text-primary-500 underline hover:no-underline">{{ t('providers.exampleStations', { network }) }}</a>
        </li>
      </ul>
    </template>
  </div>
</template>
