<script setup lang="ts">
import type { ProviderNetwork } from '#shared/types/api'
import type { ProviderTool, ProviderToolKey } from '~/utils/provider-tools'
import type { Section, Tile } from '~/utils/sections'
import { isRemovedNetwork } from '#shared/utils/removed-networks'
import { alternateLinks, canonicalUrl, countryName, providerHeading, providerKindsText, providerPath, providerSeoText } from '#shared/utils/seo'
import { explorerOffers, providerTools } from '~/utils/provider-tools'
import { TOOLS } from '~/utils/sections'
import { gaveUpWaiting } from '~/utils/within-deadline'

const { t, locale } = useI18n()
const localePath = useAppLocalePath()
const route = useRoute()
const config = useRuntimeConfig()
const { networkKindLabel } = useNetworkKindLabel()

const asked = useProviders()
const { data, pending, error, refresh } = asked

const id = computed(() => String(route.params.provider ?? '').toLowerCase())
const provider = computed(() => data.value?.providers.find(candidate => candidate.provider === id.value))
const failure = computed(() => error.value ? describeFetchError(error.value) : '')
// asked again when the connection returns (GH-4866), as the Retry would
useRetryWhenOnline(() => !!failure.value && !pending.value, () => refresh())

// What the server answers a crawler is told by the status (GH-4668): a provider the backend does not have is a 404, and a list that could not be read is a
// 503 (try again), so that neither is taken for the page of a provider with an error on it
if (import.meta.server) {
  const event = useRequestEvent()
  onServerPrefetch(async () => {
    await asked
    if (event && !provider.value)
      setResponseStatus(event, error.value ? 503 : 404)
  })
}

// The title says which provider this is (WCAG 2.4.2), once the provider is known. The description, the canonical link
// and the og and twitter tags say the same as the server's shell does for this path (`server/utils/seoHead.ts`,
// GH-4119): the text of both is `providerSeoText`. Until the provider is known, and for an id that is not one, they are
// left to `app/app.vue`, which tells the path as the site with no canonical link.
const seoText = computed(() => provider.value ? providerSeoText(provider.value, locale.value, t) : undefined)
const canonical = computed(() => provider.value ? canonicalUrl(config.public.siteUrl, providerPath(provider.value.provider), locale.value) : undefined)
// the provider's page in every language, which each names (GH-4669)
const alternates = computed(() => provider.value ? alternateLinks(config.public.siteUrl, providerPath(provider.value.provider)) : [])
useHead(() => ({
  title: provider.value?.name_english,
  link: [
    ...(canonical.value ? [{ rel: 'canonical' as const, href: canonical.value }] : []),
    ...alternates.value.map(link => ({ rel: 'alternate' as const, hreflang: link.hreflang, href: link.href })),
  ],
}))
// the title is the provider's English name once the provider is known (and the catalogue's, in the pick's language, until then), which the announcer reads in that language
useOwnTitleLanguage(() => provider.value ? 'en' : undefined)
useSeoMeta({
  description: () => seoText.value?.description,
  ogTitle: () => seoText.value?.title,
  ogDescription: () => seoText.value?.description,
  ogUrl: canonical,
  twitterTitle: () => seoText.value?.title,
  twitterDescription: () => seoText.value?.description,
})

// the heading is the English name, or the provider's own where the page is in its language, with the other name under it (GH-4870)
const heading = computed(() => provider.value ? providerHeading(provider.value, locale.value) : '')
const otherName = computed(() => {
  const other = heading.value === provider.value?.name_english ? provider.value?.name_local : provider.value?.name_english
  return other === heading.value ? undefined : other
})

// On a phone the heading is as large as its longest word allows, and no word of it is broken: that word's length is in the style,
// and a long one gives the title the width beside the flag too (see the style below)
const longestWord = computed(() => Math.max(1, ...heading.value.split(/[\s-]+/).map(word => word.length)))

// the sentence at the head of the page (`providers.summary`): the provider's networks and parameters in numbers, and the kinds of data they are
const totalParameters = computed(() => provider.value?.networks.reduce((sum, network) => sum + network.parameters, 0) ?? 0)
const kindsText = computed(() => provider.value ? providerKindsText(provider.value, (key, values) => t(key, values ?? {})) : '')

