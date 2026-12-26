import type { ResponseWarning, Station, ValuesResponse } from '#shared/types/api'
import type { ProviderTerms } from '~/utils/provider-credit'
import type { QueryCatalog, QueryColumn, QueryDataset } from '~/utils/query-catalog'
import type { ColumnSummary, QueryResult } from '~/utils/query-engine'
import type { Rewritten } from '~/utils/query-names'
import type { Analysis, LocalCondition, SentCondition, StationLists, ValuesRequest } from '~/utils/query-planner'
import type { Node } from '~/utils/query-sql'
import type { RequestError } from '~/utils/request-error'
import { ProvidersUnavailableError } from '~/composables/useQueryCatalog'
import { API_FETCH } from '~/utils/api-answer'
import { downloadBlob } from '~/utils/chart-image'
import { processingNote } from '~/utils/processing-note'
import { creditLines, termsOfProvider } from '~/utils/provider-credit'
import { networkKey, STATIONS_COLUMNS, VALUES_COLUMNS, wideColumns } from '~/utils/query-catalog'
import { browserBackend, QueryEngine } from '~/utils/query-engine'
import { EXPORT_FILE } from '~/utils/query-hardening'
import { networksOf, refuseQueryStatements, rewriteNames, unmapNames } from '~/utils/query-names'
import { analyse, QueryRefused, refuseTablesByName, resolve, vetNames } from '~/utils/query-planner'
import { readSql, UnreadableQuery } from '~/utils/query-sql'
import { stationsColumns, valuesColumns, wideRows } from '~/utils/query-tables'
import { validateQuery } from '~/utils/query-validator'
import { failureOfRead, isRequestFailure } from '~/utils/request-error'
import { sumsUp } from '~/utils/value-details'

// From the text of a query to its result (GH-4554), in the steps the page shows as its plan:
//
//   1. the query is read here (`utils/query-sql.ts`), the coverage of the networks it names is read, the names of its tables
//      (`wetterdienst.dwd.observation.daily.climate_summary`) are written as the names DuckDB holds them under (`utils/query-names.ts`),
//      and DuckDB reads all of it, on empty tables (`EXPLAIN`), so that its errors come before any station or value is asked of the
//      server, in the names the query wrote; the planner reads from the rewritten query which tables it names;
//   2. the station list of each network a condition needs (or the query reads as `stations`) is read, once for the visit;
//   3. the planner turns the conditions that can be sent into one `GET /api/values` for each values table, which is shown, with
//      what it comes to, before anything is asked for;
//   4. the values are asked for, loaded as tables and the whole query runs on them in DuckDB.
//
// The server is sent the requests of step 2 and 3, nothing else: no SQL, and never more than the plan names.

export type Phase = 'idle' | 'starting' | 'providers' | 'planning' | 'stations' | 'fetching' | 'loading' | 'running'

/** Why a run did not give a result, as data: the page words it in the language it is in when it shows it */
export type Failure
  = | { kind: 'refused', refusal: QueryRefused }
    | { kind: 'invalid', key: string, params?: Record<string, string> }
    | { kind: 'parse', message: string }
    | { kind: 'start', message: string }
    | { kind: 'providers', message: string }
    | { kind: 'request', table: string, error: RequestError }
    | { kind: 'read', error: RequestError }
    | { kind: 'run', message: string }

