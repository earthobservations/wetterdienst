import type { ColumnKind } from './query-engine'

// The chart of a result of the Query page (GH-4554): which chart a result is, from the kinds of its columns, and the lines, bars or
// points it draws. Pure: the component draws what this says (`query-chart-option.ts`), and a result that is none of the shapes is told
// by a reason, which the page words in the reader's language.
//
//   one time or date column and number columns      lines over time, one for each number column
//   a first column of integers (a year) and number columns
//                                                   lines over that axis, as over time
//     ... and text columns (`station_id`, `name`)   a line for each value of them and each number column
//   text columns and one number column              bars
//   two number columns and nothing else             a scatter chart
//
// What is drawn is capped, and the cap is told: the first `MAX_POINTS` rows, the first `MAX_LINES` lines, the first `MAX_BARS` bars.

export const MAX_POINTS = 5000
export const MAX_LINES = 12
export const MAX_BARS = 50

export interface ChartInput {
  columns: readonly string[]
  types: readonly ColumnKind[]
  /** The rows in hand, in the order of the result: the first of it */
  rows: readonly Record<string, unknown>[]
  /** All the rows of the result */
  total: number
}

export interface ChartLine {
  /** The name of the line: the values of the text columns, the number column, or both */
  label: string
  /** The values of the text columns that make the line (empty where the result has none), and the number column it draws */
  series: string
  column: string
  /** The x and the y of each row of the line, in the order of x; a y of null where the row has no number (a gap) */
  points: [number, number | null][]
}

export type NoChartReason = 'empty' | 'no-number' | 'several-times' | 'shape'

interface Counted {
  /** The rows drawn, and all the rows of the result */
  rowsDrawn: number
  rowsTotal: number
}

export type ChartPlan
  = | ({ kind: 'line', x: { column: string, scale: 'time' | 'value' }, y: string[], split: string[], lines: ChartLine[], linesTotal: number }) & Counted
    | ({ kind: 'bar', category: string[], value: string, categories: string[], values: (number | null)[], categoriesTotal: number }) & Counted
    | ({ kind: 'scatter', x: string, y: string, points: [number, number][] }) & Counted
    | { kind: 'none', reason: NoChartReason }

const isNumber = (kind: ColumnKind) => kind === 'integer' || kind === 'number'
const numberOf = (value: unknown): number | null => typeof value === 'number' && Number.isFinite(value) ? value : null
function timeOf(value: unknown): number | null {
  if (typeof value !== 'string')
    return null
  const ms = Date.parse(value)
  return Number.isNaN(ms) ? null : ms
}
const textOf = (value: unknown): string => value === null || value === undefined ? '' : String(value)

/** The chart a result is, or why it is none */
export function planChart(input: ChartInput): ChartPlan {
  const { columns, types, total } = input
  const rows = input.rows.slice(0, MAX_POINTS)
  if (!rows.length)
    return { kind: 'none', reason: 'empty' }
  const of = (kind: (kind: ColumnKind) => boolean) => columns.filter((_, index) => kind(types[index]!))
  const times = of(kind => kind === 'time')
  const texts = of(kind => kind === 'text')
  const numbers = of(isNumber)
  const counted = { rowsDrawn: rows.length, rowsTotal: total }
  if (!numbers.length && !times.length)
    return { kind: 'none', reason: 'no-number' }
  if (times.length > 1)
    return { kind: 'none', reason: 'several-times' }

  // a time column and number columns, or a first column of integers and the other number columns: lines
  const first = columns[0]
  const firstIsInteger = first !== undefined && types[0] === 'integer'
  if (times.length === 1 && numbers.length) {
    return { kind: 'line', x: { column: times[0]!, scale: 'time' }, y: numbers, split: texts, ...linesOf(rows, times[0]!, 'time', numbers, texts), ...counted }
  }
  if (!times.length && firstIsInteger && numbers.length > 1) {
    return { kind: 'line', x: { column: first!, scale: 'value' }, y: numbers.slice(1), split: texts, ...linesOf(rows, first!, 'value', numbers.slice(1), texts), ...counted }
  }
  // the rest has a column of something that is none of them (a list, a flag): not a shape this draws
  const others = columns.length - times.length - texts.length - numbers.length
  if (!times.length && texts.length && numbers.length === 1 && !others) {
    const shown = rows.slice(0, MAX_BARS)
    return {
      kind: 'bar',
      category: texts,
      value: numbers[0]!,
      categories: shown.map(row => texts.map(column => textOf(row[column])).join(' · ')),
      values: shown.map(row => numberOf(row[numbers[0]!])),
      categoriesTotal: rows.length,
      ...counted,
    }
  }
  if (!times.length && !texts.length && !others && numbers.length === 2) {
    const points = rows.flatMap((row): [number, number][] => {
      const [x, y] = [numberOf(row[numbers[0]!]), numberOf(row[numbers[1]!])]
      return x === null || y === null ? [] : [[x, y]]
    })
    return { kind: 'scatter', x: numbers[0]!, y: numbers[1]!, points, ...counted }
  }
  return { kind: 'none', reason: numbers.length ? 'shape' : 'no-number' }
}

