import { beforeAll, describe, expect, it } from 'vitest'
import { extensionNote, mentionsExtension } from '../../app/utils/extension-note'
import { HARDENING } from '../../app/utils/query-hardening'
import { nodeDuckDB } from '../duckdb-node'

// The note that no extension is loaded (GH-4560) is told for DuckDB's own words about an extension, and for nothing the reader
// wrote: DuckDB's message quotes the query ("LINE 1: ...") and the columns it could have meant ("Candidate bindings: ..."), so the
// word "extension" in a string, a comment or a column name is no reason. The messages here are DuckDB-wasm's own, from its Node
// build shut as the app shuts it.

const NOTE = 'This page loads no DuckDB extensions.'
const t = () => NOTE

let conn: ReturnType<Awaited<ReturnType<typeof nodeDuckDB>>['connect']>

beforeAll(async () => {
  conn = (await nodeDuckDB()).connect()
  for (const statement of HARDENING)
    conn.query(statement)
  conn.query('CREATE TABLE data (station_id VARCHAR, value DOUBLE, extension VARCHAR)')
})

/** DuckDB's message for a query, null where it answers */
function messageOf(sql: string): string | null {
  try {
    conn.query(sql)
    return null
  }
  catch (error) {
    return (error as Error).message
  }
}

describe('extensionNote', () => {
  it.each([
    'SELECT * FROM read_parquet(\'x.parquet\')',
    'SELECT json_extract(\'{}\', \'$.a\')',
    'SELECT * FROM data WHERE json_valid(station_id) AND nope > 1',
    'SELECT year(TIMESTAMPTZ \'2020-01-01 00:00:00+00\')',
    'SELECT TIMESTAMP \'2020-01-01 00:00:00\' AT TIME ZONE \'Europe/Berlin\'',
    'LOAD parquet',
  ])('is told for DuckDB\'s message about an extension: %s', (sql) => {
    const message = messageOf(sql)
    expect(message).toMatch(/extension/i)
    expect(mentionsExtension(message!)).toBe(true)
    expect(extensionNote(message, t)).toBe(NOTE)
  })

  it.each([
    'SELECT * FROM data WHERE station_id = \'extension\' AND nope > 1',
    'SELECT \'extension\'::INT',
    'SELECT station_id FROM data WHERE value > \'file.extension\' AND nope',
    'SELCT * FROM data -- extension',
    'SELECT extensio FROM data',
    'SELECT extension FROM data WHERE extension > 1 AND station_id > 1',
    'SELECT 1 FROM duckdb_extensions() WHERE nonexist',
    'SELECT * FROM data a JOIN data b ON a.nope = b.station_id',
    'SELECT * FROM read_csv(\'https://example.com/extension.csv\')',
  ])('is not told for a message that only quotes the word: %s', (sql) => {
    const message = messageOf(sql)
    expect(message).not.toBeNull()
    expect(extensionNote(message, t)).toBeNull()
  })

  it('has the word in the messages of the false positives, which is why it is not looked for', () => {
    // each of these quotes it, so a search of the whole message would tell the note
    for (const sql of ['SELECT \'extension\'::INT', 'SELCT * FROM data -- extension', 'SELECT extensio FROM data', 'SELECT 1 FROM duckdb_extensions() WHERE nonexist'])
      expect(messageOf(sql)).toMatch(/extension/i)
  })

  it('is told for no message at all', () => {
    expect(extensionNote(null, t)).toBeNull()
    expect(extensionNote(undefined, t)).toBeNull()
    expect(extensionNote('', t)).toBeNull()
  })
})
