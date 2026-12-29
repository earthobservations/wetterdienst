<script setup lang="ts">
import type { GlossaryEntry, GlossaryResponse } from '#shared/types/api'
import { explorerParameterAddress } from '~/utils/docs-links'
import { parameterNetworks, shownAtFirst } from '~/utils/glossary-networks'
import { explorerOffers } from '~/utils/provider-tools'
import { CATALOGUE_TIMEOUT_MS, gaveUpWaiting } from '~/utils/within-deadline'

/** The networks that have one parameter, asked for when the reader opens it on the glossary page (GH-4875) */
const props = defineProps<{ parameter: string }>()

const { t, locale } = useI18n()
const localePath = useAppLocalePath()
const { parameterLabel, resolutionLabel } = useParameterLabel()
const { networkKindLabel } = useNetworkKindLabel()

// in the browser alone: the page is drawn without it, also where the address names the parameter
const asked = useFetch('/api/glossary', {
  key: `glossary-networks-${props.parameter}`,
  query: { parameter: props.parameter },
  // the entry named; null where the backend says nothing of networks (an older one)
  transform: (answer: GlossaryResponse): Pick<GlossaryEntry, 'networks'> => ({ networks: answer.parameters.find(entry => entry.name === props.parameter)?.networks }),
  server: false,
  ...API_FETCH,
  timeout: CATALOGUE_TIMEOUT_MS,
})
const { data: providerList, error: providerError, refresh: refreshProviders } = useProviders()

const answered = computed(() => asked.data.value)
const olderBackend = computed(() => !!answered.value && !answered.value.networks)
const none = computed(() => answered.value?.networks?.length === 0)
const error = computed(() => (!answered.value && asked.error.value) || (answered.value?.networks?.length && !providerList.value && providerError.value) || undefined)
const networks = computed(() => answered.value?.networks && providerList.value
  ? parameterNetworks(answered.value.networks, providerList.value.providers, locale.value)
  : undefined)

const { busy: retrying, retry } = useRetry(() => Promise.all([
  answered.value ? undefined : asked.refresh(),
  providerList.value ? undefined : refreshProviders(),
]))
const failed = computed(() => !!error.value || (retrying.value && !networks.value))
useRetryWhenOnline(() => !!error.value, retry)
const failures = ref(0)
watch(error, (value) => {
  if (value)
    failures.value++
})
const notice = useTemplateRef<HTMLElement>('notice')
const root = useTemplateRef<HTMLElement>('root')
useFocusAfterRetry(failed, notice, () => root.value)

// a provider with several of the networks has each told apart by its code
const repeated = computed(() => {
  const providers = (networks.value ?? []).map(network => network.provider)
  return new Set(providers.filter((provider, index) => providers.indexOf(provider) !== index))
})

const all = ref(false)
const shown = computed(() => {
  const list = networks.value ?? []
  return all.value ? list : list.slice(0, shownAtFirst(list.length))
})
const list = useTemplateRef<HTMLElement>('list')
async function showAll() {
  const first = shown.value.length
  all.value = true
  await nextTick()
  // the button is gone with its press: the focus goes on to the first network it brought
  ;(list.value?.children[first] as HTMLElement | undefined)?.focus()
}
</script>

<template>
  <div ref="root" tabindex="-1" data-testid="glossary-networks">
    <template v-if="!olderBackend">
      <div v-if="failed" ref="notice">
        <UAlert color="error" variant="subtle" icon="i-ph-warning-circle">
          <template #title>
            <span :key="failures" role="alert">{{ t('glossary.networks.failed') }}</span>
          </template>
          <template v-if="error && !gaveUpWaiting(error)" #description>
            {{ describeFetchError(error) }}
          </template>
          <template #actions>
            <RetryButton :busy="retrying" @retry="retry" />
          </template>
        </UAlert>
      </div>
      <p v-else-if="none" role="status" class="text-sm">
        {{ t('glossary.networks.none') }}
      </p>
      <p v-else-if="!networks" role="status" class="flex items-center gap-2 text-sm text-gray-600 dark:text-gray-400">
        <UIcon name="i-ph-spinner-gap" class="animate-spin shrink-0" aria-hidden="true" />
        {{ t('glossary.networks.loading') }}
      </p>
      <template v-else>
        <p role="status" class="text-sm font-medium">
          {{ t(networks.some(network => explorerOffers(network.about)) ? 'glossary.networks.summary' : 'glossary.networks.count', { count: networks.length }, networks.length) }}
        </p>
        <ul ref="list" class="mt-2 divide-y divide-default border-y border-default">
          <li
            v-for="network in shown"
            :key="`${network.provider}/${network.network}`"
            tabindex="-1"
            class="flex flex-col gap-1.5 py-2 text-sm sm:flex-row sm:items-center sm:justify-between sm:gap-3"
          >
            <div class="flex flex-wrap items-center gap-x-1.5 gap-y-1">
              <span class="font-medium">{{ network.country || t('providers.multinational') }}</span>
              <span aria-hidden="true">·</span>
              <NuxtLink :to="localePath(`/providers/${network.provider}`)" class="text-primary-700 dark:text-primary-500 underline hover:no-underline">
                {{ network.name }}
              </NuxtLink>
              <code v-if="repeated.has(network.provider)" class="text-xs break-all">{{ network.network }}</code>
              <UBadge v-if="network.about.kind !== 'observation'" :label="networkKindLabel(network.about.kind)" color="neutral" variant="subtle" />
              <UBadge v-if="network.about.extent?.scope === 'global'" :label="t('glossary.networks.worldwide')" color="neutral" variant="outline" icon="i-ph-globe" />
              <UBadge v-if="network.about.auth" :label="t('providers.keyRequired')" color="neutral" variant="outline" icon="i-ph-key" />
            </div>
            <div v-if="explorerOffers(network.about)" class="flex flex-wrap gap-2 sm:justify-end">
              <UButton
                v-for="resolution in network.resolutions"
                :key="resolution"
                :to="localePath(explorerParameterAddress(network.provider, network.network, resolution, parameter))"
                :aria-label="t('glossary.networks.open', { resolution: resolutionLabel(resolution), network: `${network.name} ${network.network}`, parameter: parameterLabel(parameter) })"
                :label="resolutionLabel(resolution)"
                color="neutral"
                variant="outline"
                size="sm"
              />
            </div>
            <p v-else class="text-gray-600 dark:text-gray-400 sm:text-right">
              {{ network.resolutions.map(resolutionLabel).join(', ') }}
            </p>
          </li>
        </ul>
        <p v-if="shown.some(network => !explorerOffers(network.about))" class="mt-2 text-xs text-gray-600 dark:text-gray-400">
          {{ t('glossary.networks.noKey') }}
        </p>
        <UButton
          v-if="shown.length < networks.length"
          class="mt-2"
          color="neutral"
          variant="soft"
          size="sm"
          :label="t('glossary.networks.showAll', { count: networks.length })"
          @click="showAll"
        />
      </template>
    </template>
  </div>
</template>
