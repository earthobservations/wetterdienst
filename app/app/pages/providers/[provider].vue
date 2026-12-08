<script setup lang="ts">
import type { ProviderNetwork } from '#shared/types/api'
import { canonicalUrl, providerPath, providerSeoText } from '#shared/utils/seo'

const { t, locale } = useI18n()
const route = useRoute()
const config = useRuntimeConfig()
const { networkKindLabel } = useNetworkKindLabel()

const { data, pending, error, refresh } = useProviders()

const id = computed(() => String(route.params.provider ?? '').toLowerCase())
const provider = computed(() => data.value?.providers.find(candidate => candidate.provider === id.value))
const failure = computed(() => error.value ? describeFetchError(error.value) : '')

// The title says which provider this is (WCAG 2.4.2), once the provider is known. The description, the canonical link
// and the og and twitter tags say the same as the server's shell does for this path (`server/utils/seoHead.ts`,
// GH-4119): the text of both is `providerSeoText`. Until the provider is known, and for an id that is not one, they are
// left to `app/app.vue`, which tells the path as the site with no canonical link.
const seoText = computed(() => provider.value ? providerSeoText(provider.value, locale.value, t) : undefined)
const canonical = computed(() => provider.value ? canonicalUrl(config.public.siteUrl, providerPath(provider.value.provider)) : undefined)
useHead(() => ({
  title: provider.value?.name_english,
  link: canonical.value ? [{ rel: 'canonical', href: canonical.value }] : [],
}))
useSeoMeta({
  description: () => seoText.value?.description,
  ogTitle: () => seoText.value?.title,
  ogDescription: () => seoText.value?.description,
  ogUrl: canonical,
  twitterTitle: () => seoText.value?.title,
  twitterDescription: () => seoText.value?.description,
})

// the networks that have stations and values, which the explorer can be opened on
const TIMESERIES = EXPLORER_KINDS

// The explorer's own selection offers a network that needs credentials only where the server has them (`configured`, true for
// a network that needs none), and clears one it was sent to without a word, so a link to it leads to an empty explorer (GH-4647).
function explorerOffered(network: ProviderNetwork): boolean {
  return TIMESERIES.includes(network.kind) && (!network.auth || network.configured)
}
function lacksCredentials(network: ProviderNetwork): boolean {
  return TIMESERIES.includes(network.kind) && network.auth && !network.configured
}

// the station history is a DWD observation page (it restricts itself to the network)
function hasHistory(network: ProviderNetwork): boolean {
  return id.value === 'dwd' && network.network === 'observation'
}

// The Clipboard API exists only in a secure context, so the button is there where it works. A browser
// that refuses the write (no permission, no focus) is left as it was: there is nothing a notice could
// ask the reader to do about it.
const canCopy = typeof navigator !== 'undefined' && !!navigator.clipboard?.writeText
const copied = ref(false)
let copiedTimer: ReturnType<typeof setTimeout> | undefined
async function copy(text: string) {
  try {
    await navigator.clipboard.writeText(text)
  }
  catch {
    return
  }
  copied.value = true
  clearTimeout(copiedTimer)
  copiedTimer = setTimeout(() => copied.value = false, 2000)
}
onBeforeUnmount(() => clearTimeout(copiedTimer))
</script>

