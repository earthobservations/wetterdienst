<script setup lang="ts">
import type { RecordBatch, Vector } from 'apache-arrow'
import type { Value } from '#shared/types/api'
import { columnOf, ipcOf, listColumnOf } from '~/utils/arrow-columns'
import { plainRows } from '~/utils/arrow-rows'
import { readEngineFiles } from '~/utils/engine-files'
import { extensionNote } from '~/utils/extension-note'
import { HARDENING } from '~/utils/query-hardening'
import { validateColumns, validateQuery } from '~/utils/query-validator'
import { field } from '~/utils/values-export'

const props = defineProps<{
  data: Value[]
  expectedColumns: string[]
}>()

const emit = defineEmits<{
  dataTransformed: [results: Value[]]
}>()

const { t } = useI18n()

// Translate a validator result (errorKey/warningKey/messageKey + params) to text.
function valText(key: string | undefined, params?: Record<string, string>): string {
  return key ? t(key, params ?? {}) : ''
}

// Track if we're in query mode
const isQueryMode = ref(false)

// Query state
const query = ref(`SELECT * FROM data LIMIT 100`)
// the rows of the run that answered last, null while none has: a result of no rows is a result,
// which the table shows empty and the panel tells (GH-2163)
const queryResults = ref<Value[] | null>(null)
const isExecuting = ref(false)
const error = ref<string | null>(null)
const errorNote = ref<string | null>(null)
const warning = ref<string | null>(null)
const columnValidationMessage = ref<string | null>(null)
const syntaxError = ref<string | null>(null)
// what is said under DuckDB's message, which is shown as it is: that no extension is loaded, where the message is about one
const syntaxNote = ref<string | null>(null)
const isValidating = ref(false)

// The example queries, each with the columns it reads, offered where the rows carry them: a wide
// table has no `parameter` or `value`, only an interpolation `taken_station_ids`, only a summary
// `taken_station_id`
const EXAMPLE_QUERIES = [
  {
    labelKey: 'query.exampleAll',
    query: 'SELECT * FROM data LIMIT 100',
    reads: [],
  },
  {
    labelKey: 'query.exampleParameter',
    query: 'SELECT * FROM data WHERE parameter = \'temperature_air_mean_2m\' LIMIT 100',
    reads: ['parameter'],
  },
  {
    labelKey: 'query.exampleTimestamp',
    query: 'SELECT timestamp, parameter, AVG(value) as avg_value FROM data GROUP BY timestamp, parameter ORDER BY timestamp LIMIT 100',
    reads: ['timestamp', 'parameter', 'value'],
  },
  {
    labelKey: 'query.exampleRange',
    query: 'SELECT * FROM data WHERE value > 10 AND value < 30 LIMIT 100',
    reads: ['value'],
  },
  {
    labelKey: 'query.exampleRecent',
    query: 'SELECT * FROM data ORDER BY timestamp DESC LIMIT 100',
    reads: ['timestamp'],
  },
  {
    labelKey: 'query.exampleStations',
    query: 'SELECT taken_station_ids, parameter, COUNT(*) as count, AVG(value) as avg_value FROM data GROUP BY taken_station_ids, parameter LIMIT 100',
    reads: ['taken_station_ids', 'parameter', 'value'],
  },
  {
    labelKey: 'query.exampleStation',
    query: 'SELECT taken_station_id, parameter, COUNT(*) as count, AVG(value) as avg_value FROM data GROUP BY taken_station_id, parameter LIMIT 100',
    reads: ['taken_station_id', 'parameter', 'value'],
  },
]
const exampleQueries = computed(() =>
  EXAMPLE_QUERIES.filter(example => example.reads.every(column => props.expectedColumns.includes(column))),
)

// DuckDB instance
let db: any = null
let conn: any = null
// DuckDB's start, which a run and the syntax check share rather than start a database each
let started: Promise<void> | null = null
// the start failed: a run starts DuckDB again, the syntax check does not, rather than at every pause
// in typing; and why, which the run tells
let startFailed = false
let startError = ''

// Initialize DuckDB
function initDuckDB({ again = false } = {}): Promise<void> {
  if (again && startFailed) {
    started = null
    startFailed = false
  }
  started ??= startDuckDB()
  return started
}

