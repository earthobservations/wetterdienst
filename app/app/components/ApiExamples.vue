<script setup lang="ts">
// The examples of the API page (GH-5368): a question, its request in the tabs of the documentation, a button that runs it and the answer as a
// table, with a chart where it is a series, and the raw answer behind a tab. Nothing is asked for before the press.
import type { ApiExample, ExampleAnswer, ExampleValues } from '~/utils/api-examples'
import { API_EXAMPLES, EXAMPLE_POINTS, EXAMPLE_STATIONS } from '~/utils/api-examples'
import { API_PATH, mcpOf, paramsOf, snippetsOf } from '~/utils/data-request'

const props = defineProps<{ mcp: boolean, origin: string }>()
const selected = defineModel<string>({ required: true })
const { t } = useI18n()
const { parameterLabel } = useParameterLabel()

const yesterday = new Date(Date.now() - 86_400_000).toISOString().slice(0, 10)
const lastYear = new Date().getUTCFullYear() - 1
const values = reactive<ExampleValues>({ station: '01975', point: '53.55,9.99', day: yesterday, firstYear: lastYear - 9, lastYear, wmo: '10381' })

const example = computed<ApiExample>(() => API_EXAMPLES.find(entry => entry.id === selected.value) ?? API_EXAMPLES[0]!)
const request = computed(() => example.value.request(values))
const snippets = computed(() => snippetsOf(request.value, props.origin))
const tabs = computed(() => [
  { name: 'rest', label: 'REST', text: snippets.value.curl },
  { name: 'python', label: 'Python', text: snippets.value.python },
  { name: 'cli', label: 'Command line', text: snippets.value.cli },
  ...(props.mcp ? [{ name: 'mcp', label: 'MCP', text: mcpOf(request.value) }] : []),
])
const params = computed(() => paramsOf(request.value))

const answer = shallowRef<ExampleAnswer | null>(null)
const raw = ref('')
const running = ref(false)
const failed = ref('')
const view = ref('answer')
// an answer is of the request that was run: another request has none
watch(() => snippets.value.url, () => {
  answer.value = null
  raw.value = ''
  failed.value = ''
  view.value = 'answer'
})

async function run() {
  const url = snippets.value.url
  running.value = true
  failed.value = ''
  try {
    const body = await $fetch<Record<string, unknown>>(url.slice(url.indexOf(API_PATH)), { retry: 0 })
    if (url !== snippets.value.url)
      return
    answer.value = example.value.answer(body, t, parameterLabel)
    raw.value = JSON.stringify(body, null, 2)
  }
  catch (error) {
    if (url === snippets.value.url)
      failed.value = (error as { data?: { detail?: string }, message: string }).data?.detail ?? (error as Error).message
  }
  finally {
    running.value = false
  }
}

const copied = ref('')
async function copy(name: string, text: string) {
  await navigator.clipboard.writeText(text)
  copied.value = name
  setTimeout(() => copied.value = '', 2000)
}
</script>

