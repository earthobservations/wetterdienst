import type { Station, ValuesResponse } from '#shared/types/api'
import type { ProviderTerms } from '~/utils/provider-credit'
import type { QueryCatalog } from '~/utils/query-catalog'
import type { QueryResult } from '~/utils/query-engine'
import type { Analysis, LocalCondition, SentCondition, StationLists, ValuesRequest } from '~/utils/query-planner'
import type { Node } from '~/utils/query-sql'
import type { RequestError } from '~/utils/request-error'
import { API_FETCH } from '~/utils/api-answer'
import { downloadBlob } from '~/utils/chart-image'
import { processingNote } from '~/utils/processing-note'
import { creditLines, termsOfProvider } from '~/utils/provider-credit'
import { networkKey, STATIONS_COLUMNS, VALUES_COLUMNS } from '~/utils/query-catalog'
import { browserBackend, QueryEngine } from '~/utils/query-engine'
import { EXPORT_FILE } from '~/utils/query-hardening'
import { analyse, networksNamed, QueryRefused, refuseTablesByName, resolve, tablesNamed } from '~/utils/query-planner'
import { readSql, UnreadableQuery } from '~/utils/query-sql'
import { stationsColumns, valuesColumns } from '~/utils/query-tables'
import { validateQuery } from '~/utils/query-validator'
import { backendFailure, failureOfError } from '~/utils/request-error'

// From the text of a query to its result (GH-4554), in the steps the page shows as its plan:
//
//   1. the query is read here (`utils/query-sql.ts`) and DuckDB reads all of it, on empty tables (`EXPLAIN`), so that its errors come before
//      anything is asked of the server; the planner reads from the first which tables the query names;
//   2. the station list of each network a condition needs (or the query reads as `stations`) is read, once for the visit;
//   3. the planner turns the conditions that can be sent into one `GET /api/values` for each values table, which is shown, with
//      what it comes to, before anything is asked for;
//   4. the values are asked for, loaded as tables and the whole query runs on them in DuckDB.
//
// The server is sent the requests of step 2 and 3, nothing else: no SQL, and never more than the plan names.

export type Phase = 'idle' | 'starting' | 'planning' | 'stations' | 'fetching' | 'loading' | 'running'

/** Why a run did not give a result, as data: the page words it in the language it is in when it shows it */
export type Failure
  = | { kind: 'refused', refusal: QueryRefused }
    | { kind: 'invalid', key: string, params?: Record<string, string> }
    | { kind: 'parse', message: string }
    | { kind: 'start', message: string }
    | { kind: 'request', table: string, error: RequestError }
    | { kind: 'run', message: string }

/** One request of the plan, ready to be shown */
export interface PlannedRequest {
  table: string
  /** The address as the page asks for it */
  url: string
  stations: number
  /** Null where the dataset's parameters are all asked for */
  parameters: number | null
  parameterCount: number
  window: { start: string, end: string } | null
  rows: number | null
  unknownRecords: number
}

export interface Plan {
  /** The station lists read: the network and how many stations the list holds */
  lists: { network: string, datasets: string[], count: number }[]
  requests: PlannedRequest[]
  sent: SentCondition[]
  local: LocalCondition[]
  warnings: { code: string, params: Record<string, string | number> }[]
  /** Whether the query names any table of the providers */
  tables: number
}

export interface Answered extends QueryResult {
  fetchMs: number
  runMs: number
}

/** DuckDB could not be started: told as that, not as a query that failed */
class EngineStartError extends Error {}

const ACTIVE: Phase[] = ['starting', 'planning', 'stations', 'fetching', 'loading', 'running']