async function startDuckDB() {
  let database: any = null
  try {
    // The files of DuckDB-wasm's build with exception handling (every browser since 2022 has it), which Vite
    // publishes under `/_nuxt/` with the app. The build without it is another 39 MB for browsers nobody has, and the
    // one with threads needs a page that is cross-origin isolated.
    // The addresses of the engine's files are imported here and not at the top of the component: a static import has the server's
    // page name the 5 MB module and its worker to be fetched ahead, on every first visit of the Explorer (GH-4869)
    const [duckdb, { default: workerUrl }, { default: wasmUrl }] = await Promise.all([
      import('@duckdb/duckdb-wasm'),
      import('@duckdb/duckdb-wasm/dist/duckdb-browser-eh.worker.js?url'),
      import('@duckdb/duckdb-wasm/dist/duckdb-eh.wasm?url'),
    ])

    // The browser has to run the build with exception handling, the only one the app serves (below)
    if (!(await duckdb.getPlatformFeatures()).wasmExceptions)
      throw new Error('this browser lacks WebAssembly exception handling')

    // The worker and the module are the app's own files (GH-3094), no longer a CDN's: the worker runs as a
    // script of this origin. Being the same origin, it starts from its URL, with no blob and no `importScripts`.
    await readEngineFiles([workerUrl, wasmUrl])
    const worker = new Worker(workerUrl)
    const logger = new duckdb.ConsoleLogger()
    database = new duckdb.AsyncDuckDB(logger, worker)
    await database.instantiate(wasmUrl)

    // Shut before anything else is asked of it, the settings the Query page runs too (`query-hardening.ts`, GH-4560): no extension is
    // installed or loaded, nothing outside the database is read or written, and none of it can be set again. The panel writes no file,
    // so the one file the settings leave open is never used here; the Content-Security-Policy stops the same requests a second time
    conn = await database.connect()
    for (const statement of HARDENING)
      await conn.query(statement)
    db = database
  }
  catch (err: any) {
    // told by the run that waits for it, not by one left behind or the syntax check
    console.error('Failed to initialize DuckDB:', err)
    database?.terminate().catch(() => {})
    conn = null
    startFailed = true
    // anything can be thrown, `undefined` included, and reading it must not fail the start's promise
    startError = err?.message || t('query.unknownError')
  }
}

// Load rows into DuckDB's `data` table, stopping before its next step once `superseded`, or not
// starting when superseded while it waited for the load before it
async function loadDataIntoDB(rows: Value[], superseded: () => boolean) {
  if (superseded())
    return

  // Every column any row carries, in the order they first appear, a DOUBLE where it holds numbers
  // and nothing else but nulls, found in one pass over the rows: the first row alone left out a
  // column only later rows carry, and made one it held null in VARCHAR, which `avg` and `>` refuse.
  // A column with no value at all stays VARCHAR, which compares with a string where a DOUBLE fails.
  // A column of lists and nulls, an interpolation's `taken_station_ids`, is a VARCHAR[], which
  // `list_contains` and `unnest` take, where its lists went in as their text joined by commas
  const kinds = new Map<string, 'none' | 'number' | 'list' | 'text'>()
  for (const row of rows) {
    for (const [col, value] of Object.entries(row)) {
      const kind = kinds.get(col) ?? 'none'
      if (value === null || value === undefined) {
        kinds.set(col, kind)
        continue
      }
      const found = typeof value === 'number' ? 'number' : Array.isArray(value) ? 'list' : 'text'
      // a column holding values of two kinds is text
      kinds.set(col, kind === 'none' || kind === found ? found : 'text')
    }
  }

  // The rows go to DuckDB as an Arrow table, its columns made from buffers (`arrow-columns.ts`) and handed over as one IPC stream, where
  // each 100 rows were an `INSERT ... VALUES` text (GH-4560). A value of a text column is its text, as the quoted one was
  const text = (value: unknown) => value === null || value === undefined ? null : String(value)
  const columns: Record<string, Vector> = {}
  for (const [col, kind] of kinds) {
    if (superseded())
      return
    const values = rows.map(row => field(row, col))
    columns[col] = kind === 'list'
      ? await listColumnOf(values.map(value => Array.isArray(value) ? value.map(text) : null))
      : kind === 'number'
        ? await columnOf('DOUBLE', values as (number | null)[])
        : await columnOf('VARCHAR', values.map(text))
  }
  const stream = await ipcOf(columns)
  if (superseded())
    return

  // Drop table if exists, and create it from the stream: an ordinary table, as the check and the run each have a connection of their
  // own and a temporary table belongs to the one that made it
  await conn.query('DROP TABLE IF EXISTS data')
  if (superseded())
    return
  await conn.insertArrowFromIPCStream(stream, { name: 'data', create: true })
}

