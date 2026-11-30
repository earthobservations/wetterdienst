import type { Table } from 'apache-arrow'
import type { QueryColumn } from './query-catalog'
import { columnOf, ipcOf } from './arrow-columns'
import { plainRows } from './arrow-rows'
import { quoteIdentifier } from './query-catalog'
import { EXPORT_FILE, HARDENING } from './query-hardening'

// The DuckDB of the Query page (GH-4554): started once, shut (`query-hardening.ts`), loaded with the rows the page fetched as tables
// named as the query names them (`<provider>.<network>.<table>`: a database is attached for each provider, in memory, with a schema
// for each network), and asked the reader's query, the first rows of which it hands back and all of which it can write as CSV.
//
// The engine knows DuckDB through a `Backend`, which is DuckDB-wasm in a worker in the browser (`browserBackend`) and its Node build
// in the tests, so that what it sends DuckDB is tested against the real thing.

/** What the engine asks of a DuckDB */
export interface Backend {
  /** Runs a statement and answers its table; a statement that has the `signal` aborted is cancelled in DuckDB */
  query: (sql: string, signal?: AbortSignal) => Promise<Table>
  /** Loads an Arrow table, as the bytes of its IPC stream, as `name` in DuckDB's default database */
  insert: (stream: Uint8Array, name: string) => Promise<void>
  /** The bytes of a file DuckDB wrote, which is then forgotten */
  take: (file: string) => Promise<Uint8Array>
  close: () => Promise<void>
}

/** A table the engine loads: its three-part name and its rows by column */
export interface LoadedTable {
  provider: string
  network: string
  table: string
  columns: readonly QueryColumn[]
  data: Record<string, (string | number | Date | null)[]>
}

export interface QueryResult {
  columns: string[]
  /** The first rows, as many as asked for */
  rows: Record<string, unknown>[]
  /** All the rows the query gave */
  total: number
}

/** The rows of a result the page shows: the rest are in the CSV */
export const SHOWN_ROWS = 1000

/**
 * The table the result of the last run is kept in, from which the first rows are shown and all of them exported: an ordinary one,
 * as each statement has a connection of its own (it can be cancelled) and a temporary table is its connection's alone
 */
const RESULT = '__wetterdienst_result'
const LOADING = '__wetterdienst_loading'

export class QueryEngine {
  private attached = new Set<string>()
  private loaded: string[] = []
  /** The calls take turns: they share the table a load goes through, the databases attached and the result, and a run is several of them */
  private tail: Promise<unknown> = Promise.resolve()

  private constructor(private backend: Backend) {}

  /** Shuts a database (`HARDENING`) and hands it over */
  static async start(backend: Backend): Promise<QueryEngine> {
    for (const statement of HARDENING)
      await backend.query(statement)
    return new QueryEngine(backend)
  }

  private enqueue<T>(job: () => Promise<T>): Promise<T> {
    const next = this.tail.then(job, job)
    this.tail = next.catch(() => {})
    return next
  }

  /**
   * Has DuckDB read the query, before anything is asked of the server: on empty tables of the columns the page will give them, which
   * binds the query and says what is wrong with it (a syntax error, a column that is not there, a function DuckDB does not have)
   * in DuckDB's own words. Throws that error.
   */
  check(statement: string, tables: Omit<LoadedTable, 'data'>[]): Promise<void> {
    return this.enqueue(async () => {
      for (const table of tables)
        await this.loadNow({ ...table, data: {} })
      try {
        await this.backend.query(`EXPLAIN ${statement}`)
      }
      finally {
        await this.clearNow()
      }
    })
  }

  /** Loads rows as the table of its three-part name, replacing what the name held */
  load(table: LoadedTable): Promise<void> {
    return this.enqueue(() => this.loadNow(table))
  }

  private async loadNow(table: LoadedTable): Promise<void> {
    const columns = Object.fromEntries(await Promise.all(table.columns.map(async column => [column.name, await columnOf(column.type, table.data[column.name] ?? [])] as const)))
    await this.backend.query(`DROP TABLE IF EXISTS ${LOADING}`)
    await this.backend.insert(await ipcOf(columns), LOADING)
    try {
      const catalog = quoteIdentifier(table.provider)
      const schema = `${catalog}.${quoteIdentifier(table.network)}`
      const name = `${schema}.${quoteIdentifier(table.table)}`
      if (!this.attached.has(catalog)) {
        await this.backend.query(`ATTACH ':memory:' AS ${catalog}`)
        this.attached.add(catalog)
      }
      await this.backend.query(`CREATE SCHEMA IF NOT EXISTS ${schema}`)
      const select = table.columns.map(column => column.type === 'TIMESTAMP' ? `CAST(${column.name} AS TIMESTAMP) AS ${column.name}` : column.name).join(', ')
      await this.backend.query(`CREATE OR REPLACE TABLE ${name} AS SELECT ${select} FROM ${LOADING}`)
      if (!this.loaded.includes(name))
        this.loaded.push(name)
    }
    finally {
      await this.backend.query(`DROP TABLE IF EXISTS ${LOADING}`)
    }
  }