export function useQueryRunner(catalog: Ref<QueryCatalog>, ensureCoverage: (key: string) => Promise<void>, ensureStations: (key: string, datasets: readonly string[]) => Promise<Station[]>) {
  const { t } = useI18n()
  const limits = useServerLimits()
  const { data: providers } = useProviders()
  const creditLine = useCreditLine()

  const phase = ref<Phase>('idle')
  /** What the phase is about, for its sentence */
  const detail = ref<Record<string, string | number>>({})
  const plan = shallowRef<Plan | null>(null)
  const result = shallowRef<Answered | null>(null)
  const failure = shallowRef<Failure | null>(null)
  /** The providers whose data the last run read, with the terms their answers gave (null where the answer was the station list's, whose terms are the list of providers') */
  const credits = shallowRef<{ provider: string, terms: ProviderTerms | null }[]>([])
  /** What the servers said about the answers (their warnings) */
  const answerWarnings = shallowRef<string[]>([])
  const busy = computed(() => ACTIVE.includes(phase.value))

  let engine: Promise<QueryEngine> | null = null
  let started: QueryEngine | null = null
  let controller: AbortController | null = null
  let generation = 0

  function ensureEngine(): Promise<QueryEngine> {
    engine ??= browserBackend().then(backend => QueryEngine.start(backend)).then((value) => {
      started = value
      return value
    })
    // a failed start is tried again by the next run
    engine.catch(() => {
      engine = null
    })
    return engine
  }

  /** Runs a query, or only plans it (`execute: false`): the plan is shown and nothing of the values is asked for */
  async function run(text: string, execute = true) {
    controller?.abort()
    const mine = ++generation
    const own = new AbortController()
    controller = own
    const current = () => mine === generation
    plan.value = null
    failure.value = null
    if (execute) {
      result.value = null
      credits.value = []
      answerWarnings.value = []
    }

    const validation = validateQuery(text)
    if (!validation.valid) {
      failure.value = { kind: 'invalid', key: validation.errorKey ?? 'validation.queryEmpty', params: validation.params }
      phase.value = 'idle'
      return
    }
    const statement = validation.statement!

    try {
      phase.value = 'starting'
      let database: QueryEngine
      try {
        database = await ensureEngine()
      }
      catch (error) {
        throw new EngineStartError(error instanceof Error ? error.message : String(error))
      }
      if (!current())
        return

      phase.value = 'planning'
      // the query is read here, then DuckDB reads all of it, on empty tables, before anything is asked of the server
      let tree: Node
      try {
        tree = readSql(statement)
      }
      catch (error) {
        if (!(error instanceof UnreadableQuery))
          throw error
        // a bracket or a quote that is never closed: DuckDB says so in its own words
        let message = error.message
        try {
          await database.check(statement, [])
        }
        catch (reason) {
          message = reason instanceof Error ? reason.message : String(reason)
        }
        // a run that was left or replaced while DuckDB answered tells nothing
        if (!current())
          return
        failure.value = { kind: 'parse', message }
        phase.value = 'idle'
        return
      }
      refuseTablesByName(tree)
      const named = tablesNamed(tree)
      // a name that has fewer than three parts is the planner's to refuse, with the way to write it
      if (named.every(parts => parts.length === 3)) {
        try {
          await database.check(statement, named.map(([provider, network, table]) => ({
            provider: provider!,
            network: network!,
            table: table!,
            columns: table!.toLowerCase() === 'stations' ? STATIONS_COLUMNS : VALUES_COLUMNS,
          })))
        }
        catch (error) {
          if (!current())
            return
          failure.value = { kind: 'parse', message: error instanceof Error ? error.message : String(error) }
          phase.value = 'idle'
          return
        }
      }
      if (!current())
        return
      await Promise.all(networksNamed(tree).filter(key => catalog.value[key]).map(key => ensureCoverage(key)))
      if (!current())
        return
      const analysis = analyse(tree, catalog.value)
      // what is known of the plan is shown even where the rest is refused
      plan.value = planOf(analysis, [], null, [])

      phase.value = 'stations'
      const lists: StationLists = {}
      const stationRows = new Map<string, Station[]>()
      for (const key of analysis.needsList) {
        detail.value = { network: key }
        const rows = await ensureStations(key, analysis.stationDatasets[key] ?? [])
        if (!current())
          return
        stationRows.set(key, rows)
        lists[key] = rows
      }
      const resolved = resolve(analysis, catalog.value, lists, { limits: limits.value })
      plan.value = planOf(analysis, resolved.requests, resolved.warnings, lists, analysis.stationDatasets)
      if (!execute) {
        phase.value = 'idle'
        return
      }

      // the values, one request for each table
      phase.value = 'fetching'
      const fetchStart = performance.now()
      const answers: { request: ValuesRequest, answer: ValuesResponse }[] = []
      const notes: string[] = []
      for (const [index, request] of resolved.requests.entries()) {
        detail.value = { table: request.table.name, done: index + 1, total: resolved.requests.length }
        try {
          answers.push({ request, answer: await $fetch<ValuesResponse>('/api/values', { query: request.query, signal: own.signal, ...API_FETCH }) })
        }
        catch (error) {
          if (!current() || own.signal.aborted)
            return
          failure.value = { kind: 'request', table: request.table.name, error: failureOfRequest(error) }
          phase.value = 'idle'
          return
        }
        if (!current())
          return
      }
      const fetchMs = performance.now() - fetchStart

      phase.value = 'loading'
      await database.clear()
      for (const ref of analysis.tables) {
        if (ref.kind === 'stations') {
          const rows = stationRows.get(networkKey(ref.provider, ref.network)) ?? []
          detail.value = { rows: rows.length }
          await database.load({ provider: ref.provider, network: ref.network, table: 'stations', columns: STATIONS_COLUMNS, data: stationsColumns(rows) })
        }
        else {
          const rows = answers.filter(entry => entry.request.table.name === ref.name).flatMap(entry => entry.answer.values)
          detail.value = { rows: rows.length }
          await database.load({ provider: ref.provider, network: ref.network, table: ref.dataset!, columns: VALUES_COLUMNS, data: valuesColumns(rows) })
        }
        if (!current())
          return
      }
      for (const { answer } of answers) {
        for (const warning of (answer.metadata as { warnings?: { message?: string }[] } | undefined)?.warnings ?? []) {
          if (warning.message)
            notes.push(warning.message)
        }
      }

      phase.value = 'running'
      const runStart = performance.now()
      const answered = await database.run(statement, own.signal)
      if (!current())
        return
      result.value = { ...answered, fetchMs, runMs: performance.now() - runStart }
      credits.value = creditsOf(analysis, answers)
      answerWarnings.value = [...new Set(notes)]
      phase.value = 'idle'
    }
    catch (error) {
      if (!current())
        return
      phase.value = 'idle'
      if (error instanceof QueryRefused)
        failure.value = { kind: 'refused', refusal: error }
      else if (error instanceof EngineStartError)
        failure.value = { kind: 'start', message: error.message }
      else if (own.signal.aborted)
        failure.value = null
      else if (error instanceof Error && error.name !== 'AbortError')
        failure.value = { kind: 'run', message: error.message }
    }
  }

  /** Leaves the run under way: nothing it was still to do changes the page */
  function cancel() {
    generation++
    controller?.abort()
    phase.value = 'idle'
  }

  /** The last result as a CSV file, with the credit of its data as comment lines before the header */
  async function exportCsv() {
    if (!started || !result.value)
      return
    const lines = credits.value.flatMap(({ provider, terms }) => {
      const known = terms ?? termsOfProvider(providers.value?.providers, provider)
      return creditLines(known ? { ...known, attribution: creditLine(known.attribution) } : null, (name, url) => t('credit.licence', { name, url }), '', provider)
    })
    downloadBlob(await started.exportCsv([...lines, processingNote(t)]), EXPORT_FILE)
  }

  onBeforeUnmount(() => {
    cancel()
    started?.close().catch(() => {})
  })

  return { phase, detail, plan, result, failure, credits, answerWarnings, busy, run, cancel, exportCsv }
}