<template>
  <section aria-labelledby="api-examples-title" class="space-y-4">
    <h2 id="api-examples-title" class="text-lg font-bold">
      {{ t('api.examplesTitle') }}
    </h2>
    <div class="grid gap-2 grid-cols-1 sm:grid-cols-2 lg:grid-cols-3" role="group" :aria-label="t('api.examplesTitle')">
      <UButton
        v-for="entry in API_EXAMPLES"
        :key="entry.id"
        :icon="entry.icon"
        :label="t(`api.examples.${entry.id}.title`)"
        :color="entry.id === example.id ? 'primary' : 'neutral'"
        :variant="entry.id === example.id ? 'solid' : 'outline'"
        :aria-pressed="entry.id === example.id"
        class="justify-start text-left whitespace-normal min-h-11"
        @click="selected = entry.id"
      />
    </div>

    <UCard id="api-example">
      <template #header>
        <h3 class="text-base font-bold">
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
              <UInput v-model.number="values.lastYear" type="number" :min="values.firstYear" :max="lastYear" class="w-28" />
            </UFormField>
          </template>
          <UFormField v-if="example.inputs.includes('wmo')" :label="t('api.examples.wmo')">
            <UInput v-model="values.wmo" inputmode="numeric" maxlength="5" class="w-28" />
          </UFormField>
        </div>

        <DocsTabs :key="`${example.id}-${tabs.length}`" :tabs="tabs.map(tab => tab.name).join(' ')" :block="`api-${example.id}`">
          <DocsTab v-for="tab in tabs" :key="tab.name" :name="tab.name">
            <!-- the label of the variant, which the tabs' styles show only where there are no tabs -->
            <p>{{ tab.label }}</p>
            <div class="relative api-variant">
              <pre class="api-code" tabindex="0" role="region" :aria-label="tab.label"><code>{{ tab.text }}</code></pre>
              <UButton
                :icon="copied === tab.name ? 'i-ph-check' : 'i-ph-copy'" color="neutral" variant="outline" size="sm"
                :aria-label="t('api.examples.copy')" class="absolute top-2 end-2" @click="copy(tab.name, tab.text)"
              />
            </div>
          </DocsTab>
        </DocsTabs>

        <details class="text-sm">
          <summary class="cursor-pointer font-medium">
            {{ t('api.examples.parts') }}
          </summary>
          <dl class="mt-2 grid gap-x-4 gap-y-1 sm:grid-cols-[auto_1fr]">
            <template v-for="param in params" :key="param.key">
              <dt><code>{{ param.key }}={{ param.text }}</code></dt>
              <dd class="text-muted mb-2 sm:mb-0">
                {{ t(`api.params.${param.key}`) }}
              </dd>
            </template>
          </dl>
        </details>

        <div class="flex flex-wrap items-center gap-3">
          <UButton :label="t('api.examples.run')" icon="i-ph-play" :loading="running" @click="run" />
          <UButton :to="snippets.url" external target="_blank" variant="link" color="neutral" icon="i-ph-arrow-square-out" :label="t('api.examples.open')" />
        </div>
        <p role="status" class="sr-only">
          {{ running ? t('common.loading') : answer ? t('api.examples.answered', { count: answer.rows.length }) : '' }}
        </p>
        <UAlert v-if="failed" color="error" variant="subtle" :title="t('api.examples.failed')" :description="failed" />

        <UTabs v-if="answer" v-model="view" :items="[{ label: t('api.examples.answer'), value: 'answer', slot: 'answer' }, { label: t('api.examples.raw'), value: 'raw', slot: 'raw' }]" :unmount-on-hide="false" variant="link">
          <template #answer>
            <p v-if="!answer.rows.length" class="text-muted">
              {{ t(`api.examples.${example.id}.empty`) }}
            </p>
            <template v-else>
              <ApiBarChart v-if="answer.chart" v-bind="answer.chart" :label="t(`api.examples.${example.id}.title`)" />
              <div class="max-h-80 overflow-auto" tabindex="0" role="region" :aria-label="t('api.examples.answer')">
                <table class="w-full text-sm">
                  <thead>
                    <tr class="border-b border-default">
                      <th v-for="column in answer.columns" :key="column" class="py-1 pr-4 text-left font-semibold">
                        {{ column }}
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="(row, index) in answer.rows" :key="index" class="border-b border-default">
                      <td v-for="(cell, at) in row" :key="at" class="py-1 pr-4 tabular-nums">
                        {{ cell ?? '–' }}
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </template>
          </template>
          <template #raw>
            <pre class="api-code max-h-80" tabindex="0" role="region" :aria-label="t('api.examples.raw')"><code>{{ raw }}</code></pre>
          </template>
        </UTabs>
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
  padding: 0.75rem 3rem 0.75rem 0.75rem;
  border: 1px solid var(--ui-border);
  border-radius: 0.5rem;
  background: var(--ui-bg);
  color: var(--ui-text-highlighted);
  font-family: var(--font-mono, ui-monospace, monospace);
  font-size: 0.8125rem;
  line-height: 1.5;
}
</style>
