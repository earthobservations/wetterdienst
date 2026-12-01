import type { Vector } from 'apache-arrow'

// Arrow columns of plain arrays, for the tables the Query page loads into DuckDB (GH-4554).
//
// Not `vectorFromArray` and not `tableFromArrays`: they go through Arrow's builders, which compile a function of the values that
// count as null with `new Function`, and the app's Content-Security-Policy has no `'unsafe-eval'` (a request for it would be a
// violation that the browser reports and a failure of the load). The buffers are made here from the arrays, with the bitmap of the
// values that are there.

export type ColumnType = 'VARCHAR' | 'DOUBLE' | 'TIMESTAMP'

/** One bit for each value, set where there is one: Arrow's validity bitmap */
function validity(present: readonly boolean[]): { bitmap: Uint8Array, nulls: number } {
  const bitmap = new Uint8Array(Math.ceil(present.length / 8))
  let nulls = 0
  for (const [index, here] of present.entries()) {
    if (here)
      bitmap[index >> 3]! |= 1 << (index & 7)
    else
      nulls++
  }
  return { bitmap, nulls }
}

/**
 * The column of the values: a text for `VARCHAR`, a number for `DOUBLE`, a moment (a `Date`) for `TIMESTAMP`, which DuckDB reads in
 * milliseconds; null where a value is missing.
 */
export async function columnOf(type: ColumnType, values: readonly (string | number | Date | null)[]): Promise<Vector> {
  const { Float64, makeData, makeVector, TimestampMillisecond } = await import('apache-arrow')
  const { bitmap, nulls } = validity(values.map(value => value !== null && value !== undefined))
  const length = values.length
  if (type === 'DOUBLE') {
    const data = new Float64Array(length)
    for (const [index, value] of values.entries())
      data[index] = typeof value === 'number' ? value : 0
    return makeVector(makeData({ type: new Float64(), length, nullCount: nulls, nullBitmap: bitmap, data }))
  }
  if (type === 'TIMESTAMP') {
    const data = new BigInt64Array(length)
    for (const [index, value] of values.entries())
      data[index] = value instanceof Date ? BigInt(value.getTime()) : 0n
    return makeVector(makeData({ type: new TimestampMillisecond(), length, nullCount: nulls, nullBitmap: bitmap, data }))
  }
  return makeVector(await utf8Data(values))
}

/**
 * The column of lists of texts (DuckDB's `VARCHAR[]`), null where a list is missing and inside a list where an item is: the panel's
 * `taken_station_ids`. Its buffers are made here like the others: the offsets of the lists over one column of all the items.
 */
export async function listColumnOf(lists: readonly (readonly (string | null)[] | null)[]): Promise<Vector> {
  const { Field, List, makeData, makeVector, Utf8 } = await import('apache-arrow')
  const { bitmap, nulls } = validity(lists.map(list => list !== null && list !== undefined))
  const length = lists.length
  const offsets = new Int32Array(length + 1)
  const items: (string | null)[] = []
  for (const [index, list] of lists.entries()) {
    for (const item of list ?? [])
      items.push(item)
    offsets[index + 1] = items.length
  }
  const child = await utf8Data(items)
  const type = new List(new Field('item', new Utf8(), true))
  return makeVector(makeData({ type, length, nullCount: nulls, nullBitmap: bitmap, valueOffsets: offsets, child }))
}

/** The Arrow data of texts: the bytes of all of them in one buffer, and where each one begins */
async function utf8Data(values: readonly (string | number | Date | null)[]) {
  const { makeData, Utf8 } = await import('apache-arrow')
  const { bitmap, nulls } = validity(values.map(value => value !== null && value !== undefined))
  const length = values.length
  const encoder = new TextEncoder()
  const encoded = values.map(value => value === null || value === undefined ? new Uint8Array(0) : encoder.encode(String(value)))
  const offsets = new Int32Array(length + 1)
  for (const [index, bytes] of encoded.entries())
    offsets[index + 1] = offsets[index]! + bytes.length
  const data = new Uint8Array(offsets[length]!)
  for (const [index, bytes] of encoded.entries())
    data.set(bytes, offsets[index]!)
  return makeData({ type: new Utf8(), length, nullCount: nulls, nullBitmap: bitmap, valueOffsets: offsets, data })
}

/** The IPC stream of a table of columns, as DuckDB-wasm takes it (`insertArrowFromIPCStream`) */
export async function ipcOf(columns: Record<string, Vector>): Promise<Uint8Array> {
  const { Table, tableToIPC } = await import('apache-arrow')
  return tableToIPC(new Table(columns), 'stream')
}
