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
  const { Float64, makeData, makeVector, TimestampMillisecond, Utf8 } = await import('apache-arrow')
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
  const encoder = new TextEncoder()
  const encoded = values.map(value => value === null || value === undefined ? new Uint8Array(0) : encoder.encode(String(value)))
  const offsets = new Int32Array(length + 1)
  for (const [index, bytes] of encoded.entries())
    offsets[index + 1] = offsets[index]! + bytes.length
  const data = new Uint8Array(offsets[length]!)
  for (const [index, bytes] of encoded.entries())
    data.set(bytes, offsets[index]!)
  return makeVector(makeData({ type: new Utf8(), length, nullCount: nulls, nullBitmap: bitmap, valueOffsets: offsets, data }))
}

/** The IPC stream of a table of columns, as DuckDB-wasm takes it (`insertArrowFromIPCStream`) */
export async function ipcOf(columns: Record<string, Vector>): Promise<Uint8Array> {
  const { Table, tableToIPC } = await import('apache-arrow')
  return tableToIPC(new Table(columns), 'stream')
}
