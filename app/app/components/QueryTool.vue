<script setup lang="ts">
import type { DropdownMenuItem } from '@nuxt/ui'
import type { Failure } from '~/composables/useQueryRunner'
import type { ChartChoice, ChartPlan } from '~/utils/query-chart'
import type { CompletionModel, Suggestions } from '~/utils/query-completion'
import type { ColumnSummary } from '~/utils/query-engine'
import ProviderCredit from '~/components/ProviderCredit.vue'
import QueryChart from '~/components/QueryChart.vue'
import QueryColumns from '~/components/QueryColumns.vue'
import QueryEditor from '~/components/QueryEditor.vue'
import QueryTables from '~/components/QueryTables.vue'
import ToolPlaceholder from '~/components/ToolPlaceholder.vue'
import { stationWords, useWarningLines } from '~/composables/useWarningLines'
import { extensionNote } from '~/utils/extension-note'
import { MAX_CHART_ROWS, planChart } from '~/utils/query-chart'
import { QUERY_EXAMPLE_MEAN } from '~/utils/query-examples'
import { describeRequestError } from '~/utils/request-error'
import { aboutRows } from '~/utils/row-window'
import { TOUR_FETCH_SCOPE } from '~/utils/tour-scope'

// The Query page (GH-4554): SQL over the data of every provider, with suggestions. The query names the data it wants
// (`wetterdienst.dwd.observation.daily.climate_summary`, a column for each parameter), the page reads from it which stations, parameters and dates are meant, asks the server
// for exactly those with the requests the Explorer makes (`GET /api/stations`, `GET /api/values`), and runs the query itself, in the
// browser, on the rows that came (DuckDB-wasm). The plan under the editor says what is asked of the server before it is asked, and
// what the browser does by itself. The server is never sent SQL.

// The tour's own copy of the page (GH-5035): it starts from the example, and asks for its lists under keys of its
// own, so that the reader's page beside it keeps what it holds
const props = defineProps<{
  /** The query of the example the tour shows, as a shared link has it */
  example?: Record<string, string>
  /** What the lists of this copy are asked for under */
  fetchScope?: string
}>()
const emit = defineEmits<{
  /** Whether there is a result where the empty area was */
  selection: [chosen: boolean]
  /** The reader presses "Show me how" */
  tour: []
}>()
provide(TOUR_FETCH_SCOPE, props.fetchScope)

const { t } = useI18n()
const formatLanguage = useFormatLanguage()

const { catalog, providersState, reloadProviders, failedCoverage, ensureProviders, ensureCoverage, ensureStations, ensureForSuggestions, stationsOf } = useQueryCatalog()
const { phase, detail, plan, result, failure, credits, answerWarnings, units, sums, busy, run, cancel, exportCsv, chartRows, summarize } = useQueryRunner(catalog, ensureProviders, ensureCoverage, ensureStations)

const EXAMPLES = [
  {
    key: 'mean',
    sql: QUERY_EXAMPLE_MEAN,
  },
  {
    key: 'rain',
    sql: `SELECT date_trunc('month', timestamp) AS month,
       round(sum(precipitation_amount), 1) AS rain_mm
FROM wetterdienst.dwd.observation.daily.climate_summary
WHERE station_id = '01975'
  AND timestamp BETWEEN '2023-01-01' AND '2023-12-31'
GROUP BY ALL
ORDER BY month`,
  },
  {
    key: 'flags',
    sql: `SELECT quality_flags, count(*) AS n
FROM wetterdienst.dwd.observation.daily.climate_summary.long
WHERE station_id = '01975'
  AND timestamp BETWEEN '2023-01-01' AND '2023-12-31'
  AND parameter = 'temperature_air_mean_2m'
GROUP BY ALL
ORDER BY n DESC`,
  },
  {
    key: 'stations',
    sql: `SELECT station_id, name, elevation, start_timestamp
FROM wetterdienst.dwd.observation.stations
WHERE region = 'Hamburg'
ORDER BY name`,
  },
] as const

const sql = ref<string>(props.example?.sql ?? EXAMPLES[0].sql)
const editor = ref<InstanceType<typeof QueryEditor> | null>(null)
const hintId = useId()

