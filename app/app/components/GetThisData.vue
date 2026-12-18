<script setup lang="ts">
import type { DataRequest } from '~/utils/data-request'
import { bibtexOf } from '~/utils/data-citation'
import { installOf, snippetsOf } from '~/utils/data-request'
import { termsOfProvider } from '~/utils/provider-credit'

// "Get this data" (GH-4801): the request behind what a tool shows as a link, as curl, as Python and as a command of the command line, and a citation of it, with
// the provider's own credit line and licence, the version of wetterdienst and the day. A lazy component, made by the first press of `GetDataButton`: nothing of
// it, the snippets (`utils/data-request.ts`) or the citation is in the first load of a tool, and it asks for nothing of its own on a page's load (the version is the
// footer's request, which it shares by its key, the providers are the page's).
const props = defineProps<{
  request: DataRequest
  stations: { id: string, name: string | null }[]
}>()
const open = defineModel<boolean>('open', { required: true })

const { t } = useI18n()
const creditLine = useCreditLine()
const formatLanguage = useFormatLanguage()
const { parameterLabel, resolutionLabel, datasetLabel } = useParameterLabel()
// the page holds the dialog's page still while it is open (GH-3761)
const hold = useModalDialogHold(open)

// ---- what is known about the data: the page's providers and the footer's version, both asked for already ------------------------------------------------------

const { data: providerList } = useProviders()
// the footer's own request, by its key: one request for the page, which the dialog finds answered
const { data: versionData } = useFetch<{ version: string }>('/api/version', { ...API_ANSWER, server: false, key: VERSION_KEY })
const version = computed(() => versionData.value?.version ?? null)

// ---- the four ways ----------------------------------------------------------------------------------------------------------------------------------------

const origin = window.location.origin
const snippets = computed(() => snippetsOf(props.request, origin))

type Way = 'link' | 'curl' | 'python' | 'cli' | 'cite'
const way = ref<Way>('link')
const ways = computed(() => [
  { value: 'link' as const, label: t('getData.tabLink') },
  { value: 'curl' as const, label: t('getData.tabCurl') },
  { value: 'python' as const, label: t('getData.tabPython') },
  { value: 'cli' as const, label: t('getData.tabCli') },
  { value: 'cite' as const, label: t('getData.tabCite') },
])
const panelId = useId()

const install = computed(() => installOf(props.request))

// ---- the citation -------------------------------------------------------------------------------------------------------------------------------------------

// the day of the press, not of the first one: a dialog that is opened again cites the day it is opened on
const retrieved = ref(new Date())
watch(open, (isOpen) => {
  if (isOpen)
    retrieved.value = new Date()
})
const providerId = computed(() => props.request.operation === 'kostra' ? 'dwd' : String(props.request.query.provider ?? ''))
const provider = computed(() => providerList.value?.providers.find(entry => entry.provider === providerId.value) ?? null)
const terms = computed(() => termsOfProvider(providerList.value?.providers, providerId.value))
const credit = computed(() => terms.value?.attribution ? creditLine(terms.value.attribution) : '')

/** The parameters of the request as ids, `daily/climate_summary/temperature_air_mean_2m` split in its three */
const parameterIds = computed(() => String(props.request.query.parameters ?? '').split(',').filter(Boolean).map(entry => entry.split('/') as [string, string, string?]))
const dayOf = (iso: string) => iso.slice(0, 10)

/** What the data is, in the words of the page */
const datasetText = computed(() => {
  if (props.request.operation === 'kostra')
    return t('getData.citeKostra', { version: String(props.request.query.version ?? '2020') })
  const first = parameterIds.value[0]
  if (!first)
    return ''
  const named = parameterIds.value.map(([, , parameter]) => parameter ? parameterLabel(parameter) : '').filter(Boolean)
  return `${datasetLabel(first[1])} (${resolutionLabel(first[0])})${named.length ? `: ${named.join(', ')}` : ''}`
})
const stationsText = computed(() => {
  const named = props.stations.length
    ? props.stations.map(station => station.name ? `${station.name} (${station.id})` : station.id)
    : String(props.request.query.stations ?? props.request.query.station ?? '').split(',').filter(Boolean)
  return named.join(', ')
})
const pointText = computed(() => {
  const { latitude, longitude, elevation } = props.request.query
  if (latitude === undefined || longitude === undefined)
    return ''
  return `${latitude}, ${longitude}${elevation === undefined ? '' : `, ${elevation} m`}`
})
const windowText = computed(() => {
  const timestamp = String(props.request.query.timestamp ?? '')
  return timestamp ? timestamp.split('/').map(dayOf).join(' – ') : ''
})
const retrievedText = computed(() => {
  const date = new Intl.DateTimeFormat(formatLanguage.value, { dateStyle: 'long', timeZone: 'UTC' }).format(retrieved.value)
  return version.value ? t('getData.citeRetrievedWith', { date, version: version.value }) : date
})
/** `interpolate` or `summarize`: the values are selected or calculated from the stations around the point, not measured at it */
const estimate = computed(() => props.request.operation === 'interpolate' || props.request.operation === 'summarize' ? props.request.operation : null)
const citationLines = computed(() => {
  const lines: string[] = []
  // the provider's own credit line; the name of the provider where it states none (WSV, the National Weather Service), so that the source is always named
  const source = credit.value || provider.value?.name_local || providerId.value
  if (source)
    lines.push(source)
  const row = (label: string, value: string) => value ? lines.push(`${label}${t('common.colon')} ${value}`) : 0
  row(t('getData.citeDataset'), datasetText.value)
  row(t('getData.citeStations'), stationsText.value)
  row(t('getData.citePoint'), pointText.value)
  row(t('dateRange.label'), windowText.value)
  row(t('getData.citeRetrieved'), retrievedText.value)
  if (terms.value?.license)
    row(t('getData.citeLicence'), `${terms.value.license.name} (${terms.value.license.url})`)
  // values that wetterdienst calculated are not the provider's measurements, as the downloads of the table say (`processingNote`)
  if (estimate.value)
    lines.push(t('processingNote.estimate'))
  return lines
})
const citationText = computed(() => citationLines.value.join('\n'))
const bibtex = computed(() => {
  const ids = parameterIds.value[0]
  const what = props.request.operation === 'kostra'
    ? `KOSTRA-DWD ${props.request.query.version ?? '2020'}: design rainfall at ${pointText.value}`
    : `${ids ? `${ids[0]}/${ids[1]}` : ''}${parameterIds.value.length && ids?.[2] ? `: ${parameterIds.value.map(entry => entry[2]).join(', ')}` : ''}${stationsText.value ? `, ${stationsText.value}` : ''}${pointText.value ? `, ${pointText.value}` : ''}`
  return bibtexOf({
    author: provider.value?.name_local ?? (providerId.value || null),
    title: what,
    version: version.value,
    retrieved: retrieved.value.toISOString().slice(0, 10),
    url: snippets.value.url,
    licence: terms.value?.license ?? null,
    credit: terms.value?.attribution ?? null,
    estimate: estimate.value,
  })
})

