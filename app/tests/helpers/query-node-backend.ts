import type { Backend } from '../../app/utils/query-engine'
import { rmSync } from 'node:fs'
import { nodeDuckDB } from '../duckdb-node'

/** The engine's DuckDB as the tests have it: DuckDB-wasm's Node build, the same wasm the page runs, whose Arrow tables are the page's */
export async function nodeBackend(): Promise<Backend> {
  const db = await nodeDuckDB()
  const connection = db.connect()
  return {
    query: async (sql: string) => connection.query(sql),
    insert: async (stream, name) => {
      connection.insertArrowFromIPCStream(stream, { name, create: true })
    },
    take: async (file) => {
      const bytes = db.copyFileToBuffer(file)
      db.dropFile(file)
      // the Node build writes to the disk, where the browser's writes to its own file system, which `dropFile` empties
      rmSync(file, { force: true })
      return bytes
    },
    close: async () => {
      connection.close()
    },
  }
}
