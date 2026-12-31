<script setup lang="ts">
// The examples of the API page (GH-5368): a question, its request in the tabs of the documentation, a button that runs it and the answer as a
// table, with a chart where it is a series, and the raw answer behind a tab. Nothing is asked for before the press.
import type { ResponseWarning } from '#shared/types/api'
import type { ApiExample, ExampleAnswer, ExampleValues } from '~/utils/api-examples'
import type { ProviderTerms } from '~/utils/provider-credit'
import { API_EXAMPLES, EXAMPLE_POINTS, EXAMPLE_STATIONS, WARNING_LANGUAGES } from '~/utils/api-examples'
import { API_PATH, mcpOf, paramsOf, snippetsOf } from '~/utils/data-request'

const props = defineProps<{ mcp: boolean, origin: string }>()
const selected = defineModel<string>({ required: true })
const { t, locale } = useI18n()
const { parameterLabel } = useParameterLabel()

const daysAgo = (days: number) => new Date(Date.now() - days * 86_400_000).toISOString().slice(0, 10)
const yesterday = daysAgo(1)
const recent = `${daysAgo(31)}/${yesterday}`
const previousYear = new Date().getUTCFullYear() - 1
// Low German and Luxembourgish readers are given German, as the app's other pages do
const language = () => ['de-hh', 'lb'].includes(locale.value) ? 'de' : WARNING_LANGUAGES.includes(locale.value) ? locale.value : 'en'
// DWD publishes a day's values the next morning, so the day asked for by default is the one before yesterday, which has them at any hour
const values = reactive<ExampleValues>({ station: '01975', point: '50.11,8.68', day: daysAgo(2), recent, firstYear: previousYear - 9, lastYear: previousYear, wmo: '10381', language: language() })
watch(locale, () => values.language = language())

const example = computed<ApiExample>(() => API_EXAMPLES.find(entry => entry.id === selected.value) ?? API_EXAMPLES[0]!)
const request = computed(() => example.value.request(values))
const snippets = computed(() => snippetsOf(request.value, props.origin))
const tabs = computed(() => [
  { name: 'rest', label: 'REST', text: snippets.value.curl },
  { name: 'python', label: 'Python', text: snippets.value.python },
  { name: 'cli', label: t('api.examples.commandLine'), text: snippets.value.cli },
  ...(props.mcp ? [{ name: 'mcp', label: 'MCP', text: mcpOf(request.value) }] : []),
])
const tabLabels = computed(() => Object.fromEntries(tabs.value.map(tab => [tab.name, tab.label])))
const params = computed(() => paramsOf(request.value))

// an emptied field would leave its key out of the request, and a day left out asks for the whole record: nothing is run then
const ready = computed(() => example.value.inputs.every((input) => {
  if (input === 'day')
    return /^\d{4}-\d{2}-\d{2}$/.test(values.day)
  if (input === 'years')
    return [values.firstYear, values.lastYear].every(year => Number.isInteger(year) && year >= 1700 && year <= previousYear) && values.firstYear <= values.lastYear
  if (input === 'wmo')
    return /^\s*\d{1,5}\s*$/.test(values.wmo)
  return true
}))

// ---- running --------------------------------------------------------------------------------------------------------------------------

interface Result {
  body: Record<string, unknown>
  raw: string
}
const result = shallowRef<Result | null>(null)
const running = ref(false)
const failed = ref('')
const view = ref('answer')
let asked: AbortController | null = null

// an answer is of the request that was run: another request has none, and the one under way is given up
watch(() => snippets.value.url, () => {
  asked?.abort()
  asked = null
  running.value = false
  result.value = null
  failed.value = ''
  view.value = 'answer'
})
onBeforeUnmount(() => asked?.abort())

async function run() {
  asked?.abort()
  const controller = asked = new AbortController()
  const url = snippets.value.url
  running.value = true
  failed.value = ''
  result.value = null
  try {
    const body = await $fetch<Record<string, unknown>>(url.slice(url.indexOf(API_PATH)), { retry: 0, signal: controller.signal })
    if (controller.signal.aborted)
      return
    result.value = { body, raw: JSON.stringify(body, null, 2) }
  }
  catch (error) {
    if (!controller.signal.aborted)
      failed.value = (error as { data?: { detail?: unknown } }).data?.detail?.toString() || (error as Error).message
  }
  finally {
    if (asked === controller)
      running.value = false
  }
}

/** The answer as the table and the chart read it, in the words of the language now */
const answer = computed<ExampleAnswer | null>(() => result.value ? example.value.answer(result.value.body, { t, name: parameterLabel }) : null)

// ---- whose data it is ------------------------------------------------------------------------------------------------------------------