// The load of the panel's rows into the table, which a run and the syntax check await rather than
// load it each, their statements interleaved. A load of newer rows starts once the one before it
// has ended, which stops before its next step rather than insert rows nobody will query. A load
// that failed is tried again by the next run (`again`), not by the syntax check at every pause in
// typing. `lastLoad` is the one started last, which the next waits for even once it is forgotten
let tableLoad: { rows: Value[], done: Promise<void>, failed: boolean } | null = null
let lastLoad: Promise<void> = Promise.resolve()

function loadTable(rows: Value[], { again = false } = {}): Promise<void> {
  if (tableLoad?.rows !== rows || (again && tableLoad.failed)) {
    const before = lastLoad.catch(() => {})
    const load = { rows, done: Promise.resolve(), failed: false }
    load.done = before.then(() => loadDataIntoDB(rows, () => tableLoad !== load))
    load.done.catch(() => {
      load.failed = true
    })
    tableLoad = load
    lastLoad = load.done
  }
  return tableLoad.done
}

// The connections whose statement DuckDB is running, the run's and the syntax check's: leaving a run, or a newer check, cancels them
const sending = new Set<any>()
const checking = new Set<any>()

function cancelAll(connections: Set<any>) {
  for (const connection of connections)
    connection.cancelSent().catch(() => {})
}

// A statement sent on a connection of its own, which DuckDB runs a slice at a time between polls, so
// that leaving its run, or a newer check, can cancel it (GH-2143, GH-4560): `query()` held DuckDB until the statement ended, and the
// next run and the syntax check waited for it. Its own, as a statement on the connection of a query
// under way ends that query, and a later run's query on it would meet this one's result being read.
// The result is read a batch at a time, and no further once `left`, which a cancel, once
// the statement has ended, no longer stops. Null where it was left
async function sendOn(sql: string, left: () => boolean, inFlight: Set<any>) {
  const connection = await db.connect()
  try {
    if (left())
      return null
    inFlight.add(connection)
    const reader = await connection.send(sql)
    const batches: RecordBatch[] = []
    for await (const batch of reader) {
      if (left())
        return null
      batches.push(batch)
    }
    return batches
  }
  finally {
    inFlight.delete(connection)
    connection.close().catch(() => {})
  }
}

// The check the panel waits for. A newer check and unmounting move it on, and a check that is no
// longer it, or whose rows a Fetch has replaced, tells nothing: its statements may have met the
// newer rows' load between its DROP and the Arrow insert, and its answer is about text since edited
let currentCheck = 0
// a check has answered, or was answering, about rows a Fetch has since replaced: entering
// query mode checks the query again, rather than show its answer for the rows before (GH-2142)
let recheck = false