const exampleItems = computed<DropdownMenuItem[]>(() => EXAMPLES.map(example => ({
  label: t(`queryPage.examples.${example.key}`),
  onSelect: () => {
    sql.value = example.sql
  },
})))

// the key that runs the query, as the reader's keyboard calls it
const mod = ref('Ctrl')
onMounted(() => {
  if (/Mac|iPhone|iPad/.test(navigator.platform))
    mod.value = '⌘'
})

// the tables: beside the editor on a wide screen, behind a button on a narrow one
const wide = useMediaQuery('(min-width: 64rem)')
const tablesOpen = ref(false)

const model = computed<CompletionModel>(() => ({ catalog: catalog.value, stations: stationsOf }))

/** The needs under way, by what they ask for: how many are waiting for it, and whether any of the reads came (GH-4722) */
const needsUnder = new Map<string, { waiting: number, arrived: boolean }>()

/** The suggestions at the cursor lacked the datasets or the stations of a network: read them and ask again */
async function onNeed(needs: Suggestions['needs'], explicit = false) {
  // every keystroke made while a list loads is a need that waits for the same request: the suggestions are asked for again once, when
  // the last of them has settled (GH-4722), not once for each, which would restart the completion and merge the lists as often. Needs for
  // other reads are no part of the batch: what is ready is not held back by a list that is slow
  const key = [...needs.coverage.map(network => `coverage|${network}`), ...needs.stations.map(need => `stations|${need.network}|${need.datasets.join(',')}`)].sort().join(';')
  const batch = needsUnder.get(key) ?? { waiting: 0, arrived: false }
  needsUnder.set(key, batch)
  batch.waiting++
  try {
    if (await ensureForSuggestions(needs, explicit))
      batch.arrived = true
  }
  finally {
    batch.waiting--
    if (!batch.waiting) {
      needsUnder.delete(key)
      if (batch.arrived)
        editor.value?.suggestAgain()
    }
  }
}

async function openNetwork(key: string) {
  try {
    await ensureCoverage(key)
  }
  catch {
    // the list shows no datasets for it; opening it again asks again
  }
}

const PHASES = new Set(['starting', 'providers', 'planning', 'stations', 'fetching', 'loading', 'running'])
/** How long a start of DuckDB, a large download, is waited for by the tour's Retry before it is made anew (GH-5035) */
const START_GIVEN_UP_MS = 30_000
let startingSince = 0
watch(phase, (now) => {
  if (now === 'starting')
    startingSince = Date.now()
})
const phaseText = computed(() => PHASES.has(phase.value) ? t(`queryPage.phase.${phase.value}`, detail.value) : '')

const failureText = computed(() => failure.value ? describeFailure(failure.value) : '')

/** DuckDB's own words for a function it lacks ("it exists in the parquet extension, INSTALL it") are no advice here: the note under them says this page loads no extension */
const failureNote = computed(() => failure.value && (failure.value.kind === 'parse' || failure.value.kind === 'run') ? extensionNote(failure.value.message, t) : null)

function describeFailure(value: Failure): string {
  switch (value.kind) {
    case 'refused': {
      const { suggestions, ...params } = value.refusal.params
      // the month of a date that has no such day, by name, in the language of the page (`Intl` has the names, standing alone)
      const monthName = typeof params.month === 'number' ? new Intl.DateTimeFormat(formatLanguage.value, { month: 'long', timeZone: 'UTC' }).format(Date.UTC(2000, params.month - 1, 1)) : ''
      return t(`queryPage.refusal.${value.refusal.code}`, { ...params, monthName, hint: suggestions ? t('queryPage.didYouMean', { names: String(suggestions) }) : '' })
    }
    case 'invalid':
      return t(value.key, value.params ?? {})
    case 'parse':
      return t('queryPage.parseFailed', { message: value.message })
    case 'start':
      return t('queryPage.startFailed', { error: value.message })
    case 'providers':
      return t('queryPage.providersFailed', { detail: (value.message || t('common.requestFailed')).replace(/[.\s]+$/, '') })
    case 'request':
      return t('queryPage.requestFailed', { table: value.table, detail: describeRequestError(value.error, t) })
    case 'read':
      // what the backend says, as the other reads of a run give it (`Backend error 503: <detail>`)
      return describeRequestError(value.error, t)
    case 'run':
      return t('queryPage.runFailed', { message: value.message })
  }
}