<template>
  <div class="frame">
    <div class="pt-6" data-print="hide">
      <UButton
        to="/providers"
        variant="link"
        icon="i-ph-arrow-left"
        :label="t('providers.back')"
        class="-ms-2.5"
      />
    </div>

    <div v-if="failure || (pending && !data) || !provider" class="page-body pt-6" data-width="medium">
      <UAlert
        v-if="failure"
        color="error"
        variant="subtle"
        icon="i-ph-warning-circle"
        :title="t('common.requestFailed')"
        :description="failure"
        :actions="[{ label: t('common.retry'), onClick: () => refresh() }]"
      />
      <UEmpty v-else-if="pending && !data" loading :title="t('common.loading')" />
      <UEmpty
        v-else
        icon="i-ph-buildings"
        :title="t('providers.notFound', { provider: id })"
      />
    </div>
    <template v-else>
      <PageHeader
        :title="provider.name_english"
        :lede="provider.name_local !== provider.name_english ? provider.name_local : undefined"
        section="/providers"
      >
        <template #leading>
          <span class="mt-1 text-5xl leading-none" aria-hidden="true">{{ flagEmoji(provider.country_code) }}</span>
        </template>
        <template #meta>
          {{ provider.country_code === null ? t('providers.multinational') : provider.country }}
          ·
          <code>{{ provider.provider }}</code>
        </template>
        <template #actions>
          <DocsLink :to="docsPageOfProvider(provider.provider)" :label="t('providers.docsProviderLink')" />
        </template>
      </PageHeader>

      <div class="page-body" data-width="medium">
        <UCard>
          <template #header>
            <div class="flex items-center gap-2">
              <UIcon name="i-ph-scales" class="text-primary-600 dark:text-primary-500 shrink-0" />
              <h2 class="text-lg font-bold">
                {{ t('providers.licenceTitle') }}
              </h2>
            </div>
          </template>
          <dl class="space-y-4">
            <div>
              <dt class="text-sm font-medium text-gray-500 dark:text-gray-400">
                {{ t('providers.licence') }}
              </dt>
              <dd v-if="provider.license" class="flex flex-wrap items-center gap-2">
                <NuxtLink
                  :to="provider.license.url"
                  external
                  target="_blank"
                  class="text-primary-700 dark:text-primary-500 underline hover:no-underline"
                >
                  {{ provider.license.name }}
                </NuxtLink>
                <UBadge v-if="provider.license.spdx_id" :label="provider.license.spdx_id" color="neutral" variant="subtle" />
              </dd>
              <dd v-else>
                {{ t('providers.licenceNone') }}
              </dd>
            </div>
            <div>
              <dt class="text-sm font-medium text-gray-500 dark:text-gray-400">
                {{ t('providers.attribution') }}
              </dt>
              <dd v-if="provider.attribution" class="flex flex-wrap items-center gap-2">
                <q class="break-words">{{ provider.attribution }}</q>
                <UButton
                  v-if="canCopy"
                  :icon="copied ? 'i-ph-check' : 'i-ph-copy'"
                  :label="copied ? t('providers.copied') : t('providers.copy')"
                  color="neutral"
                  variant="ghost"
                  size="xs"
                  @click="copy(provider.attribution)"
                />
              </dd>
              <dd v-else>
                {{ t('providers.attributionNone') }}
              </dd>
            </div>
          </dl>
        </UCard>

        <UCard>
          <template #header>
            <div class="flex items-center gap-2">
              <UIcon name="i-ph-tree-structure" class="text-primary-600 dark:text-primary-500 shrink-0" />
              <h2 class="text-lg font-bold">
                {{ t('providers.networksTitle') }}
              </h2>
            </div>
          </template>
          <ul class="space-y-6">
            <li
              v-for="network in provider.networks"
              :key="network.network"
              class="border-t border-gray-200 dark:border-gray-800 pt-4 first:border-t-0 first:pt-0 space-y-3"
            >
              <div class="flex flex-wrap items-center gap-2">
                <h3 class="font-bold">
                  <code>{{ network.network }}</code>
                </h3>
                <UBadge :label="networkKindLabel(network.kind)" color="neutral" variant="subtle" />
                <UBadge
                  v-if="network.auth"
                  :label="t('providers.keyRequired')"
                  color="neutral"
                  variant="outline"
                  icon="i-ph-key"
                />
                <UBadge
                  v-if="network.date_required"
                  :label="t('providers.dateRequired')"
                  color="neutral"
                  variant="outline"
                  icon="i-ph-calendar"
                />
              </div>
              <p class="text-sm text-gray-600 dark:text-gray-400">
                {{ network.copyright }}
                ·
                <NuxtLink
                  :to="network.url"
                  external
                  target="_blank"
                  class="text-primary-700 dark:text-primary-500 underline hover:no-underline break-all"
                >
                  {{ t('providers.source') }}
                </NuxtLink>
              </p>

              <template v-if="TIMESERIES.includes(network.kind)">
                <p class="text-xs text-gray-500 dark:text-gray-400">
                  {{ t('providers.parametersCount', { count: network.parameters }) }}
                </p>
                <NetworkCoverage :provider="id" :network="network.network" />
              </template>
              <p v-else class="text-sm text-gray-500 dark:text-gray-400">
                {{ t('providers.noResolutions') }}
              </p>

              <p
                v-if="lacksCredentials(network)"
                class="flex items-start gap-2 text-sm text-gray-600 dark:text-gray-400"
                data-testid="network-needs-credentials"
              >
                <UIcon name="i-ph-key" class="mt-0.5 shrink-0" aria-hidden="true" />
                <span>{{ t('providers.needsCredentials') }}</span>
              </p>

              <div class="flex flex-wrap gap-2">
                <UButton
                  v-if="explorerOffered(network)"
                  :to="explorerAddress(id, network.network)"
                  icon="i-ph-compass"
                  :label="t('providers.openExplorer')"
                  size="sm"
                />
                <UButton
                  v-if="hasHistory(network)"
                  to="/history"
                  icon="i-ph-clock-counter-clockwise"
                  :label="t('history.title')"
                  color="neutral"
                  variant="outline"
                  size="sm"
                />
              </div>
            </li>
          </ul>
        </UCard>
      </div>
    </template>
  </div>
</template>