// the networks that have stations and values, which the explorer can be opened on
const TIMESERIES = EXPLORER_KINDS

// The explorer's own selection offers a network that needs credentials only where the server has them (`configured`, true for
// a network that needs none), and clears one it was sent to without a word, so a link to it leads to an empty explorer (GH-4647): `explorerOffers`.
function lacksCredentials(network: ProviderNetwork): boolean {
  return TIMESERIES.includes(network.kind) && network.auth && !network.configured
}

// What can be done with this provider's data, as a row of links at the head of the page (GH-4878): the tools its networks serve
function toolTile(key: Exclude<ProviderToolKey, 'warnings'>): Pick<Section, 'label' | 'icon' | 'tile'> {
  const section = TOOLS.find(tool => tool.key === (key === 'measurements' ? 'explorer' : key))!
  return key === 'measurements' ? { ...section, label: 'home.kindObservationsTitle' } : section
}
const WARNINGS: { label: string, icon: string, tile: Tile } = { label: 'warnings.chip', icon: 'i-ph-warning-fill', tile: 'map' }
const tools = computed(() => (provider.value ? providerTools(provider.value) : []).map((tool: ProviderTool) => {
  const look = tool.key === 'warnings' ? WARNINGS : toolTile(tool.key)
  // several links of a provider's measurements are named by what each network holds, not all by "Measurements"
  return { ...tool, label: t(tool.label ?? look.label), code: tool.label ? undefined : tool.network, icon: look.icon, tile: look.tile }
}))

// the station history is a DWD observation page (it restricts itself to the network)
function hasHistory(network: ProviderNetwork): boolean {
  return id.value === 'dwd' && network.network === 'observation'
}