function warningText(warning: { code: string, params: Record<string, string | number> }): string {
  const { suggestions, ...params } = warning.params
  return t(`queryPage.warning.${warning.code}`, { ...params, hint: suggestions ? t('queryPage.didYouMean', { names: String(suggestions) }) : '' })
}

// What the servers said about the answers, worded by the codes (`utils/response-warning.ts`). A parameter is the path the query writes, and the warnings of
// several answers that come to the same words are one line
const warningLinesOf = useWarningLines()
const serverLines = computed(() => {
  const lines = answerWarnings.value.flatMap(({ warning, names, unwindowed }) => warningLinesOf([warning], { page: 'query', unwindowed, subject: path => path, station: stationWords(names) }))
  return [...new Map(lines.map(line => [line.text, line])).values()]
})

const reasonText = (reason: string, columns: string[]) => t(`queryPage.local.${reason}`, { columns: columns.join(', ') })

const nf = computed(() => new Intl.NumberFormat(formatLanguage.value))
const seconds = (ms: number) => (ms / 1000).toLocaleString(formatLanguage.value, { maximumFractionDigits: 1, minimumFractionDigits: 1 })

/** The columns that hold numbers, which are set to the right */
const numeric = computed(() => {
  const columns = new Set<string>()
  for (const column of result.value?.columns ?? []) {
    const first = result.value?.rows.find(row => row[column] !== null && row[column] !== undefined)
    if (typeof first?.[column] === 'number')
      columns.add(column)
  }
  return columns
})

function cell(value: unknown): string {
  if (value === null || value === undefined)
    return ''
  return typeof value === 'object' ? JSON.stringify(value) : String(value)
}

const runKeys = computed(() => `${mod.value}+Enter`)
const resultId = useId()

// -- the views of the result: the table, a chart of it, the statistics of its columns ------------------------------------------------

type View = 'table' | 'chart' | 'columns'
const VIEWS: View[] = ['table', 'chart', 'columns']
const view = ref<View>('table')
const viewButtons = ref<HTMLButtonElement[]>([])

/** The arrow keys move between the views, as a set of tabs does, and the Home and End keys go to the first and the last */
function onViewKey(event: KeyboardEvent) {
  const at = VIEWS.indexOf(view.value)
  const to = event.key === 'ArrowRight' ? (at + 1) % VIEWS.length : event.key === 'ArrowLeft' ? (at + VIEWS.length - 1) % VIEWS.length : event.key === 'Home' ? 0 : event.key === 'End' ? VIEWS.length - 1 : -1
  if (to < 0)
    return
  event.preventDefault()
  view.value = VIEWS[to]!
  nextTick(() => viewButtons.value[to]?.focus())
}

/** All the rows of the result, more than the table keeps, for the chart (GH-4664): read from the result DuckDB holds, once for a result, never fetched */
const chartData = shallowRef<{ source: object, rows: Record<string, unknown>[] } | null>(null)
const summary = shallowRef<{ source: object, columns: ColumnSummary[] } | null>(null)
const summaryFailed = ref(false)

/**
 * What the reader picked of the chart, for the result it was picked for: kept while the columns are the same (a query run again), taken
 * back to the automatic choice when a query has other columns (their names or kinds), and never stored
 */
const picked = shallowRef<{ columns: string, choice: Partial<ChartChoice> } | null>(null)
const columnsKey = computed(() => (result.value?.columns ?? []).map((column, index) => `${column}:${result.value?.types[index]}`).join('|'))
const choice = computed(() => picked.value?.columns === columnsKey.value ? picked.value.choice : undefined)
// a result with other columns than the pick was made for takes the pick away for good, which a run's empty moment between two results does not
watch(columnsKey, (key) => {
  if (key && picked.value && picked.value.columns !== key)
    picked.value = null
})

