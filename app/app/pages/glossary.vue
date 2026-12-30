<script setup lang="ts">
import type { GlossaryEntry, GlossaryResponse } from '#shared/types/api'
import { isTopic, measurementPath, parameterPatterns, topicLabelKey, topicOfParameter } from '~/utils/measurement'
import { matchesQuery, tokenize } from '~/utils/search-index'
import { CATALOGUE_TIMEOUT_MS, gaveUpWaiting } from '~/utils/within-deadline'

const { t } = useI18n()
const localePath = useAppLocalePath()
const formatLanguage = useFormatLanguage()

// the title says which page this is: WCAG 2.4.2, and what a screen reader announces after a navigation
useHead({ title: () => t('glossary.title') })
const { parameterLabel } = useParameterLabel()
const { unitTypeLabel } = useUnitTypeLabel()

// Sorting the translated labels with the default comparison orders them by code point, which puts
// German "Ökologie" after "Zenit" and Czech "Čas" last instead of first. A collator for the active
// language puts each where a reader of that language looks for it.
const collator = computed(() => new Intl.Collator(formatLanguage.value, { numeric: true }))

// the whole vocabulary in one call -- around 500 entries, small enough to filter in the browser
// and it saves a round trip per keystroke
//
// Not awaited: a top-level `await` makes this page's setup async, which suspends a page change
// in the browser behind the request, so the loading state below could never be seen. The server waits for
// the answer all the same (the page is drawn from it, GH-4668).
// the browser gives the answer up too, as for the list of providers (`useProviders`, GH-5079)
const asked = useFetch('/api/glossary', { transform: (answer: GlossaryResponse): GlossaryEntry[] => answer.parameters, ...API_FETCH_FOR_PAGE, ...(import.meta.client ? { timeout: CATALOGUE_TIMEOUT_MS } : {}) })
const { data: glossary, pending, error, refresh } = asked
const failure = computed(() => error.value && !glossary.value ? describeFetchError(error.value) : '')
// asked again when the connection returns (GH-4866), as the Retry would
useRetryWhenOnline(() => !!failure.value && !pending.value, () => refresh())
// a glossary that the server could not get (the backend was down, or slow) is asked for again by the browser, and not kept as an empty one
onMounted(() => {
  if (error.value)
    void refresh()
})
if (import.meta.server) {
  const event = useRequestEvent()
  onServerPrefetch(async () => {
    await asked
    // a page that says "no results" for a glossary that failed is not a page to index: the crawler is told to try again
    if (event && error.value)
      setResponseStatus(event, 503)
  })
}

// `?q=` is the search the field starts with: the "more" of the search of the header (GH-3790) opens the glossary on what was typed
const route = useRoute()
const search = ref(typeof route.query.q === 'string' ? route.query.q : '')
// the address's `?q=` is followed while the page is open (the search of the header leads here from the glossary itself)
watch(() => route.query.q, (value) => {
  search.value = typeof value === 'string' ? value : ''
})
const unitType = ref<string | undefined>(undefined)

// The entry of "How weather is measured" (GH-3787) whose parameters are shown: `?topic=wind`, the link of an entry's
// "Show these fields in the glossary". An id that is no entry, or an entry that explains no parameter (time), is no filter.
const topic = computed(() => {
  const value = route.query.topic
  return isTopic(value) && parameterPatterns(value).length > 0 ? value : undefined
})

const unitTypes = computed<string[]>(() =>
  [...new Set((glossary.value ?? []).map(entry => entry.unit_type))],
)
const unitTypeItems = computed(() => [
  { label: t('glossary.allUnitTypes'), value: undefined },
  // by the label the reader sees, not the backend id it is built from
  ...unitTypes.value
    .map(type => ({ label: unitTypeLabel(type), value: type }))
    .sort((a, b) => collator.value.compare(a.label, b.label)),
])

