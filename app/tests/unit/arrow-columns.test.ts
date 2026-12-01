import type { DuckDBConnection } from '@duckdb/duckdb-wasm/blocking'
import { beforeAll, describe, expect, it } from 'vitest'
import { columnOf, ipcOf, listColumnOf } from '../../app/utils/arrow-columns'
import { plainRows } from '../../app/utils/arrow-rows'
import { nodeDuckDB } from '../duckdb-node'

// The columns the Query page and the Explorer's query panel hand DuckDB as Arrow (GH-4554, GH-4560), made from buffers: read back by
// DuckDB-wasm's Node build, the same wasm the browser runs

let conn: DuckDBConnection

beforeAll(async () => {
  conn = (await nodeDuckDB()).connect()
})

async function load(name: string, columns: Parameters<typeof ipcOf>[0]) {
  conn.insertArrowFromIPCStream(await ipcOf(columns), { name, create: true })
}

describe('listColumnOf', () => {
  it('is a VARCHAR[] that list_contains and unnest take, with null lists and null items', async () => {
    await load('lists', { ids: await listColumnOf([['01048', '04411'], null, ['O\'Hare', null], []]) })
    expect(plainRows(conn.query('SELECT typeof(ids) AS type FROM lists LIMIT 1'))).toEqual([{ type: 'VARCHAR[]' }])
    expect(plainRows(conn.query('SELECT ids FROM lists'))).toEqual([{ ids: ['01048', '04411'] }, { ids: null }, { ids: ['O\'Hare', null] }, { ids: [] }])
    expect(plainRows(conn.query('SELECT count(*) AS n FROM lists WHERE list_contains(ids, \'04411\')'))).toEqual([{ n: 1 }])
    expect(plainRows(conn.query('SELECT unnest(ids) AS id FROM lists ORDER BY id NULLS LAST'))).toEqual([{ id: '01048' }, { id: '04411' }, { id: 'O\'Hare' }, { id: null }])
  })

  it('holds a column of no lists at all', async () => {
    await load('nolists', { ids: await listColumnOf([null, null]) })
    expect(plainRows(conn.query('SELECT ids FROM nolists'))).toEqual([{ ids: null }, { ids: null }])
  })

  it('keeps multi-byte text whole', async () => {
    await load('umlauts', { ids: await listColumnOf([['Düsseldorf', '東京']]) })
    expect(plainRows(conn.query('SELECT ids FROM umlauts'))).toEqual([{ ids: ['Düsseldorf', '東京'] }])
  })
})

describe('columnOf next to a list column', () => {
  it('loads texts, numbers and lists as the columns of one table, in the order given', async () => {
    await load('mixed', {
      station: await columnOf('VARCHAR', ['01048', null]),
      value: await columnOf('DOUBLE', [1.5, null]),
      ids: await listColumnOf([['01048'], null]),
    })
    expect(plainRows(conn.query('SELECT * FROM mixed'))).toEqual([
      { station: '01048', value: 1.5, ids: ['01048'] },
      { station: null, value: null, ids: null },
    ])
  })
})
