<script setup lang="ts">
const { t } = useI18n()

// the title says which page this is: WCAG 2.4.2, and what a screen reader announces after a navigation
useHead({ title: () => t('api.title') })

// Whether this backend serves an MCP endpoint at all: it lives behind the optional `[mcp]` extra,
// so an instance installed without it has no MCP route and must not be told to point a client at
// one. The backend reports it next to its version, which is the only thing the card waits for.
// `useAsyncData` with a key of its own rather than `useFetch`: the answer is a fact about the backend, not page state, and
// `useFetch` would key it by URL and hand back whatever the app shell already cached for
// /api/version -- which is the version, fetched before this page existed. It is read on the server (GH-4668), where the
// page is drawn, and the browser takes the answer from the page's payload. A backend that is down is no answer: the card is left out.
const { data: backend, refresh: askBackend } = await useAsyncData(
  'api-page-backend',
  (_, { signal }) => $fetch<{ version: string, mcp_enabled?: boolean, mcp_path?: string | null }>('/api/version', { ...API_FETCH_FOR_PAGE, signal }).catch(() => null),
  // the wait is the asking's, not the request's: a server-side `$fetch` of this app's own route does not carry a timeout of its own
  // `null` is no answer, as a failure is (a timeout is a failure of the asking and leaves the data `undefined`)
  { timeout: import.meta.server ? SERVER_TIMEOUT_MS : undefined, default: () => null },
)
// an answer the server could not get (the backend was restarting, or slow) is the page's payload: the browser asks again once it has the page
onMounted(() => {
  if (!backend.value)
    void askBackend()
})
const mcpEnabled = computed(() => backend.value?.mcp_enabled === true)

// The MCP endpoint is served on this app's own origin: the app proxies /mcp through to the
// backend, preserving the streamable-HTTP transport. Reading the origin rather than hard-coding
// the public URL means the snippet is also correct on a self-hosted or local instance. The path is
// the pinned one the backend reports (`/mcp/v1`), so a client configured from here does not move
// with the next version; a backend that predates the versioned path reports none and only has `/mcp`.
// The server reads the address from the proxy in front of it, as the browser has it in its window.
const origin = useRequestURL({ xForwardedHost: true, xForwardedProto: true }).origin
const mcpUrl = computed(() => `${origin}${backend.value?.mcp_path ?? '/mcp'}`)
const mcpClientConfig = computed(() => JSON.stringify(
  { mcpServers: { wetterdienst: { url: mcpUrl.value } } },
  null,
  2,
))

const endpoints = [
  { name: 'providers', path: '/api/providers', descKey: 'api.endpoints.providers' },
  { name: 'coverage', path: '/api/coverage?provider=dwd&network=observation', descKey: 'api.endpoints.coverage' },
  { name: 'stations', path: '/api/stations', descKey: 'api.endpoints.stations' },
  { name: 'history', path: '/api/history', descKey: 'api.endpoints.history' },
  { name: 'values', path: '/api/values', descKey: 'api.endpoints.values' },
  { name: 'interpolate', path: '/api/interpolate', descKey: 'api.endpoints.interpolate' },
  { name: 'summarize', path: '/api/summarize', descKey: 'api.endpoints.summarize' },
]

const examples = [
  { nameKey: 'api.examples.stationsDwd', path: '/api/stations?provider=dwd&network=observation&parameters=daily/kl&periods=recent&all=true' },
  { nameKey: 'api.examples.historyDwd', path: '/api/history?provider=dwd&network=observation&parameters=daily/kl&stations=00011' },
  { nameKey: 'api.examples.valuesDwd', path: '/api/values?provider=dwd&network=observation&parameters=daily/kl&periods=recent&stations=00011' },
  { nameKey: 'api.examples.interpolateDwd', path: '/api/interpolate?provider=dwd&network=observation&parameters=daily/kl/temperature_air_mean_2m&station=00071&timestamp=1986-10-31/1986-11-01' },
  { nameKey: 'api.examples.summarizeDwd', path: '/api/summarize?provider=dwd&network=observation&parameters=daily/kl/temperature_air_mean_2m&station=00071&timestamp=1986-10-31/1986-11-01' },
]
</script>