// Validate query syntax using DuckDB EXPLAIN
async function validateQuerySyntax() {
  const check = ++currentCheck
  // the statement of the check before, which tells nothing now: DuckDB stops it rather than run it on
  cancelAll(checking)
  recheck = false
  // the text checked, as validated, which can be edited while DuckDB starts or the table loads
  const sql = query.value
  const rows = props.data
  const current = () => check === currentCheck && rows === props.data
  const answer = (message: string | null) => {
    if (current()) {
      syntaxError.value = message
      syntaxNote.value = extensionNote(message, t)
    }
  }
  syntaxError.value = null
  syntaxNote.value = null
  // the spinner of a check left behind, which no longer stops it
  isValidating.value = false

  // Skip validation for empty queries
  if (!sql.trim()) {
    return
  }

  // Basic validation first (fast)
  const validation = validateQuery(sql)
  if (!validation.valid) {
    syntaxError.value = valText(validation.errorKey, validation.params)
    return
  }
  // the one statement the text holds, without a `;` or comment after it, which the schema's
  // subquery below could not close; the run runs the same
  const statement = validation.statement!

  // Initialize DuckDB if needed (for EXPLAIN)
  await initDuckDB()
  // gone while DuckDB started: the check would load a table into a database being closed
  if (!current())
    return
  if (!db || !conn) {
    // Can't validate syntax without DuckDB, but don't show error
    return
  }

  isValidating.value = true

  try {
    // Use EXPLAIN to validate query syntax without executing
    // We need to have the data table ready for proper validation
    if (rows.length > 0) {
      // the table a run may be loading already; a load that fails is told by the run
      try {
        await loadTable(rows)
      }
      catch {
        return
      }
      if (!current())
        return
    }

    // Try to explain the query - this validates syntax. On a connection of its own, which a newer check cancels
    if (!await sendOn(`EXPLAIN ${statement}`, () => !current(), checking) || !current())
      return

    // The statement as a subquery, with no row fetched: the statement, not the text, as a `;` or a
    // `--` comment after it would leave the subquery unclosed. Whatever columns it returns, the
    // table shows them
    if (!await sendOn(`SELECT * FROM (${statement}) LIMIT 0`, () => !current(), checking))
      return

    // If we get here, the syntax is valid
    answer(null)
  }
  catch (err: any) {
    // Extract meaningful error message
    const message = err.message || t('query.syntaxError')
    answer(message)
  }
  finally {
    if (check === currentCheck)
      isValidating.value = false
  }
}

// Debounced validation
let validationTimeout: NodeJS.Timeout | null = null
function debouncedValidation() {
  if (validationTimeout) {
    clearTimeout(validationTimeout)
  }
  validationTimeout = setTimeout(() => {
    validateQuerySyntax()
  }, 500) // Wait 500ms after user stops typing
}

// Watch query changes for real-time validation
watch(query, () => {
  debouncedValidation()
})

// The run the panel waits for. Leaving query mode moves it on, and a run that is no longer it
// changes nothing: no result handed on, no error, no spinner stopped under a newer run
let currentRun = 0

// Leave the run under way: it hands on no result, and tells no error, when it answers, and DuckDB
// cancels its query rather than run it to an end nobody waits for
function leaveRun() {
  currentRun++
  cancelAll(sending)
}

// A run that failed: its error, over the fetched rows rather than the rows of the query before it,
// which would read as its own (GH-2138)
function fail(message: string, note: string | null = null) {
  error.value = message
  errorNote.value = note
  if (queryResults.value) {
    queryResults.value = null
    emit('dataTransformed', props.data)
  }
}