/** One request of the plan, ready to be shown */
export interface PlannedRequest {
  table: string
  /** A dataset's table is wide (a column for each parameter) or long (a row for each value) */
  shape: 'wide' | 'long'
  /** The parameters that are asked for */
  fetched: string[]
  /** An upper bound of the rows of the table those values make */
  tableRows: number | null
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

/** A warning of an answer and the names of the stations of its network, as far as the run read them */
export interface AnswerWarning {
  warning: ResponseWarning
  names: ReadonlyMap<string, string | null | undefined>
  /** The answer's request had no period */
  unwindowed: boolean
}

export interface Answered extends QueryResult {
  fetchMs: number
  runMs: number
}

/** DuckDB could not be started: told as that, not as a query that failed */
class EngineStartError extends Error {}

/**
 * A read of what the query is planned from (the coverage of a network it names, the list of its stations) failed (GH-4964): told by the backend's own words, as the
 * values' reads of a run are, and never as a query that DuckDB could not run, which would give the raw message of the request
 */
class CatalogueReadError extends Error {
  constructor(readonly failure: RequestError) {
    super('The catalogue could not be read')
  }
}

/** The result of a read of the catalogue, or its failure as a {@link CatalogueReadError} where it is a request's */
async function catalogueRead<T>(read: Promise<T>): Promise<T> {
  try {
    return await read
  }
  catch (error) {
    throw isRequestFailure(error) ? new CatalogueReadError(failureOfRead(error)) : error
  }
}

const ACTIVE: Phase[] = ['starting', 'providers', 'planning', 'stations', 'fetching', 'loading', 'running']

/** The rows of a result the chart reads at a time: a run that begins meanwhile waits for this many */
const CHART_CHUNK = 100_000

export function useQueryRunner(catalog: Ref<QueryCatalog>, ensureProviders: () => Promise<void>, ensureCoverage: (key: string) => Promise<void>, ensureStations: (key: string, datasets: readonly string[]) => Promise<Station[]>) {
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
  /** What the servers said about the answers (their warnings), with the names of the stations each answer was asked for */
  const answerWarnings = shallowRef<AnswerWarning[]>([])
  /** The units of the parameters of the wide tables the last run read, by name (a name two datasets have in two units is left out): for the chart's axes */
  const units = shallowRef<Record<string, string>>({})
  /** The names of the parameters of those tables that are a sum over their interval (a name two datasets disagree on is left out): what makes a chart bars */
  const sums = shallowRef<string[]>([])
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

    /** The query as it was rewritten, which is what DuckDB reads and what its errors are turned back from */
    let rewritten: Rewritten | null = null
    let sql = statement
    try {
      phase.value = 'starting'
      // the list of providers is waited for as DuckDB is: the query is read against its networks, and a run that does not wait refuses
      // a provider that is only not there yet (GH-4721)
      const providersRead = ensureProviders()
      providersRead.catch(() => {})
      let database: QueryEngine
      try {
        database = await ensureEngine()
      }
      catch (error) {
        throw new EngineStartError(error instanceof Error ? error.message : String(error))
      }
      // DuckDB is up: what is still waited for is the list, which the page says (a run that was cancelled or replaced meanwhile says nothing)
      if (!current())
        return
      try {
        phase.value = 'providers'
        await providersRead
      }
      catch (error) {
        throw error instanceof ProvidersUnavailableError ? error : new ProvidersUnavailableError(error instanceof Error ? error.message : String(error))
      }
      if (!current())
        return

      phase.value = 'planning'
      // the query is read here and its names vetted, the coverage of what it names read, its names rewritten, and then DuckDB reads all
      // of it, on empty tables, before anything is asked of the server for a station or a value
      // (TABLE t), (SUMMARIZE t) and the like are no scope of the reader's: refused before it reads, whatever else it would make of them
      try {
        refuseQueryStatements(statement)
      }
      catch (error) {
        // a text that cannot be read (a quote never closed) is told by DuckDB below
        if (!(error instanceof UnreadableQuery))
          throw error
      }
      let written: Node
      try {
        written = readSql(statement)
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
      vetNames(written)
      refuseTablesByName(written)
      await catalogueRead(Promise.all(networksOf(statement, catalog.value).map(key => ensureCoverage(key))))
      if (!current())
        return
      rewritten = rewriteNames(statement, catalog.value)
      sql = rewritten.sql
      const tree = readSql(sql)
      try {
        await database.check(sql, rewritten.tables.map(table => ({
          provider: table.provider,
          network: table.network,
          table: table.table,
          columns: columnsOf(table.kind, table.shape, catalog.value[networkKey(table.provider, table.network)]?.datasets?.find(entry => entry.key === table.dataset)),
        })))
      }
      catch (error) {
        if (!current())
          return
        failure.value = { kind: 'parse', message: unmapNames(error instanceof Error ? error.message : String(error), rewritten) }
        phase.value = 'idle'
        return
      }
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
        const rows = await catalogueRead(ensureStations(key, analysis.stationDatasets[key] ?? []))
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
      const notes: AnswerWarning[] = []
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
          await database.load({ provider: ref.provider, network: ref.network, table: ref.table, columns: STATIONS_COLUMNS, data: stationsColumns(rows) })
        }
        else {
          const rows = answers.filter(entry => entry.request.table.name === ref.name).flatMap(entry => entry.answer.values)
          const dataset = catalog.value[networkKey(ref.provider, ref.network)]!.datasets!.find(entry => entry.key === ref.dataset)!
          // a wide table is the long rows laid out by station and time, a column for each parameter of the dataset
          const wide = ref.shape === 'wide'
          const data = wide ? wideRows(rows, dataset.parameters.map(parameter => parameter.name)) : valuesColumns(rows)
          detail.value = { rows: data.station_id?.length ?? 0 }
          await database.load({ provider: ref.provider, network: ref.network, table: ref.table, columns: wide ? wideColumns(dataset) : VALUES_COLUMNS, data })
        }
        if (!current())
          return
      }
      for (const { request, answer } of answers) {
        const rows = stationRows.get(networkKey(request.table.provider, request.table.network)) ?? []
        const names = new Map(rows.map(station => [station.station_id, station.name]))
        for (const warning of (answer.metadata as { warnings?: ResponseWarning[] } | undefined)?.warnings ?? [])
          notes.push({ warning, names, unwindowed: !request.window })
      }

      phase.value = 'running'
      const runStart = performance.now()
      const answered = await database.run(sql, own.signal)
      if (!current())
        return
      result.value = { ...answered, fetchMs, runMs: performance.now() - runStart }
      credits.value = creditsOf(analysis, answers)
      units.value = unitsOf(analysis, catalog.value)
      sums.value = sumsOf(analysis, catalog.value)
      answerWarnings.value = notes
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
      else if (error instanceof ProvidersUnavailableError)
        failure.value = { kind: 'providers', message: error.message }
      else if (error instanceof CatalogueReadError)
        failure.value = { kind: 'read', error: error.failure }
      else if (own.signal.aborted)
        failure.value = null
      else if (error instanceof Error && error.name !== 'AbortError')
        failure.value = { kind: 'run', message: rewritten ? unmapNames(error.message, rewritten) : error.message }
    }
  }

  /**
   * The first `limit` rows of the last result, more than the table shows, for the chart: read from the result DuckDB holds, nothing is
   * fetched. They are read in chunks, each asked for after the one before has come, so that a run or a cancel that comes meanwhile waits for
   * one chunk and not for them all; and a run that begins, or a result that is no longer the page's, ends the reading (null).
   */
  async function chartRows(limit: number): Promise<Record<string, unknown>[] | null> {
    const asked = result.value
    const mine = generation
    const stillMine = () => result.value === asked && generation === mine
    if (!started || !asked)
      return null
    const rows: Record<string, unknown>[] = []
    while (rows.length < limit) {
      const chunk = await started.rows(Math.min(CHART_CHUNK, limit - rows.length), undefined, rows.length)
      if (!stillMine())
        return null
      for (const row of chunk)
        rows.push(row)
      if (!chunk.length)
        break
    }
    return rows
  }

  /** DuckDB's SUMMARIZE of the last result: a row for each column. Asked for when the Columns view is opened, not at every run */
  async function summarize(): Promise<ColumnSummary[] | null> {
    const asked = result.value
    if (!started || !asked)
      return null
    const summary = await started.summarize()
    return result.value === asked ? summary : null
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
    // also one that is still starting, once it is up
    engine?.then(value => value.close()).catch(() => {})
  })

  return { phase, detail, plan, result, failure, credits, answerWarnings, units, sums, busy, run, cancel, exportCsv, chartRows, summarize }
}