<template>
  <div class="frame">
    <PageHeader :title="t('api.title')" :lede="t('api.subtitle')" />
    <div class="page-body" data-width="medium">
      <UCard>
        <template #header>
          <div class="flex items-center gap-2">
            <UIcon name="i-ph-lightning" class="text-primary-600 dark:text-primary-500 shrink-0" />
            <h2 class="text-lg font-bold">
              {{ t('api.introTitle') }}
            </h2>
          </div>
        </template>
        <i18n-t keypath="api.introText" tag="p" class="text-gray-600 dark:text-gray-400" scope="global">
          <template #datasetPath>
            <code class="bg-gray-100 dark:bg-gray-800 px-1 rounded">resolution/dataset</code>
          </template>
          <template #parameterPath>
            <code class="bg-gray-100 dark:bg-gray-800 px-1 rounded">resolution/dataset/parameter</code>
          </template>
        </i18n-t>
      </UCard>

      <UCard>
        <template #header>
          <div class="flex items-center gap-2">
            <UIcon name="i-ph-code" class="text-primary-600 dark:text-primary-500 shrink-0" />
            <h2 class="text-lg font-bold">
              {{ t('api.endpointsTitle') }}
            </h2>
          </div>
        </template>
        <div class="space-y-3">
          <div v-for="endpoint in endpoints" :key="endpoint.name" class="flex items-start gap-3">
            <UButton
              :to="endpoint.path"
              target="_blank"
              size="sm"
              variant="outline"
              class="font-mono shrink-0"
            >
              {{ endpoint.name }}
            </UButton>
            <span class="text-sm text-gray-600 dark:text-gray-400 pt-1">{{ t(endpoint.descKey) }}</span>
          </div>
        </div>
      </UCard>

      <UCard>
        <template #header>
          <div class="flex items-center gap-2">
            <UIcon name="i-ph-terminal-window" class="text-primary-600 dark:text-primary-500 shrink-0" />
            <h2 class="text-lg font-bold">
              {{ t('api.examplesTitle') }}
            </h2>
          </div>
        </template>
        <div class="space-y-2">
          <div v-for="example in examples" :key="example.nameKey">
            <UButton
              :to="example.path"
              target="_blank"
              size="sm"
              variant="link"
              class="text-left"
            >
              {{ t(example.nameKey) }}
            </UButton>
          </div>
        </div>
      </UCard>

      <UCard>
        <template #header>
          <div class="flex items-center gap-2">
            <UIcon name="i-ph-file-code" class="text-primary-600 dark:text-primary-500 shrink-0" />
            <h2 class="text-lg font-bold">
              {{ t('api.formatsTitle') }}
            </h2>
          </div>
        </template>
        <i18n-t keypath="api.formatsText" tag="p" class="text-gray-600 dark:text-gray-400 mb-4" scope="global">
          <template #format>
            <code class="bg-gray-100 dark:bg-gray-800 px-1 rounded">format</code>
          </template>
        </i18n-t>
        <ul class="list-disc list-inside space-y-1 text-gray-600 dark:text-gray-400">
          <li><code class="bg-gray-100 dark:bg-gray-800 px-1 rounded">json</code> - {{ t('api.formatJson') }}</li>
          <li><code class="bg-gray-100 dark:bg-gray-800 px-1 rounded">csv</code> - {{ t('api.formatCsv') }}</li>
          <li><code class="bg-gray-100 dark:bg-gray-800 px-1 rounded">geojson</code> - {{ t('api.formatGeojson') }}</li>
        </ul>
      </UCard>

      <UCard>
        <template #header>
          <div class="flex items-center gap-2">
            <UIcon name="i-ph-package" class="text-primary-600 dark:text-primary-500 shrink-0" />
            <h2 class="text-lg font-bold">
              {{ t('api.answersTitle') }}
            </h2>
          </div>
        </template>
        <p class="text-gray-600 dark:text-gray-400">
          {{ t('api.answersText') }}
        </p>
        <p class="mt-4 text-gray-600 dark:text-gray-400">
          {{ t('api.referenceText') }}
          <NuxtLink to="/docs/rest-api/reference" external class="text-primary-700 dark:text-primary-500 underline hover:no-underline">
            {{ t('api.referenceLink') }}
          </NuxtLink>
        </p>
      </UCard>

      <UCard v-if="mcpEnabled">
        <template #header>
          <div class="flex items-center gap-2">
            <UIcon name="i-ph-robot" class="text-primary-600 dark:text-primary-500 shrink-0" />
            <h2 class="text-lg font-bold">
              {{ t('api.mcpTitle') }}
            </h2>
          </div>
        </template>
        <p class="text-gray-600 dark:text-gray-400 mb-4">
          {{ t('api.mcpText') }}
        </p>
        <p class="text-gray-600 dark:text-gray-400 mb-2">
          {{ t('api.mcpUrlLabel') }}
        </p>
        <pre class="bg-gray-100 dark:bg-gray-800 rounded p-3 mb-4 overflow-x-auto text-sm"><code>{{ mcpUrl }}</code></pre>
        <p class="text-gray-600 dark:text-gray-400 mb-2">
          {{ t('api.mcpClientLabel') }}
        </p>
        <pre class="bg-gray-100 dark:bg-gray-800 rounded p-3 mb-4 overflow-x-auto text-sm"><code>{{ mcpClientConfig }}</code></pre>
        <p class="text-sm text-gray-500 dark:text-gray-400">
          {{ t('api.mcpNoAuth') }}
        </p>
        <UButton
          to="/docs/usage/restapi#mcp-endpoint"
          size="sm"
          variant="link"
          icon="i-ph-book-open-text"
          class="px-0"
        >
          {{ t('api.mcpDocs') }}
        </UButton>
      </UCard>

      <UCard>
        <template #header>
          <div class="flex items-center gap-2">
            <UIcon name="i-ph-list-bullets" class="text-primary-600 dark:text-primary-500 shrink-0" />
            <h2 class="text-lg font-bold">
              {{ t('api.commonParamsTitle') }}
            </h2>
          </div>
        </template>
        <div class="overflow-x-auto">
          <table class="w-full text-sm">
            <thead>
              <tr class="border-b dark:border-gray-700">
                <th class="text-left py-2 pr-4">
                  {{ t('api.paramHeader') }}
                </th>
                <th class="text-left py-2">
                  {{ t('api.descHeader') }}
                </th>
              </tr>
            </thead>
            <tbody class="text-gray-600 dark:text-gray-400">
              <tr class="border-b dark:border-gray-700">
                <td class="py-2 pr-4">
                  <code class="bg-gray-100 dark:bg-gray-800 px-1 rounded">provider</code>
                </td>
                <td class="py-2">
                  {{ t('api.params.provider') }}
                </td>
              </tr>
              <tr class="border-b dark:border-gray-700">
                <td class="py-2 pr-4">
                  <code class="bg-gray-100 dark:bg-gray-800 px-1 rounded">network</code>
                </td>
                <td class="py-2">
                  {{ t('api.params.network') }}
                </td>
              </tr>
              <tr class="border-b dark:border-gray-700">
                <td class="py-2 pr-4">
                  <code class="bg-gray-100 dark:bg-gray-800 px-1 rounded">parameters</code>
                </td>
                <td class="py-2">
                  {{ t('api.params.parameters') }}
                </td>
              </tr>
              <tr class="border-b dark:border-gray-700">
                <td class="py-2 pr-4">
                  <code class="bg-gray-100 dark:bg-gray-800 px-1 rounded">stations</code>
                </td>
                <td class="py-2">
                  {{ t('api.params.stations') }}
                </td>
              </tr>
              <tr class="border-b dark:border-gray-700">
                <td class="py-2 pr-4">
                  <code class="bg-gray-100 dark:bg-gray-800 px-1 rounded">timestamp</code>
                </td>
                <td class="py-2">
                  {{ t('api.params.timestamp') }}
                </td>
              </tr>
              <tr>
                <td class="py-2 pr-4">
                  <code class="bg-gray-100 dark:bg-gray-800 px-1 rounded">format</code>
                </td>
                <td class="py-2">
                  {{ t('api.params.format') }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </UCard>
    </div>
  </div>
</template>