// Execute query
async function executeQuery() {
  // the rows the query runs on, which a Fetch can replace before it answers
  const rows = props.data
  // the query as it was validated, which can be edited while DuckDB starts or the table loads
  const sql = query.value
  error.value = null
  errorNote.value = null
  warning.value = null
  columnValidationMessage.value = null

  // Validate query
  const validation = validateQuery(sql)
  if (!validation.valid) {
    fail(valText(validation.errorKey, validation.params))
    return
  }

  if (validation.warningKey) {
    warning.value = valText(validation.warningKey, validation.params)
  }
  // the one statement the text holds, as the check checked it: nothing after it reaches DuckDB
  const statement = validation.statement!

  // running from here, so Run Query cannot start a second run while DuckDB starts or the table loads
  const run = ++currentRun
  isExecuting.value = true

  try {
    // Initialize DuckDB if needed
    await initDuckDB({ again: true })
    if (run !== currentRun)
      return
    if (!db || !conn) {
      fail(t('query.initFailed', { error: startError }))
      return
    }

    if (rows.length === 0) {
      fail(t('query.noData'))
      return
    }

    try {
      await loadTable(rows, { again: true })
    }
    catch (err: any) {
      if (run === currentRun) {
        console.error('Failed to load data into DuckDB:', err)
        fail(t('query.loadFailed', { error: err.message || t('query.unknownError') }))
      }
      return
    }
    // left while the table loaded: its query would only keep DuckDB from a newer one
    if (run !== currentRun)
      return

    const batches = await sendOn(statement, () => run !== currentRun, sending)

    // left by Cancel, or by a Fetch whose newer rows the result would replace
    if (!batches || run !== currentRun)
      return

    // each value made plain by its column's type, as the REST API would answer it, where Arrow's own
    // toJSON() left BigInts, milliseconds since the epoch and its own nested rows (GH-2068, GH-2071).
    // Typed as values, as the panel has always handed its rows on, whatever columns they carry
    const resultArray = batches.flatMap((batch: RecordBatch) => plainRows(batch)) as unknown as Value[]

    // The columns the result lacks, or adds, against the rows queried, told as a note: the table
    // shows any columns (GH-2074), and wide, interpolated and summarized rows lack columns that long
    // station rows carry, which no query on them could make up
    if (resultArray.length > 0) {
      const columnValidation = validateColumns(Object.keys(resultArray[0]!), props.expectedColumns)
      if (columnValidation.messageKey)
        columnValidationMessage.value = valText(columnValidation.messageKey, columnValidation.params)
    }

    queryResults.value = resultArray
    emit('dataTransformed', resultArray)
  }
  catch (err: any) {
    if (run === currentRun) {
      console.error('Query execution error:', err)
      fail(t('query.queryFailed', { error: err.message }), extensionNote(String(err?.message ?? ''), t))
    }
  }
  finally {
    // a newer run's spinner is its own
    if (run === currentRun)
      isExecuting.value = false
  }
}

// Load example query
function loadExample(exampleQuery: string) {
  query.value = exampleQuery
}

// Toggle query mode
function enableQueryMode() {
  isQueryMode.value = true
  if (recheck)
    validateQuerySyntax()
}

function disableQueryMode() {
  leaveRun()
  isExecuting.value = false
  isQueryMode.value = false
  queryResults.value = null
  error.value = null
  errorNote.value = null
  warning.value = null
  columnValidationMessage.value = null
  emit('dataTransformed', props.data) // Reset to original data
}

// Watch for data changes - reset query mode. The rows are replaced, never changed in place, so the
// array itself is what is watched: a deep watch read every field of every row at each answer, about
// 0.2 s of the main thread at 1.1 million rows (GH-2958)
watch(() => props.data, () => {
  // the table no longer holds the panel's rows: a load of them under way stops before its next
  // batch, and the next run or check loads the rows now held
  tableLoad = null
  // a query edited since the panel opened, whose check has answered about the rows before or is
  // still due: entering query mode checks it against the rows now held, and a check still due is
  // not run for the panel the Fetch has closed. The timer is left set once it has fired, when
  // clearing it does nothing
  if (validationTimeout || currentCheck > 0)
    recheck = true
  if (validationTimeout)
    clearTimeout(validationTimeout)
  if (isQueryMode.value) {
    disableQueryMode()
  }
})

// Cleanup on unmount
onUnmounted(async () => {
  // the delayed syntax check would start a database that nothing ends
  if (validationTimeout)
    clearTimeout(validationTimeout)
  // a run or check under way loads no table into the database being closed, nor queries it, and a
  // run's query is cancelled, as leaving the run any other way cancels it
  leaveRun()
  currentCheck++
  cancelAll(checking)
  // and a table load under way stops before its next batch
  tableLoad = null
  // a start under way ends before the database it makes can be
  await started
  // the database is ended even when its connection fails to close
  await conn?.close().catch((err: unknown) => console.error('Failed to close DuckDB connection:', err))
  conn = null
  await db?.terminate().catch((err: unknown) => console.error('Failed to terminate DuckDB:', err))
  db = null
})
</script>