/** The lines of rows over `x`: one for each value of the text columns and each number column, the first `MAX_LINES` */
function linesOf(rows: readonly Record<string, unknown>[], x: string, scale: 'time' | 'value', numbers: readonly string[], texts: readonly string[]): { lines: ChartLine[], linesTotal: number } {
  const lines = new Map<string, ChartLine>()
  for (const row of rows) {
    const at = scale === 'time' ? timeOf(row[x]) : numberOf(row[x])
    if (at === null)
      continue
    const series = texts.map(column => textOf(row[column])).join(' · ')
    for (const column of numbers) {
      const label = [series, numbers.length > 1 || !series ? column : ''].filter(Boolean).join(' · ')
      let line = lines.get(label)
      if (!line) {
        line = { label, series, column, points: [] }
        lines.set(label, line)
      }
      line.points.push([at, numberOf(row[column])])
    }
  }
  const all = [...lines.values()]
  for (const line of all)
    line.points.sort((a, b) => a[0] - b[0])
  return { lines: all.slice(0, MAX_LINES), linesTotal: all.length }
}

// -- the unit of a column --------------------------------------------------------------------------------------------------

/** The functions that give a value in the unit of what they are given: the mean, the extremes, the sum, a rounding */
const SAME_UNIT = new Set(['avg', 'mean', 'min', 'max', 'sum', 'median', 'round', 'first', 'last', 'any_value', 'mode', 'ceil', 'ceiling', 'floor', 'quantile_cont', 'quantile_disc'])

/**
 * The unit of a result column, where it can be told safely: the column is a parameter of a table the query read (it has the name of one,
 * the unit of which is `units`'), or it is such a name inside functions that keep the unit (`avg(temperature_air_mean_2m)`,
 * `round(avg(precipitation_height), 1)`). A column the query named itself (`AS mean_temp`) is told by nothing, so it has none.
 */
export function unitOfColumn(column: string, units: Readonly<Record<string, string>>): string | null {
  let name = column.trim()
  for (let depth = 0; depth < 4; depth++) {
    const match = /^([a-z_]+)\((.*)\)$/i.exec(name)
    if (!match || !SAME_UNIT.has(match[1]!.toLowerCase()))
      break
    // the first argument: up to the first comma that is not in a bracket
    let nesting = 0
    let end = match[2]!.length
    for (const [index, char] of [...match[2]!].entries()) {
      if (char === '(') {
        nesting++
      }
      else if (char === ')') {
        nesting--
      }
      else if (char === ',' && nesting === 0) {
        end = index
        break
      }
    }
    name = match[2]!.slice(0, end).trim()
  }
  const unit = units[name.replace(/^"(.*)"$/, '$1').toLowerCase()]
  return unit || null
}

/** A column's name for an axis: with its unit in brackets where it has one */
export function axisName(column: string, units: Readonly<Record<string, string>>): string {
  const unit = unitOfColumn(column, units)
  return unit ? `${column} (${unit})` : column
}