const chartPlan = computed<ChartPlan | null>(() => {
  const answered = result.value
  if (!answered)
    return null
  const rows = answered.total > answered.rows.length && chartData.value?.source === answered ? chartData.value.rows : answered.rows
  return planChart({ columns: answered.columns, types: answered.types, rows, total: answered.total, nullLabel: t('queryPage.chart.noValue'), sums: new Set(sums.value) }, choice.value)
})
const chartColumns = computed(() => (result.value?.columns ?? []).map((name, index) => ({ name, kind: result.value!.types[index]! })))

/** A picker was used: what it says, with the rest as the chart has it (the automatic choice's, to begin with) */
function chooseChart(patch: Partial<ChartChoice>) {
  if (chartPlan.value)
    picked.value = { columns: columnsKey.value, choice: { ...chartPlan.value.choice, ...patch } }
}
const summaryColumns = computed(() => summary.value?.source === result.value ? summary.value!.columns : null)

watch([view, result], async ([shown, answered]) => {
  if (!answered)
    return
  try {
    // the chart draws every row (up to MAX_CHART_ROWS); a result that fits the table's rows needs no more
    if (shown === 'chart' && answered.total > answered.rows.length && chartData.value?.source !== answered) {
      const rows = await chartRows(Math.min(answered.total, MAX_CHART_ROWS))
      if (rows && result.value === answered)
        chartData.value = { source: answered, rows }
    }
    // the statistics are asked for when the view is opened, not at every run
    if (shown === 'columns' && summary.value?.source !== answered) {
      summaryFailed.value = false
      const columns = await summarize()
      if (columns && result.value === answered)
        summary.value = { source: answered, columns }
    }
  }
  catch {
    if (shown === 'columns')
      summaryFailed.value = true
  }
}, { immediate: true })

watch(() => !!result.value, chosen => emit('selection', chosen), { immediate: true })

// what the tour waits for, step by step, and what it does (GH-5035)
defineExpose({
  tourStatus: computed(() => ({ busy: busy.value, rows: result.value?.total ?? null, failure: failureText.value })),
  runQuery: () => run(sql.value),
  showTable: () => {
    view.value = 'table'
  },
  tourRetry: () => {
    // a DuckDB that is slow to start is waited for, one that does not start is not: a new copy starts one of its own
    if (phase.value === 'starting')
      return Date.now() - startingSince < START_GIVEN_UP_MS
    if (!busy.value && !failure.value)
      return false
    void run(sql.value)
    return true
  },
})
</script>