<template>
  <div class="w-full">
    <div v-if="!isQueryMode" class="mb-4">
      <UButton
        :label="t('query.enable')"
        icon="i-ph-database"
        color="neutral"
        variant="soft"
        size="sm"
        block
        @click="enableQueryMode"
      />
    </div>

    <UCard v-else class="mb-4">
      <template #header>
        <div class="flex items-center justify-between">
          <h3 class="text-lg font-bold">
            {{ t('query.title') }}
          </h3>
          <div class="flex gap-2">
            <UButton
              :label="t('query.run')"
              icon="i-ph-play"
              color="primary"
              size="sm"
              :disabled="isExecuting || !query.trim() || !!syntaxError"
              :loading="isExecuting"
              @click="executeQuery"
            />
            <UButton
              :label="t('query.cancel')"
              icon="i-ph-x"
              color="neutral"
              variant="ghost"
              size="sm"
              @click="disableQueryMode"
            />
          </div>
        </div>
      </template>

      <div class="space-y-4">
        <!-- Query Editor -->
        <div class="space-y-2">
          <div class="relative">
            <UTextarea
              v-model="query"
              :rows="6"
              :placeholder="t('query.placeholder')"
              class="font-mono text-sm w-full"
              :class="syntaxError ? 'border-red-500 dark:border-red-400' : ''"
            />
            <div v-if="isValidating" class="absolute top-2 right-2">
              <UIcon name="i-ph-arrows-clockwise" class="animate-spin text-gray-500 dark:text-gray-400" />
            </div>
          </div>

          <!-- Syntax validation feedback -->
          <UAlert
            v-if="syntaxError"
            color="error"
            variant="soft"
            icon="i-ph-warning"
            :title="t('query.syntaxError')"
          >
            <template #description>
              <p>{{ syntaxError }}</p>
              <p v-if="syntaxNote" class="mt-2" data-testid="query-syntax-note">
                {{ syntaxNote }}
              </p>
            </template>
          </UAlert>

          <div class="text-xs text-gray-500 dark:text-gray-400">
            <i18n-t keypath="query.hint" tag="span">
              <template #table>
                <code class="px-1 py-0.5 bg-gray-100 dark:bg-gray-800 rounded">data</code>
              </template>
            </i18n-t>
            <div class="text-gray-500 dark:text-gray-400">
              <i18n-t keypath="query.availableColumns" tag="span">
                <template #columns>
                  <code class="px-1 py-0.5 bg-gray-100 dark:bg-gray-800 rounded">{{ expectedColumns.join(', ') }}</code>
                </template>
              </i18n-t>
            </div>
          </div>
        </div>

        <!-- DuckDB-wasm hands these types over as others, which the query panel does not undo (GH-2102, GH-2134) -->
        <p class="text-xs text-gray-500 dark:text-gray-400">
          {{ t('validation.misreadTypes') }}
        </p>

        <!-- Example Queries -->
        <details class="text-sm">
          <summary class="cursor-pointer font-medium text-gray-700 dark:text-gray-300 hover:text-gray-900 dark:hover:text-gray-100">
            {{ t('query.examples') }}
          </summary>
          <div class="mt-2 flex flex-wrap gap-2">
            <UButton
              v-for="example in exampleQueries"
              :key="example.labelKey"
              :label="t(example.labelKey)"
              size="xs"
              color="neutral"
              variant="soft"
              @click="loadExample(example.query)"
            />
          </div>
        </details>

        <!-- Error Message -->
        <UAlert
          v-if="error"
          icon="i-ph-warning"
          color="error"
          variant="soft"
          :title="error"
          :description="errorNote ?? undefined"
          :close-button="{ icon: 'i-ph-x', color: 'neutral', variant: 'link' }"
          @close="error = null"
        />

        <!-- Warning Message -->
        <UAlert
          v-if="warning"
          icon="i-ph-warning-circle"
          color="warning"
          variant="soft"
          :title="warning"
          :close-button="{ icon: 'i-ph-x', color: 'neutral', variant: 'link' }"
          @close="warning = null"
        />

        <!-- Column Validation Message -->
        <UAlert
          v-if="columnValidationMessage"
          icon="i-ph-info"
          color="info"
          variant="soft"
          :title="columnValidationMessage"
          :close-button="{ icon: 'i-ph-x', color: 'neutral', variant: 'link' }"
          @close="columnValidationMessage = null"
        />

        <!-- Results Info -->
        <div v-if="queryResults" class="text-sm font-medium text-green-700 dark:text-green-400">
          ✓ {{ t('query.success', { count: queryResults.length }) }}
        </div>
      </div>
    </UCard>
  </div>
</template>