// ---- copying ------------------------------------------------------------------------------------------------------------------------------------------------

/** What the last press of a Copy told: a polite status in the dialog (a toast is outside it, which a screen reader is kept from while it is open) */
const status = ref('')
let statusTimer: ReturnType<typeof setTimeout> | undefined
async function copy(text: string, name: string) {
  try {
    await navigator.clipboard.writeText(text)
    status.value = t('getData.copied', { name })
  }
  catch {
    status.value = t('getData.notCopied', { name })
  }
  clearTimeout(statusTimer)
  statusTimer = setTimeout(() => status.value = '', 4000)
}
onBeforeUnmount(() => clearTimeout(statusTimer))
watch(way, () => status.value = '')

const blocks = computed(() => {
  switch (way.value) {
    case 'link': return [{ name: t('getData.tabLink'), text: snippets.value.url }]
    case 'curl': return [{ name: t('getData.tabCurl'), text: snippets.value.curl }]
    case 'python': return [{ name: t('getData.tabPython'), text: snippets.value.python }]
    case 'cli': return [{ name: t('getData.tabCli'), text: snippets.value.cli }]
    default: return [{ name: t('getData.citeAsText'), text: citationText.value }, { name: t('getData.citeBibtex'), text: bibtex.value }]
  }
})
const hint = computed(() => ({
  link: t('getData.linkHint'),
  curl: t('getData.curlHint'),
  python: t('getData.pythonHint', { install: install.value }),
  cli: t('getData.cliHint', { install: install.value }),
  cite: t('getData.citeHint'),
})[way.value])
</script>

<template>
  <UModal
    v-model:open="open"
    :title="t('getData.title')"
    :description="t('getData.description')"
    :ui="{ content: 'sm:max-w-2xl w-[calc(100vw-1rem)] sm:w-full max-h-[calc(100dvh-1rem)]', body: 'overflow-y-auto min-w-0' }"
    @after:leave="hold.afterLeave"
  >
    <!-- the label in the language of the app, which Nuxt UI's own is only for the two it ships -->
    <template #close="{ ui }">
      <UButton icon="i-ph-x" color="neutral" variant="ghost" :aria-label="t('common.close')" :class="ui.close()" />
    </template>
    <template #body>
      <div class="flex min-w-0 flex-col gap-4" data-testid="get-data-dialog">
        <SegmentedControl v-model="way" :options="ways" :label="t('getData.tabsLabel')" :controls="panelId" data-testid="get-data-ways" />
        <div :id="panelId" class="flex min-w-0 flex-col gap-3" data-testid="get-data-panel">
          <p class="text-sm text-muted">
            {{ hint }}
          </p>
          <div v-for="block in blocks" :key="block.name" class="min-w-0">
            <div class="mb-1 flex items-center justify-between gap-2">
              <span v-if="blocks.length > 1" class="text-xs font-semibold uppercase tracking-wider text-muted">{{ block.name }}</span>
              <span v-else />
              <UButton
                type="button" size="xs" variant="subtle" color="neutral" icon="i-ph-copy"
                :label="t('getData.copy')" :aria-label="t('getData.copyOf', { name: block.name })"
                data-testid="get-data-copy" @click="copy(block.text, block.name)"
              />
            </div>
            <!-- a box that scrolls takes the focus, named: a scrolling area no key reaches fails 2.1.1 -->
            <pre class="get-data-code" role="region" tabindex="0" :aria-label="block.name" data-testid="get-data-code"><code>{{ block.text }}</code></pre>
          </div>
          <UButton
            v-if="way === 'link'" :to="snippets.url" external target="_blank" rel="noopener"
            size="xs" variant="link" icon="i-ph-arrow-square-out" :label="t('getData.open')" class="self-start px-0" data-testid="get-data-open"
          />
          <p class="min-h-5 text-sm" role="status" data-testid="get-data-status">
            {{ status }}
          </p>
        </div>
      </div>
    </template>
  </UModal>
</template>

<style>
.get-data-code {
  margin: 0;
  max-height: min(50dvh, 24rem);
  overflow: auto;
  padding: 0.75rem;
  border-radius: 0.5rem;
  background: var(--ui-bg-elevated);
  color: var(--ui-text-highlighted);
  font-family: var(--font-mono, ui-monospace, monospace);
  font-size: 0.8125rem;
  line-height: 1.5;
  white-space: pre;
}
</style>