  /** Forgets the tables of the run before */
  clear(): Promise<void> {
    return this.enqueue(() => this.clearNow())
  }

  private async clearNow(): Promise<void> {
    for (const name of this.loaded)
      await this.backend.query(`DROP TABLE IF EXISTS ${name}`)
    this.loaded = []
  }

  /**
   * Runs the query, keeps its rows and hands back the first `shown`. The query is the statement the validator passed (a SELECT or a
   * WITH, nothing after it).
   */
  run(statement: string, signal?: AbortSignal, shown = SHOWN_ROWS): Promise<QueryResult> {
    return this.enqueue(() => this.runNow(statement, signal, shown))
  }

  private async runNow(statement: string, signal: AbortSignal | undefined, shown: number): Promise<QueryResult> {
    await this.backend.query(`CREATE OR REPLACE TABLE ${RESULT} AS ${statement}`, signal)
    const count = await this.backend.query(`SELECT count(*) AS total FROM ${RESULT}`, signal)
    const first = await this.backend.query(`SELECT * FROM ${RESULT} LIMIT ${Math.max(0, Math.floor(shown))}`, signal)
    return {
      columns: first.schema.fields.map(field => field.name),
      rows: plainRows(first),
      total: Number(count.getChildAt(0)!.get(0)),
    }
  }

  /** The last result as CSV, `comments` (the credit) as `#` lines before its header, as the app's other files have them */
  exportCsv(comments: readonly string[] = []): Promise<Blob> {
    return this.enqueue(() => this.exportNow(comments))
  }

  private async exportNow(comments: readonly string[]): Promise<Blob> {
    await this.backend.query(`COPY ${RESULT} TO '${EXPORT_FILE}' (FORMAT CSV, HEADER)`)
    const bytes = await this.backend.take(EXPORT_FILE)
    const lines = comments.map(line => `# ${line.replace(/[\r\n]+/g, ' ')}\n`)
    return new Blob([...lines, bytes as BlobPart], { type: 'text/csv;charset=utf-8' })
  }

  async close(): Promise<void> {
    await this.backend.close()
  }
}

/**
 * DuckDB-wasm in a worker, as the Explorer's query panel starts it (`QueryPanel.vue`): the files of the build with exception
 * handling, which Vite publishes under `/_nuxt/` with the app (the worker runs as a script of this origin, with no blob and no
 * `importScripts`), so that nothing is fetched from a CDN.
 */
export async function browserBackend(): Promise<Backend> {
  const [duckdb, { default: workerUrl }, { default: wasmUrl }] = await Promise.all([
    import('@duckdb/duckdb-wasm'),
    import('@duckdb/duckdb-wasm/dist/duckdb-browser-eh.worker.js?url'),
    import('@duckdb/duckdb-wasm/dist/duckdb-eh.wasm?url'),
  ])
  if (!(await duckdb.getPlatformFeatures()).wasmExceptions)
    throw new Error('this browser lacks WebAssembly exception handling')
  const database = new duckdb.AsyncDuckDB(new duckdb.ConsoleLogger(duckdb.LogLevel.WARNING), new Worker(workerUrl))
  try {
    await database.instantiate(wasmUrl)
  }
  catch (error) {
    database.terminate().catch(() => {})
    throw error
  }
  const connection = await database.connect()
  return {
    async query(sql, signal) {
      // one connection for each statement that can be cancelled: a statement on the connection of a query under way ends that query
      const own = await database.connect()
      const cancel = () => own.cancelSent().catch(() => {})
      signal?.addEventListener('abort', cancel, { once: true })
      try {
        if (signal?.aborted)
          throw new DOMException('cancelled', 'AbortError')
        const reader = await own.send(sql)
        const { Table } = await import('apache-arrow')
        const batches = []
        for await (const batch of reader) {
          if (signal?.aborted)
            throw new DOMException('cancelled', 'AbortError')
          batches.push(batch)
        }
        return batches.length ? new Table(batches) : new Table()
      }
      finally {
        signal?.removeEventListener('abort', cancel)
        own.close().catch(() => {})
      }
    },
    async insert(stream, name) {
      await connection.insertArrowFromIPCStream(stream, { name, create: true })
    },
    async take(file) {
      const bytes = await database.copyFileToBuffer(file)
      await database.dropFile(file)
      return bytes
    },
    async close() {
      await connection.close().catch(() => {})
      await database.terminate()
    },
  }
}
