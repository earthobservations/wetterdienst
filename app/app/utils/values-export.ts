/** A row as the data viewer holds it: a value, or a wide-shaped row, or whatever the query panel made. */
type Row = object

// A list of plain values -- an interpolation's `taken_station_ids`, which the REST API answers as a
// list -- is written with commas between them, as the REST API's own CSV writes it; anything nested
// deeper, a query panel's struct, as its JSON text, as the JSON download writes it, rather than as
// `[object Object]`
function csvText(value: object): string {
  if (Array.isArray(value) && value.every(item => item === null || typeof item !== 'object'))
    return value.map(item => item ?? '').join(',')
  return JSON.stringify(value)
}

/** A row's value in a column, whichever columns the row has. */
export function field(row: Row, column: string): unknown {
  return (row as Record<string, unknown>)[column]
}

/**
 * A value as the table shows it and a copy writes it, before any quoting: nothing for a missing one,
 * a list or a struct as csvText writes it.
 *
 * @param value - A row's value in a column
 * @returns Its text
 */
export function fieldText(value: unknown): string {
  if (value === null || value === undefined)
    return ''
  return typeof value === 'object' ? csvText(value) : String(value)
}

/**
 * Quote one CSV field where it needs it: a comma, a quote or a line break in it. `taken_station_ids`
 * holds several ids separated by commas, and written bare it spilled into the columns after it.
 */
function csvField(value: unknown): string {
  const text = fieldText(value)
  return /[",\r\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text
}

/**
 * The columns to export: every column the rows carry, those the table knows in its order first, then
 * the rest in the order they first appear.
 *
 * All of them, whatever the column picker shows: the picker hides `resolution` and `dataset` by
 * default, and a file that left out what it hid lost fields the REST API's answer always had. A
 * wide-shaped answer (one column per parameter) and a query panel's own columns (`avg_value`) come
 * after.
 *
 * @param values - The rows, as the table holds them
 * @param order - The columns the table knows, in its order
 * @returns The columns, each once
 */
export function exportColumns(values: Row[], order: string[]): string[] {
  // every row's keys, not the first row's alone: a row set need not give each row every column
  const carried = new Set<string>()
  for (const row of values) {
    for (const column in row)
      carried.add(column)
  }
  return [...order.filter(column => carried.has(column)), ...[...carried].filter(column => !order.includes(column))]
}

/**
 * Write rows as CSV, in the columns given and in that order, a header row first.
 *
 * @param values - The rows
 * @param columns - The columns to write
 * @param comments - Lines to put before the header as `#` comments (the provider's credit and the processing note of a file; GH-4255),
 * each one line of text, as the stripes' table file writes them; none for the copy of rows to the clipboard
 * @returns The CSV text, or an empty string for no rows
 * @example
 * valuesToCsv([{ station_id: '01048', value: 1.5 }], ['station_id', 'value'])
 * // 'station_id,value\n01048,1.5'
 */
export function valuesToCsv(values: Row[], columns: string[], comments: readonly string[] = []): string {
  if (!values.length)
    return ''
  const rows = values.map(row => columns.map(column => csvField(field(row, column))).join(','))
  // a line break in a comment would end it: the comment is one line
  const header = comments.map(comment => comment.replace(/\s+/g, ' ').trim()).filter(Boolean).map(comment => `# ${comment}`)
  // a query panel names an unaliased column after its expression, `round(avg("value"), 2)`
  return [...header, columns.map(csvField).join(','), ...rows].join('\n')
}

/**
 * The credit and the note of a file of values (GH-4255), as the `metadata` of the REST API's answer holds them where they are
 * the same: `provider` has the credit line and the licence the provider states, and `processing_note` what wetterdienst did to
 * the data (in the language of the page, which the API's note is not: that one is English). `provider` is left out where the
 * terms are not known (the list of providers did not come): `license: null` in that block says the provider states none, which
 * is not what an unknown is
 */
export interface ValuesFileMetadata {
  provider?: { attribution: string | null, license: { name: string, url: string } | null }
  processing_note: string
  /** The unit of each parameter in the rows that has one (GH-4868) */
  units?: Record<string, string>
}

/**
 * Write rows as JSON, `{ "values": [...] }` as the REST API answers, compact as it answers by default. With `metadata`
 * the object has a `metadata` member before `values`, as the API's answer has: a reader that takes `values` finds the same rows.
 *
 * @param values - The rows
 * @param columns - The columns to write
 * @param metadata - The credit and the note, written as the `metadata` member; none for no member
 * @returns The JSON text
 */
export function valuesToJson(values: Row[], columns: string[], metadata?: ValuesFileMetadata): string {
  const rows = values.map(row => Object.fromEntries(columns.map(column => [column, field(row, column) ?? null])))
  return JSON.stringify(metadata ? { metadata, values: rows } : { values: rows })
}