<template>
  <div class="page-body">
    <div class="query-layout">
      <aside class="query-aside" data-testid="query-aside">
        <QueryTables v-if="wide" :catalog="catalog" :providers-state="providersState" :reload-providers="reloadProviders" :failed-networks="failedCoverage" :load-network="openNetwork" @insert="editor?.insert($event)" @open="openNetwork" />
        <template v-else>
          <UButton
            :label="t('queryPage.tablesTitle')"
            icon="i-ph-table"
            :trailing-icon="tablesOpen ? 'i-ph-caret-up' : 'i-ph-caret-down'"
            color="neutral"
            variant="outline"
            block
            :aria-expanded="tablesOpen"
            aria-controls="query-tables-narrow"
            data-testid="query-tables-toggle"
            @click="tablesOpen = !tablesOpen"
          />
          <div v-if="tablesOpen" id="query-tables-narrow">
            <QueryTables :catalog="catalog" :providers-state="providersState" :reload-providers="reloadProviders" :failed-networks="failedCoverage" :load-network="openNetwork" @insert="editor?.insert($event)" @open="openNetwork" />
          </div>
        </template>
      </aside>

      <div class="query-main">
        <section class="query-card" aria-labelledby="query-editor-title">
          <h2 id="query-editor-title" class="sr-only">
            {{ t('queryPage.editorLabel') }}
          </h2>
          <div class="query-toolbar">
            <UButton :label="t('queryPage.run')" icon="i-ph-play-fill" :loading="busy" :disabled="busy" :title="t('queryPage.runHint', { keys: runKeys })" data-testid="query-run" data-tour="query-run" @click="run(sql)" />
            <UButton :label="t('queryPage.planOnly')" icon="i-ph-list-checks" color="neutral" variant="outline" :disabled="busy" :title="t('queryPage.planHint')" data-testid="query-plan-only" @click="run(sql, false)" />
            <UButton v-if="busy" :label="t('queryPage.cancel')" icon="i-ph-x" color="neutral" variant="ghost" data-testid="query-cancel" @click="cancel" />
            <UDropdownMenu :items="exampleItems" :modal="false">
              <UButton :label="t('queryPage.examplesLabel')" trailing-icon="i-ph-caret-down" color="neutral" variant="outline" data-testid="query-examples" data-tour="query-examples" />
            </UDropdownMenu>
            <span class="query-toolbar-note">{{ t('queryPage.privacyNote') }}</span>
          </div>
          <QueryEditor
            ref="editor"
            v-model="sql"
            :model="model"
            :label="t('queryPage.editorLabel')"
            :described-by="hintId"
            data-tour="query-editor"
            @run="run(sql)"
            @plan="run(sql, false)"
            @need="onNeed"
          />
          <p :id="hintId" class="query-hint">
            {{ t('queryPage.editorHint', { keys: runKeys }) }}
          </p>

          <!-- what will be asked of the server, and what the browser does by itself: told before the values are asked for -->
          <div class="query-plan" data-testid="query-plan" aria-labelledby="query-plan-title" role="region">
            <h3 id="query-plan-title" class="query-plan-title">
              {{ t('queryPage.planTitle') }}
              <span v-if="phaseText" class="query-phase" role="status" data-testid="query-phase">
                <UIcon name="i-ph-circle-notch" class="size-4 motion-safe:animate-spin" aria-hidden="true" />
                {{ phaseText }}
              </span>
            </h3>
            <p v-if="!plan" class="query-plan-empty" :data-testid="failureText ? 'query-plan-none' : 'query-plan-empty'">
              {{ failureText ? t('queryPage.planNone') : t('queryPage.planEmpty') }}
            </p>
            <div v-else class="query-steps">
              <div class="query-step" data-testid="query-plan-stations">
                <h4><span class="query-step-n">1</span>{{ t('queryPage.planStations') }}</h4>
                <p v-if="!plan.lists.length">
                  {{ t('queryPage.planNoList') }}
                </p>
                <p v-for="list in plan.lists" :key="list.network">
                  {{ t('queryPage.planList', { network: list.network, count: nf.format(list.count), datasets: list.datasets.join(', ') }) }}
                </p>
              </div>
              <div class="query-step" data-testid="query-plan-values">
                <h4><span class="query-step-n">2</span>{{ t('queryPage.planValues') }}</h4>
                <p v-if="!plan.requests.length">
                  {{ plan.tables ? t('queryPage.planNoRequest') : t('queryPage.planNoTable') }}
                </p>
                <div v-for="request in plan.requests" :key="request.table" class="query-request">
                  <code class="query-table-name" data-testid="query-request-table">{{ request.table }}</code>
                  <code class="query-url" data-testid="query-request-url">{{ request.url }}</code>
                  <p>
                    {{ t('queryPage.planRequest', { stations: nf.format(request.stations), parameters: request.parameters ?? request.parameterCount }) }}<template v-if="request.window">
                      {{ ' · ' }}{{ request.window.start }} – {{ request.window.end }}
                    </template>
                  </p>
                  <p data-testid="query-request-parameters">
                    {{ request.parameters ? t('queryPage.planParameters', { names: request.fetched.join(', ') }) : t('queryPage.planParametersAll', { count: request.fetched.length }) }}
                  </p>
                  <p class="font-semibold" data-testid="query-request-rows">
                    {{ request.rows === null ? t('queryPage.rowsUnknown') : t('queryPage.rowsUpTo', { rows: nf.format(aboutRows(request.rows)) }) }}
                  </p>
                  <p v-if="request.shape === 'wide' && request.tableRows !== null && request.parameterCount > 1" data-testid="query-request-table-rows">
                    {{ t('queryPage.tableRowsUpTo', { rows: nf.format(aboutRows(request.tableRows)) }) }}
                  </p>
                </div>
                <ul v-if="plan.sent.length" class="query-conditions" :aria-label="t('queryPage.sentLabel')">
                  <li v-for="(condition, index) in plan.sent" :key="index">
                    <code>{{ condition.text }}</code>
                  </li>
                </ul>
              </div>
              <div class="query-step" data-testid="query-plan-here">
                <h4><span class="query-step-n">3</span>{{ t('queryPage.planHere') }}</h4>
                <p>{{ t('queryPage.planHereBody') }}</p>
                <ul v-if="plan.local.length" class="query-conditions" :aria-label="t('queryPage.localLabel')">
                  <li v-for="(condition, index) in plan.local" :key="index">
                    {{ reasonText(condition.reason, condition.columns) }}
                  </li>
                </ul>
              </div>
            </div>
            <ul v-if="plan?.warnings.length" class="query-warnings" data-testid="query-warnings">
              <li v-for="(warning, index) in plan.warnings" :key="index">
                {{ warningText(warning) }}
              </li>
            </ul>
          </div>
          <div v-if="failureText" class="query-failure" role="alert" data-testid="query-failure">
            <UIcon name="i-ph-warning" class="size-5 shrink-0" aria-hidden="true" />
            <div class="query-failure-text">
              <p>{{ failureText }}</p>
              <p v-if="failureNote" class="query-failure-note" data-testid="query-failure-note">
                {{ failureNote }}
              </p>
            </div>
          </div>
        </section>

        <section class="query-card" :aria-labelledby="`${resultId}-title`" :aria-busy="busy" data-tour="query-result">
          <div class="query-result-head">
            <h2 :id="`${resultId}-title`" class="query-result-title">
              {{ t('queryPage.resultTitle') }}
            </h2>
            <template v-if="result">
              <span class="query-pill" data-testid="query-count">{{ t('queryPage.rowsCount', { count: result.total }, result.total) }}</span>
              <span class="query-pill">{{ t('queryPage.timings', { fetch: seconds(result.fetchMs), run: seconds(result.runMs) }) }}</span>
              <UButton :label="t('queryPage.exportCsv')" :aria-label="t('queryPage.exportLabel')" icon="i-ph-download-simple" size="sm" color="neutral" variant="outline" class="ms-auto" data-testid="query-export-csv" data-tour="query-take" @click="exportCsv" />
            </template>
          </div>

          <ToolPlaceholder v-if="!result" tool="query">
            <TourStartButton v-if="!example" place="empty" @press="emit('tour')" />
          </ToolPlaceholder>
          <template v-else>
            <div class="query-views" role="tablist" :aria-label="t('queryPage.view.label')" data-testid="query-views" @keydown="onViewKey">
              <button
                v-for="(name, index) in VIEWS"
                :id="`${resultId}-tab-${name}`"
                :key="name"
                :ref="(el) => { if (el) viewButtons[index] = el as HTMLButtonElement }"
                type="button"
                role="tab"
                class="query-view"
                :aria-selected="view === name"
                :aria-controls="`${resultId}-panel-${name}`"
                :tabindex="view === name ? 0 : -1"
                :data-testid="`query-view-${name}`"
                @click="view = name"
              >
                <UIcon :name="name === 'table' ? 'i-ph-table' : name === 'chart' ? 'i-ph-chart-line' : 'i-ph-columns'" class="size-4" aria-hidden="true" />
                {{ t(`queryPage.view.${name}`) }}
              </button>
            </div>
            <div v-show="view === 'table'" :id="`${resultId}-panel-table`" role="tabpanel" :aria-labelledby="`${resultId}-tab-table`">
              <p v-if="result.total > result.rows.length" class="query-hint px-3" data-testid="query-shown">
                {{ t('queryPage.shown', { shown: nf.format(result.rows.length), total: nf.format(result.total) }) }}
              </p>
              <p v-if="!result.total" class="query-hint px-3" role="status" data-testid="query-empty">
                {{ t('queryPage.empty') }}
              </p>
              <div v-else class="query-table-wrap" role="region" :aria-label="t('queryPage.resultTitle')" tabindex="0" data-testid="query-result">
                <table class="query-table-result">
                  <thead>
                    <tr>
                      <th v-for="column in result.columns" :key="column" scope="col" :class="{ num: numeric.has(column) }">
                        {{ column }}
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="(row, index) in result.rows" :key="index">
                      <td v-for="column in result.columns" :key="column" :class="{ num: numeric.has(column) }">
                        {{ cell(row[column]) }}
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
            <div v-if="view === 'chart' && chartPlan" :id="`${resultId}-panel-chart`" role="tabpanel" :aria-labelledby="`${resultId}-tab-chart`">
              <QueryChart :plan="chartPlan" :columns="chartColumns" :units="units" :automatic="!choice" @choose="chooseChart" @reset="picked = null" />
            </div>
            <div v-if="view === 'columns'" :id="`${resultId}-panel-columns`" role="tabpanel" :aria-labelledby="`${resultId}-tab-columns`">
              <QueryColumns :summary="summaryColumns" :failed="summaryFailed" />
            </div>
            <ul v-if="serverLines.length" class="query-warnings px-3" data-testid="query-answer-warnings">
              <li v-for="line in serverLines" :key="line.text">
                <i18n-t v-if="line.lang" keypath="queryPage.serverSaid" tag="span" scope="global">
                  <template #message>
                    <span :lang="line.lang">{{ line.text }}</span>
                  </template>
                </i18n-t>
                <template v-else>
                  {{ line.text }}
                </template>
              </li>
            </ul>
            <div class="query-credit" data-testid="query-credit">
              <ProviderCredit v-for="credit in credits" :key="credit.provider" :provider="credit.provider" :terms="credit.terms" />
            </div>
          </template>
        </section>
      </div>
    </div>
  </div>