/** The columns of the empty table DuckDB checks a query on */
function columnsOf(kind: 'stations' | 'values', shape: 'wide' | 'long' | undefined, dataset: QueryDataset | undefined): readonly QueryColumn[] {
  if (kind === 'stations')
    return STATIONS_COLUMNS
  return shape === 'long' || !dataset ? VALUES_COLUMNS : wideColumns(dataset)
}

/** Why a request failed: the REST API's own words where it answered (its refusal of a request over a limit says by how much), else that the request failed (GH-4981: not ofetch's or the browser's message) */
function failureOfRequest(error: unknown): RequestError {
  return failureOfRead(error)
}

function planOf(analysis: Analysis, requests: ValuesRequest[], warnings: Plan['warnings'] | null, lists: StationLists | never[], datasets: Record<string, string[]> = {}): Plan {
  return {
    lists: Array.isArray(lists) ? [] : Object.entries(lists).map(([network, rows]) => ({ network, datasets: datasets[network] ?? [], count: rows.length })),
    requests: requests.map(request => ({
      table: request.table.name,
      shape: request.table.shape ?? 'wide',
      fetched: request.fetched,
      tableRows: request.tableRows,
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

/** The unit of each parameter of the wide tables a run read: what a result column of that name is in, where nothing says otherwise */
function unitsOf(analysis: Analysis, catalog: QueryCatalog): Record<string, string> {
  const units: Record<string, string> = {}
  const clashes = new Set<string>()
  for (const ref of analysis.tables) {
    if (ref.kind !== 'values' || ref.shape !== 'wide')
      continue
    for (const parameter of catalog[networkKey(ref.provider, ref.network)]?.datasets?.find(entry => entry.key === ref.dataset)?.parameters ?? []) {
      const name = parameter.name.toLowerCase()
      if (name in units && units[name] !== parameter.unit)
        clashes.add(name)
      units[name] = parameter.unit
    }
  }
  for (const name of clashes)
    delete units[name]
  return Object.fromEntries(Object.entries(units).filter(([, unit]) => unit))
}

/**
 * The parameters of the wide tables a run read whose values are a sum over their interval (the coverage's `aggregation`: a rainfall, a
 * sunshine duration; `sumsUp` of the value details says which add up), by name in lower case. A name the datasets give two aggregations
 * is left out, as one with two units is. The chart draws such a column as bars, never by what the name looks like.
 */
export function sumsOf(analysis: Analysis, catalog: QueryCatalog): string[] {
  const seen = new Map<string, boolean>()
  const clashes = new Set<string>()
  for (const ref of analysis.tables) {
    if (ref.kind !== 'values' || ref.shape !== 'wide')
      continue
    for (const parameter of catalog[networkKey(ref.provider, ref.network)]?.datasets?.find(entry => entry.key === ref.dataset)?.parameters ?? []) {
      const name = parameter.name.toLowerCase()
      const sum = sumsUp(parameter.aggregation)
      if (seen.has(name) && seen.get(name) !== sum)
        clashes.add(name)
      seen.set(name, sum)
    }
  }
  return [...seen].filter(([name, sum]) => sum && !clashes.has(name)).map(([name]) => name)
}

function creditsOf(analysis: Analysis, answers: { request: ValuesRequest, answer: ValuesResponse }[]): { provider: string, terms: ProviderTerms | null }[] {
  return [...new Set(analysis.tables.map(table => table.provider))].map((provider) => {
    const answered = answers.find(entry => entry.request.table.provider === provider)
    const terms = (answered?.answer.metadata as { provider?: ProviderTerms } | undefined)?.provider
    return { provider, terms: terms ? { attribution: terms.attribution ?? null, license: terms.license ?? null } : null }
  })
}