// The Clipboard API exists only in a secure context, so the button is there where it works. A browser
// that refuses the write (no permission, no focus) is left as it was: there is nothing a notice could
// ask the reader to do about it. Asked once the browser has the page, not while it takes it over from the server's (GH-4668), which has no
// clipboard to ask: the button is then not in the markup the two must agree on.
const canCopy = ref(false)
onMounted(() => {
  canCopy.value = !!navigator.clipboard?.writeText
})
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
        :to="localePath('/providers')"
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
        :description="gaveUpWaiting(error) ? undefined : failure"
        :actions="[{ label: t('common.retry'), onClick: () => refresh() }]"
      />
      <UEmpty v-else-if="pending && !data" loading :title="t('common.loading')" />
      <RemovedNetworkNotice v-else-if="isRemovedNetwork(id)" :name="id" />
      <UEmpty
        v-else
        icon="i-ph-buildings"
        :title="t('providers.notFound', { provider: id })"
      />
    </div>
    <template v-else>
      <PageHeader
        class="provider-header"
        :style="{ '--title-chars': longestWord }"
        :data-long-title="longestWord > 12 ? '' : undefined"
        :title="heading"
        :lede="otherName"
        section="/providers"
      >
        <template #leading>
          <span class="mt-1 text-5xl leading-none" aria-hidden="true">{{ flagEmoji(provider.country_code) }}</span>
        </template>
        <template #meta>
          {{ provider.country_code === null ? t('providers.multinational') : countryName(provider, locale) }}
          ·
          <code>{{ provider.provider }}</code>
        </template>
        <template #actions>
          <DocsLink :to="docsPageOfProvider(provider.provider)" :label="t('providers.docsProviderLink')" />
        </template>
      </PageHeader>

      <div class="page-body" data-width="medium">
        <!-- what you can do here, before anything else: most visitors from a search engine land on this page (GH-4878) -->
        <nav v-if="tools.length" aria-labelledby="provider-tools-title" data-testid="provider-tools" data-print="hide">
          <h2 id="provider-tools-title" class="mb-2 text-sm font-semibold text-muted">
            {{ t('providers.toolsTitle') }}
          </h2>
          <ul class="flex flex-wrap gap-2">
            <li v-for="tool in tools" :key="tool.to">
              <!-- no prefetch: the row is on the first screen, and would fetch the code of every tool it names with the page -->
              <NuxtLink :to="localePath(tool.to)" no-prefetch class="provider-tool">
                <ToolTile :tile="tool.tile" :icon="tool.icon" size="1.75rem" />
                <span>{{ tool.label }}<template v-if="tool.code"> · <code>{{ tool.code }}</code></template></span>
              </NuxtLink>
            </li>
          </ul>
        </nav>

        <!-- what this provider is, in a sentence that is its own: its name, its country, how many networks and parameters it has, and the kinds of data -->
        <p class="text-gray-600 dark:text-gray-400" data-testid="provider-summary">
          {{ t('providers.summary', { name: provider.name_english, country: provider.country_code === null ? t('providers.multinational') : countryName(provider, locale), networks: provider.networks.length, parameters: totalParameters, kinds: kindsText }) }}
        </p>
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
          <p class="mt-4 text-sm text-gray-600 dark:text-gray-400">
            {{ t('providers.licenceNote') }}
          </p>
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
          <p class="mb-4 text-sm text-gray-600 dark:text-gray-400">
            {{ t('providers.networksIntro') }}
          </p>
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
                <h4 class="text-sm font-semibold">
                  {{ t('providers.coverageTitle') }}
                </h4>
                <NetworkCoverage :provider="id" :network="network.network" :kind="network.kind" :source="network.copyright" :parameters="network.parameters" :readable="!lacksCredentials(network)" />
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
                  v-if="explorerOffers(network)"
                  :to="localePath(explorerAddress(id, network.network))"
                  icon="i-ph-compass"
                  :label="t('providers.openExplorer')"
                  size="sm"
                />
                <UButton
                  v-if="hasHistory(network)"
                  :to="localePath('/history')"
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

        <UCard>
          <template #header>
            <div class="flex items-center gap-2">
              <UIcon name="i-ph-terminal-window" class="text-primary-600 dark:text-primary-500 shrink-0" />
              <h2 class="text-lg font-bold">
                {{ t('providers.useTitle') }}
              </h2>
            </div>
          </template>
          <i18n-t keypath="providers.useText" tag="p" class="text-gray-600 dark:text-gray-400" scope="global">
            <template #name>
              {{ provider.name_english }}
            </template>
            <template #providerParam>
              <code class="bg-gray-100 dark:bg-gray-800 px-1 rounded">provider={{ provider.provider }}</code>
            </template>
            <template #parametersParam>
              <code class="bg-gray-100 dark:bg-gray-800 px-1 rounded">parameters</code>
            </template>
            <template #datasetPath>
              <code class="bg-gray-100 dark:bg-gray-800 px-1 rounded">resolution/dataset</code>
            </template>
            <template #parameterPath>
              <code class="bg-gray-100 dark:bg-gray-800 px-1 rounded">resolution/dataset/parameter</code>
            </template>
          </i18n-t>
        </UCard>
      </div>
    </template>
  </div>
</template>

<style>
/* A phone's heading of a provider: "Hydrometeorological" does not fit at the size of a page's title, and was broken in the middle. The
   title takes the size at which its longest word (`--title-chars` letters, about 0.62 em each in this weight) fits its column, and is
   never hyphenated. */
@media (width < 40rem) {
  .provider-header :has(> .page-title) {
    flex: 1;
    container-type: inline-size;
  }
  .provider-header .page-title {
    font-size: min(1.875rem, 100cqi / (var(--title-chars) * 0.62));
    hyphens: manual;
  }
  /* a long word has the whole width, the flag above it */
  .provider-header[data-long-title] :has(> * > .page-title) {
    flex-direction: column;
    align-items: stretch;
    gap: 0.5rem;
  }
}
.provider-tool {
  display: inline-flex;
  align-items: center;
  gap: 0.5rem;
  min-height: 2.75rem;
  padding: 0.375rem 0.875rem 0.375rem 0.5rem;
  border-radius: 0.75rem;
  border: 1px solid var(--ui-border);
  background: var(--ui-bg);
  font-size: 0.9375rem;
  font-weight: 600;
  color: var(--ui-text-highlighted);
  overflow-wrap: anywhere;
  transition: border-color 150ms;
}
.provider-tool:hover {
  border-color: var(--ui-primary);
}
</style>
