import { readEngineFiles } from './engine-files'

/**
 * DuckDB-wasm in a worker, started the one way both the Explorer's query panel and the Query page start it: the files of the
 * build with exception handling (every browser since 2022 has it), which Vite publishes under `/_nuxt/` with the app. The build
 * without it is another 39 MB for browsers nobody has, and the one with threads needs a page that is cross-origin isolated. The
 * worker runs as a script of this origin, from its URL with no blob and no `importScripts`, so nothing is fetched from a CDN
 * (GH-3094).
 *
 * The library and the addresses of the files are imported here, when the engine is wanted: a static import has the server's
 * page name the 5 MB module and its worker to be fetched ahead, on every first visit (GH-4869). The files are read before the
 * start (`engine-files.ts`), so a start that cannot get them fails instead of never answering (GH-5254).
 *
 * With `warningsOnly`, DuckDB logs its warnings alone and not every query.
 */
export async function startEngine({ warningsOnly = false } = {}) {
  const [duckdb, { default: workerUrl }, { default: wasmUrl }] = await Promise.all([
    import('@duckdb/duckdb-wasm'),
    import('@duckdb/duckdb-wasm/dist/duckdb-browser-eh.worker.js?url'),
    import('@duckdb/duckdb-wasm/dist/duckdb-eh.wasm?url'),
  ])
  if (!(await duckdb.getPlatformFeatures()).wasmExceptions)
    throw new Error('this browser lacks WebAssembly exception handling')
  await readEngineFiles([workerUrl, wasmUrl])
  const logger = warningsOnly ? new duckdb.ConsoleLogger(duckdb.LogLevel.WARNING) : new duckdb.ConsoleLogger()
  const database = new duckdb.AsyncDuckDB(logger, new Worker(workerUrl))
  try {
    await database.instantiate(wasmUrl)
  }
  catch (error) {
    database.terminate().catch(() => {})
    throw error
  }
  return database
}