const terms = computed(() => (result.value?.body.metadata as { provider?: ProviderTerms } | undefined)?.provider ?? null)
/** An answer of several providers names none in its `metadata`: each of them is credited */
const providers = computed(() => terms.value ? [] : [...new Set(((result.value?.body.stations ?? []) as { provider?: string }[]).flatMap(row => row.provider ? [row.provider] : []))])
const derived = computed(() => ['interpolate', 'summarize', 'statistics'].includes(request.value.operation))
const said = computed(() => (result.value?.body.metadata as { warnings?: ResponseWarning[] } | undefined)?.warnings ?? [])
// what the answer says it is missing, less what the page says itself (no warning at the place, a year that is not complete) or in its own
// words (the server's text about a network without a key is about the settings of the host)
const SAID_BY_THE_PAGE = new Set(['no-alerts-for-place', 'no-storm-cells-for-place', 'scan-stale', 'incomplete-groups', 'no-values-in-groups', 'network-not-configured'])
const warnings = computed(() => said.value.filter(warning => !SAID_BY_THE_PAGE.has(warning.code)))
/** The notes the page words itself: what was left unsearched, and the years that are not listed at all */
const notes = computed(() => [['network-not-configured', 'api.examples.unsearched'], ['no-values-in-groups', 'api.examples.unlisted'], ['scan-stale', 'api.examples.stale']].flatMap(([code, key]) => said.value.some(warning => warning.code === code) ? [key!] : []))

/** The words for an answer with nothing in it: an old radar scan with no cell is no all-clear */
const stale = computed(() => said.value.some(warning => warning.code === 'scan-stale'))
const nothing = computed(() => stale.value ? t('api.examples.stale') : t(`api.examples.${example.value.id}.empty`))

const copied = ref('')
let copiedTimer: ReturnType<typeof setTimeout> | undefined
async function copy(name: string, text: string) {
  try {
    await navigator.clipboard.writeText(text)
  }
  catch {
    return
  }
  copied.value = name
  clearTimeout(copiedTimer)
  copiedTimer = setTimeout(() => copied.value = '', 2000)
}
onBeforeUnmount(() => clearTimeout(copiedTimer))
</script>