/** Why a request failed: the REST API's own words where it answered (its refusal of a request over a limit says by how much), else what the browser says */
function failureOfRequest(error: unknown): RequestError {
  const response = (error as { response?: Response } | null)?.response
  return response ? backendFailure(response.status, response.statusText, (error as { data?: unknown }).data) : failureOfError(error)
}

function planOf(analysis: Analysis, requests: ValuesRequest[], warnings: Plan['warnings'] | null, lists: StationLists | never[], datasets: Record<string, string[]> = {}): Plan {
  return {
    lists: Array.isArray(lists) ? [] : Object.entries(lists).map(([network, rows]) => ({ network, datasets: datasets[network] ?? [], count: rows.length })),
    requests: requests.map(request => ({
      table: request.table.name,
      // as it is read: a slash and a comma stand for themselves in the text (the request itself is made from the query's members)
      url: `/api/values?${new URLSearchParams(Object.entries(request.query).map(([key, value]) => [key, String(value)]))}`.replace(/%2F/g, '/').replace(/%2C/g, ','),
      stations: request.stations.length,
      parameters: request.parameters?.length ?? null,
      parameterCount: request.parameterCount,
      window: request.window,
      rows: request.rows,
      unknownRecords: request.unknownRecords,
    })),
    sent: analysis.sent,
    local: analysis.local,
    warnings: warnings ?? [],
    tables: analysis.tables.length,
  }
}

function creditsOf(analysis: Analysis, answers: { request: ValuesRequest, answer: ValuesResponse }[]): { provider: string, terms: ProviderTerms | null }[] {
  return [...new Set(analysis.tables.map(table => table.provider))].map((provider) => {
    const answered = answers.find(entry => entry.request.table.provider === provider)
    const terms = (answered?.answer.metadata as { provider?: ProviderTerms } | undefined)?.provider
    return { provider, terms: terms ? { attribution: terms.attribution ?? null, license: terms.license ?? null } : null }
  })
}