const entries = computed<GlossaryEntry[]>(() => {
  const term = search.value.trim()
  const matching = (glossary.value ?? []).filter((entry) => {
    if (unitType.value && entry.unit_type !== unitType.value)
      return false
    if (topic.value && topicOfParameter(entry.name) !== topic.value)
      return false
    if (!term)
      return true
    // the rule of the search's glossary results (utils/search-index.ts), so that "5 more in Glossary" shows what was counted: every
    // word of the field, in any order, folded, in the label, the id, the unit's symbol or the description
    return matchesQuery(term, [parameterLabel(entry.name), entry.name, entry.unit_symbol, entry.description])
  })
  // the API returns them ordered by raw id, which bears no relation to the order of the labels on
  // screen once those are translated
  // the parameter searched for by its whole name or label comes first, not wherever the alphabet has it
  // compared as the filter reads them, so that accents, spaces and underscores count for nothing
  const key = (text: string) => tokenize(text).join(' ')
  const wanted = key(term)
  const isNamed = (entry: GlossaryEntry) => !!wanted && (key(entry.name) === wanted || key(parameterLabel(entry.name)) === wanted)
  return matching.sort((a, b) => Number(isNamed(b)) - Number(isNamed(a)) || collator.value.compare(parameterLabel(a.name), parameterLabel(b.name)))
})
// The parameter whose networks are shown, one at a time (GH-4875): `?parameter=` keeps it in the address, to be shared
const opened = computed(() => typeof route.query.parameter === 'string' ? route.query.parameter : undefined)
const router = useRouter()
async function toggleNetworks(name: string, event: Event) {
  const button = event.currentTarget as HTMLElement
  const top = button.getBoundingClientRect().top
  // without the hash, which would name another entry than the address opens
  await router.replace({ query: { ...route.query, parameter: opened.value === name ? undefined : name }, hash: '' })
  await nextTick()
  // the router scrolls to the top of a page whose anchor it drops, and an entry closed above moves this one: the button is put
  // back where it was, after the router has scrolled and before the screen is drawn
  await new Promise(resolve => requestAnimationFrame(resolve))
  window.scrollBy({ top: button.getBoundingClientRect().top - top, behavior: 'instant' })
}

// a description names other parameters between backticks, which are shown as code: the odd parts, where the backticks pair up
function codeParts(description: string): string[] {
  const parts = description.split('`')
  return parts.length % 2 ? parts : [description]
}

// An entry the search of the header leads to (`/glossary#temperature_dew_point`, GH-3790): once the list is there the page
// scrolls to it, shows it as the one the reader came for (the focus is on it, which is its mark) and keeps the list as it is. An
// entry that the field or the unit hides is shown: the link names it
const reveal = useRevealHash()
async function revealNamed(hash: string = route.hash) {
  if (!glossary.value || !hash)
    return
  let name = hash.slice(1)
  try {
    name = decodeURIComponent(name)
  }
  catch {
    return
  }
  if (!glossary.value.some(entry => entry.name === name))
    return
  if (!entries.value.some(entry => entry.name === name)) {
    search.value = ''
    unitType.value = undefined
  }
  await nextTick()
  reveal(hash)
}
// not while the page is set up: the server's page has no hash, and the browser's first render must be the server's (GH-4668)
watch([glossary, () => route.hash], () => revealNamed())
// the page arrived at: the entry the address names by its anchor, else the one it opens. Not again when a button opens one
let arrived = false
async function revealArrived() {
  if (arrived || !glossary.value)
    return
  arrived = true
  await revealNamed(route.hash || (opened.value ? `#${encodeURIComponent(opened.value)}` : ''))
}
watch(glossary, revealArrived)
onMounted(revealArrived)
</script>