<template>
  <section aria-labelledby="api-examples-title" class="space-y-4">
    <h2 id="api-examples-title" class="text-lg font-bold">
      {{ t('api.examplesTitle') }}
    </h2>
    <div class="grid gap-2 grid-cols-1 sm:grid-cols-2 lg:grid-cols-3" role="group" aria-labelledby="api-examples-title">
      <UButton
        v-for="entry in API_EXAMPLES"
        :key="entry.id"
        :icon="entry.icon"
        :label="t(`api.examples.${entry.id}.title`)"
        :color="entry.id === example.id ? 'primary' : 'neutral'"
        :variant="entry.id === example.id ? 'solid' : 'outline'"
        :aria-pressed="entry.id === example.id"
        class="justify-start text-left whitespace-normal min-h-11"
        :ui="{ label: 'whitespace-normal' }"
        @click="selected = entry.id"
      />
    </div>

    <UCard id="api-example" class="scroll-mt-20">
      <template #header>
        <h3 id="api-example-heading" tabindex="-1" class="text-base font-bold">
          {{ t(`api.examples.${example.id}.title`) }}
        </h3>
        <p class="text-sm text-muted">
          {{ t(`api.examples.${example.id}.text`) }}
        </p>
      </template>

      <div class="space-y-4">
        <div class="flex flex-wrap items-end gap-3">
          <UFormField v-if="example.inputs.includes('station')" :label="t('api.examples.station')">
            <USelect v-model="values.station" :items="EXAMPLE_STATIONS" class="w-56" />
          </UFormField>
          <UFormField v-if="example.inputs.includes('point')" :label="t('api.examples.place')">
            <USelect v-model="values.point" :items="EXAMPLE_POINTS" class="w-56" />
          </UFormField>
          <UFormField v-if="example.inputs.includes('day')" :label="t('api.examples.date')">
            <UInput v-model="values.day" type="date" :max="yesterday" />
          </UFormField>
          <template v-if="example.inputs.includes('years')">
            <UFormField :label="t('api.examples.firstYear')">
              <UInput v-model.number="values.firstYear" type="number" min="1950" :max="values.lastYear" class="w-28" />
            </UFormField>
            <UFormField :label="t('api.examples.lastYear')">
              <UInput v-model.number="values.lastYear" type="number" :min="values.firstYear" :max="previousYear" class="w-28" />
            </UFormField>
          </template>
          <UFormField v-if="example.inputs.includes('wmo')" :label="t('api.examples.wmo')">
            <UInput v-model="values.wmo" inputmode="numeric" maxlength="5" class="w-28" />
          </UFormField>
        </div>

        <div>
          <DocsTabs :key="`${example.id}-${tabs.length}`" :tabs="tabs.map(tab => tab.name).join(' ')" :block="`api-${example.id}`" :labels="tabLabels" :list-label="t('api.examples.ways')">
            <DocsTab v-for="tab in tabs" :key="tab.name" :name="tab.name">
              <!-- the label of the variant, which the tabs' styles show only where there are no tabs -->
              <p>{{ tab.label }}</p>
              <!-- the button has a row of its own, so that it covers no line of the code -->
              <div class="relative pt-11 api-variant">
                <UButton
                  :icon="copied === tab.name ? 'i-ph-check' : 'i-ph-copy'" color="neutral" variant="ghost" size="sm"
                  :label="copied === tab.name ? t('api.examples.copied') : t('api.examples.copy')" class="absolute top-1.5 end-2" :disabled="!ready" @click="copy(tab.name, tab.text)"
                />
                <pre class="api-code" tabindex="0" role="region" :aria-label="tab.label"><code>{{ tab.text }}</code></pre>
              </div>
            </DocsTab>
          </DocsTabs>
        </div>

        <details class="text-sm pt-2">
          <summary class="cursor-pointer font-medium py-1">
            {{ t('api.examples.parts') }}
          </summary>
          <dl class="mt-2 grid gap-x-4 gap-y-1 sm:grid-cols-[minmax(0,auto)_1fr]">
            <template v-for="param in params" :key="param.key">
              <dt class="break-all">
                <code>{{ param.key }}={{ param.text }}</code>
              </dt>
              <dd class="text-muted mb-2 sm:mb-0">
                {{ t(`api.params.${param.key}`) }}
              </dd>
            </template>
          </dl>
        </details>

        <div class="flex flex-wrap items-center gap-3">
          <UButton :label="t('api.examples.run')" icon="i-ph-play" :loading="running" :disabled="!ready" @click="run" />
          <UButton :to="ready ? snippets.url : undefined" :disabled="!ready" external target="_blank" rel="noopener" variant="link" color="neutral" icon="i-ph-arrow-square-out" :label="t('api.examples.open')" />
        </div>
        <p role="status" class="sr-only">
          {{ running ? t('common.loading') : answer ? (answer.rows.length ? t('api.examples.answered', { count: answer.rows.length }) : nothing) : '' }}
        </p>
        <UAlert v-if="failed" role="alert" color="error" variant="subtle" icon="i-ph-warning-circle" :title="t('api.examples.failed')" :description="failed" data-testid="api-example-failed" />

        <div v-if="answer && result" data-testid="api-example-answer" class="space-y-3">
          <p v-for="note in notes.filter(note => note !== 'api.examples.stale' || answer!.rows.length)" :key="note" class="text-sm text-muted">
            {{ t(note) }}
          </p>
          <ResponseWarnings v-if="warnings.length" page="query" :warnings="warnings" :request="{ query: request.query, stations: [] }" />
          <UTabs v-model="view" :items="[{ label: t('api.examples.answer'), value: 'answer', slot: 'answer' }, { label: t('api.examples.raw'), value: 'raw', slot: 'raw' }]" variant="link">
            <template #answer>
              <UAlert v-if="!answer.rows.length" color="neutral" variant="subtle" :icon="stale ? 'i-ph-warning-circle' : 'i-ph-check-circle'" :title="nothing" />
              <div v-else class="space-y-2">
                <ApiBarChart v-if="answer.chart" v-bind="answer.chart" :label="t(`api.examples.${example.id}.title`)" />
                <div class="max-h-80 overflow-auto" tabindex="0" role="region" :aria-label="t('api.examples.answer')">
                  <table class="w-full text-sm">
                    <thead>
                      <tr class="border-b border-default">
                        <th v-for="column in answer.columns" :key="column" scope="col" class="py-1 pr-4 text-left font-semibold align-bottom">
                          {{ column }}
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr v-for="(row, index) in answer.rows" :key="index" class="border-b border-default">
                        <td v-for="(cell, at) in row" :key="at" class="py-1 pr-4 tabular-nums whitespace-nowrap">
                          {{ cell ?? '–' }}
                        </td>
                      </tr>
                    </tbody>
                  </table>
                </div>
                <p v-if="answer.note" class="text-sm text-muted">
                  * {{ answer.note }}
                </p>
              </div>
            </template>
            <template #raw>
              <pre class="api-code max-h-80 border border-default rounded-lg" tabindex="0" role="region" :aria-label="t('api.examples.raw')"><code>{{ result.raw }}</code></pre>
            </template>
          </UTabs>
          <ProviderCredit v-if="terms" :terms="terms" :derived="derived" />
          <ProviderCredit v-for="provider in providers" :key="provider" :provider="provider" />
        </div>
      </div>
    </UCard>
  </section>
</template>

<style>
.docs-tabpanel > .api-variant {
  margin: 0;
}
.api-code {
  margin: 0;
  overflow: auto;
  padding: 0.25rem 0.75rem 0.75rem;
  color: var(--ui-text-highlighted);
  font-family: var(--font-mono, ui-monospace, monospace);
  font-size: 0.8125rem;
  line-height: 1.5;
}
</style>