</template>

<style>
.query-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 1rem;
  align-items: start;
}
@media (min-width: 64rem) {
  .query-layout {
    grid-template-columns: minmax(15rem, 18rem) minmax(0, 1fr);
    gap: 1.25rem;
  }
  .query-aside {
    position: sticky;
    top: calc(var(--header-height, 4rem) + 0.75rem);
  }
}
.query-main {
  display: flex;
  flex-direction: column;
  gap: 1rem;
  min-width: 0;
}
.query-card {
  display: flex;
  flex-direction: column;
  min-width: 0;
  border: 1px solid var(--ui-border);
  border-radius: calc(var(--ui-radius) * 2.5);
  background: var(--ui-bg);
  overflow: hidden;
}
@media screen and (width < 40rem) {
  .query-card {
    margin-inline: -1rem;
    border-radius: 0;
    border-inline-width: 0;
  }
}
.query-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.5rem;
  padding: 0.625rem 0.75rem;
  border-bottom: 1px solid var(--ui-border);
}
.query-toolbar-note {
  margin-inline-start: auto;
  font-size: 0.8125rem;
  color: var(--ui-text-muted);
}
.query-hint {
  padding: 0.375rem 0.75rem;
  font-size: 0.8125rem;
  color: var(--ui-text-muted);
}
.query-plan {
  padding: 0.75rem;
  border-top: 1px solid var(--ui-border);
  background: var(--ui-bg-muted, var(--ui-bg));
}
.query-plan-title {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.75rem;
  margin-bottom: 0.5rem;
  font-size: 0.8125rem;
  font-weight: 700;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: var(--ui-text-muted);
}
.query-phase {
  display: inline-flex;
  align-items: center;
  gap: 0.375rem;
  font-size: 0.875rem;
  font-weight: 600;
  letter-spacing: 0;
  text-transform: none;
  color: var(--ui-text);
}
.query-plan-empty {
  font-size: 0.875rem;
  color: var(--ui-text-muted);
}
.query-steps {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 0.625rem;
}
@media (min-width: 72rem) {
  .query-steps {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}
.query-step {
  min-width: 0;
  padding: 0.625rem 0.75rem;
  border: 1px solid var(--ui-border);
  border-radius: calc(var(--ui-radius) * 2);
  background: var(--ui-bg);
  font-size: 0.8125rem;
  color: var(--ui-text);
}
.query-step h4 {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  margin-bottom: 0.25rem;
  font-size: 0.875rem;
  font-weight: 700;
  color: var(--ui-text-highlighted);
}
.query-step-n {
  display: inline-grid;
  place-items: center;
  width: 1.25rem;
  height: 1.25rem;
  border-radius: 999px;
  background: var(--ui-primary);
  color: var(--ui-bg);
  font-size: 0.75rem;
}
.query-step p + p,
.query-step .query-request + .query-request {
  margin-top: 0.25rem;
}
.query-url {
  display: block;
  margin-bottom: 0.25rem;
  font-family: var(--font-mono);
  font-size: 0.75rem;
  overflow-wrap: anywhere;
  color: var(--ui-text-highlighted);
}
.query-conditions {
  margin-top: 0.375rem;
  padding-top: 0.375rem;
  border-top: 1px dashed var(--ui-border);
}
.query-conditions code {
  font-family: var(--font-mono);
  font-size: 0.75rem;
  overflow-wrap: anywhere;
}
.query-warnings {
  margin-top: 0.5rem;
  font-size: 0.8125rem;
  color: var(--ui-text);
}
.query-failure {
  display: flex;
  align-items: flex-start;
  gap: 0.5rem;
  margin: 0;
  padding: 0.75rem;
  border-top: 1px solid var(--ui-border);
  font-size: 0.9375rem;
  color: var(--ui-text-highlighted);
  background: color-mix(in srgb, var(--color-tile-heat) 9%, var(--ui-bg));
}
.query-failure-text {
  min-width: 0;
}
.query-failure-text p {
  margin: 0;
}
.query-failure-text .query-failure-note {
  margin-top: 0.5rem;
}
.query-result-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.5rem;
  padding: 0.625rem 0.75rem;
  border-bottom: 1px solid var(--ui-border);
}
.query-result-title {
  margin-inline-end: 0.5rem;
  font-size: 1rem;
  font-weight: 700;
  color: var(--ui-text-highlighted);
}
.query-pill {
  padding: 0.125rem 0.625rem;
  border-radius: 999px;
  background: var(--ui-bg-elevated);
  font-size: 0.8125rem;
  font-weight: 600;
  color: var(--ui-text);
}
.query-table-wrap {
  max-height: 32rem;
  overflow: auto;
}
.query-table-result {
  width: 100%;
  border-collapse: collapse;
  font-family: var(--font-mono);
  font-size: 0.8125rem;
}
.query-table-result th {
  position: sticky;
  top: 0;
  padding: 0.5rem 0.75rem;
  background: var(--ui-bg-elevated);
  border-bottom: 1px solid var(--ui-border);
  font-family: var(--font-sans);
  font-size: 0.75rem;
  font-weight: 700;
  text-align: start;
  white-space: nowrap;
  color: var(--ui-text);
}
.query-table-result td {
  max-width: 24rem;
  padding: 0.3125rem 0.75rem;
  border-bottom: 1px solid var(--ui-border);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--ui-text-highlighted);
}
.query-table-result .num {
  text-align: end;
  font-variant-numeric: tabular-nums;
}
.query-credit {
  padding: 0.625rem 0.75rem;
  border-top: 1px solid var(--ui-border);
}
.query-table-name {
  display: block;
  margin-bottom: 0.125rem;
  font-family: var(--font-mono);
  font-size: 0.75rem;
  font-weight: 700;
  overflow-wrap: anywhere;
  color: var(--ui-text-highlighted);
}
.query-views {
  display: flex;
  gap: 0.25rem;
  padding: 0.375rem 0.75rem 0;
  border-bottom: 1px solid var(--ui-border);
}
.query-view {
  display: inline-flex;
  align-items: center;
  gap: 0.375rem;
  min-height: 2.25rem;
  padding: 0.25rem 0.75rem;
  margin-bottom: -1px;
  border: 1px solid transparent;
  border-radius: 0.5rem 0.5rem 0 0;
  font-size: 0.875rem;
  font-weight: 600;
  color: var(--ui-text-muted);
}
.query-view:hover {
  color: var(--ui-text-highlighted);
}
.query-view[aria-selected='true'] {
  border-color: var(--ui-border);
  border-bottom-color: var(--ui-bg);
  background: var(--ui-bg);
  color: var(--ui-text-highlighted);
}
</style>