<template>
  <div class="frame">
    <PageHeader :title="t('glossary.title')" :lede="t('glossary.subtitle')">
      <template #actions>
        <DocsLink :to="DOCS_PAGES.glossary" :label="t('glossary.docsLink')" />
      </template>
    </PageHeader>
    <div class="page-body" data-width="medium">
      <UCard>
        <template #header>
          <div class="flex items-center gap-2">
            <UIcon name="i-ph-book-open-text" class="text-primary-600 dark:text-primary-500 shrink-0" />
            <h2 class="text-lg font-bold">
              {{ t('glossary.parametersTitle') }}
            </h2>
          </div>
        </template>

        <div class="flex flex-col sm:flex-row gap-2 mb-4">
          <UInput
            v-model="search"
            icon="i-ph-magnifying-glass"
            :placeholder="t('glossary.searchPlaceholder')"
            class="flex-1"
          />
          <USelect
            v-model="unitType"
            :items="unitTypeItems"
            value-key="value"
            :placeholder="t('glossary.allUnitTypes')"
            :aria-label="t('glossary.unitTypeLabel')"
            class="sm:w-56"
          />
        </div>

        <p v-if="topic" class="mb-4 flex flex-wrap items-center gap-2 rounded-lg bg-elevated px-3 py-2 text-sm" data-testid="glossary-topic">
          <span>{{ t('glossary.topicFilter', { topic: t(topicLabelKey(topic)) }) }}</span>
          <NuxtLink :to="localePath('/glossary')" class="text-primary-700 dark:text-primary-500 underline hover:no-underline">
            {{ t('glossary.clearTopic') }}
          </NuxtLink>
        </p>

        <UEmpty v-if="pending" loading :title="t('glossary.loading')" />
        <UAlert
          v-else-if="failure"
          color="error"
          variant="subtle"
          icon="i-ph-warning-circle"
          :title="t('common.requestFailed')"
          :description="gaveUpWaiting(error) ? undefined : failure"
          :actions="[{ label: t('common.retry'), onClick: () => refresh() }]"
        />
        <UEmpty
          v-else-if="!entries.length"
          icon="i-ph-book-open-text"
          :title="t('glossary.noResults')"
        />
        <div v-else class="space-y-4">
          <p class="text-sm text-gray-500 dark:text-gray-400">
            {{ t('glossary.count', { shown: entries.length, count: glossary?.length ?? 0 }) }}
          </p>
          <div
            v-for="entry in entries"
            :id="entry.name"
            :key="entry.name"
            tabindex="-1"
            class="border-t border-gray-200 dark:border-gray-800 pt-3 first:border-t-0 first:pt-0"
          >
            <div class="flex items-baseline justify-between gap-3 flex-wrap">
              <span class="font-medium">{{ parameterLabel(entry.name) }}</span>
              <span class="text-xs font-mono text-gray-500 dark:text-gray-400">{{ entry.unit_symbol || entry.unit }}</span>
            </div>
            <p class="text-sm text-gray-600 dark:text-gray-400 mt-1">
              <template v-for="(part, index) in codeParts(entry.description)" :key="index">
                <code v-if="index % 2" class="text-[0.9em] [overflow-wrap:anywhere]">{{ part }}</code>
                <template v-else>
                  {{ part }}
                </template>
              </template>
            </p>
            <p class="text-xs font-mono text-gray-500 dark:text-gray-400 mt-1">
              {{ entry.name }}
            </p>
            <div class="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm mt-1">
              <button
                type="button"
                class="inline-flex items-center gap-1 min-h-6 text-primary-700 dark:text-primary-500 underline hover:no-underline text-left cursor-pointer"
                :aria-expanded="opened === entry.name"
                data-testid="glossary-networks-toggle"
                @click="toggleNetworks(entry.name, $event)"
              >
                <span>{{ t('glossary.networks.toggle') }}<span class="sr-only">: {{ parameterLabel(entry.name) }}</span></span>
                <UIcon :name="opened === entry.name ? 'i-ph-caret-up' : 'i-ph-caret-down'" class="shrink-0" aria-hidden="true" />
              </button>
              <NuxtLink v-if="topicOfParameter(entry.name)" :to="localePath(measurementPath(topicOfParameter(entry.name)!))" class="inline-flex items-center min-h-6 text-primary-700 dark:text-primary-500 underline hover:no-underline">
                {{ t('glossary.howMeasured') }}<span class="sr-only">: {{ parameterLabel(entry.name) }}</span>
              </NuxtLink>
            </div>
            <GlossaryNetworks v-if="opened === entry.name" :parameter="entry.name" class="mt-2" />
          </div>
        </div>
      </UCard>
    </div>
  </div>
</template>
