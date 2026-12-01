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

export type NoChartReason = 'empty' | 'no-number' | 'several-times' | 'shape' | 'no-y' | 'x-line' | 'x-scatter'

export type ChartType = 'line' | 'bar' | 'scatter'
export const CHART_TYPES: readonly ChartType[] = ['line', 'bar', 'scatter']

/** What splits the chart into series: every text column but the x axis (the default), none, or one of them as `column:<name>` */
export type ChartSplit = 'all' | 'none' | `column:${string}`

/** What the reader chooses of a chart: its type, the column of the x axis, the number columns of the y axis and what splits it */
export interface ChartChoice {
  type: ChartType
  x: string
  y: string[]
  split: ChartSplit
}

interface Counted {
  /** The rows drawn, and all the rows of the result */
  rowsDrawn: number
  rowsTotal: number
  /** The choice the chart is drawn from: the automatic one, or the reader's as far as it can be kept */
  choice: ChartChoice
}

export type ChartPlan
  = | ({ kind: 'line', x: { column: string, scale: 'time' | 'value' }, y: string[], split: string[], lines: ChartLine[], linesTotal: number }) & Counted
    | ({ kind: 'bar', category: string[], series: { column: string, values: (number | null)[] }[], categories: string[], categoriesTotal: number }) & Counted
    | ({ kind: 'scatter', x: string, split: string[], series: { label: string, series: string, column: string, points: [number, number][] }[], seriesTotal: number }) & Counted
    | { kind: 'none', reason: NoChartReason, choice: ChartChoice }

const isNumber = (kind: ColumnKind) => kind === 'integer' || kind === 'number'
const numberOf = (value: unknown): number | null => typeof value === 'number' && Number.isFinite(value) ? value : null
function timeOf(value: unknown): number | null {
  if (typeof value !== 'string')
    return null
  const ms = Date.parse(value)
  return Number.isNaN(ms) ? null : ms
}
const textOf = (value: unknown): string => value === null || value === undefined ? '' : String(value)

/** A value of the x column as the label of a bar: a time without its time of day where it has none, a number as it is */
function categoryOf(value: unknown, kind: ColumnKind | undefined): string {
  if (kind === 'time' && typeof value === 'string')
    return /T00:00:00(?:\.0+)?(?:\+00:00|Z)?$/.test(value) ? value.slice(0, 10) : value.slice(0, 16).replace('T', ' ')
  return textOf(value)
}

/** The automatic choice of a result, which the pickers start on, and the reason where it has no chart */
function automatic(input: ChartInput): { choice: ChartChoice, reason: NoChartReason | null } {
  const { columns, types } = input
  const of = (kind: (kind: ColumnKind) => boolean) => columns.filter((_, index) => kind(types[index]!))
  const times = of(kind => kind === 'time')
  const texts = of(kind => kind === 'text')
  const numbers = of(isNumber)
  const others = columns.length - times.length - texts.length - numbers.length
  const first = columns[0]
  const none = (x: string, reason: NoChartReason, y: string[] = []) => ({ choice: { type: 'line' as const, x, y, split: 'all' as const }, reason })
  if (!input.rows.length)
    return none(times[0] ?? first ?? '', 'empty')
  if (!numbers.length && !times.length)
    return none(first ?? '', 'no-number')
  if (times.length > 1)
    return none(times[0]!, 'several-times', numbers)
  const chart = (type: ChartType, x: string, y: string[]) => ({ choice: { type, x, y, split: 'all' as const }, reason: null })
  // a time column and number columns, or a first column of integers and the other number columns: lines
  if (times.length === 1 && numbers.length)
    return chart('line', times[0]!, numbers)
  if (!times.length && types[0] === 'integer' && numbers.length > 1)
    return chart('line', first!, numbers.slice(1))
  // the rest has a column of something that is none of them (a list, a flag): not a shape this draws
  if (!times.length && texts.length && numbers.length === 1 && !others)
    return chart('bar', texts[0]!, numbers)
  if (!times.length && !texts.length && !others && numbers.length === 2)
    return chart('scatter', numbers[0]!, [numbers[1]!])
  return none(times[0] ?? first ?? '', numbers.length ? 'shape' : 'no-number')
}

/** The text columns a split names, of the text columns that are not the x axis */
export function splitColumns(split: ChartSplit, texts: readonly string[]): string[] {
  if (split === 'all')
    return [...texts]
  if (split === 'none')
    return []
  const column = split.slice('column:'.length)
  return texts.includes(column) ? [column] : []
}

/**
 * The chart a result is, or why it is none. Without a `choice` the automatic one; with the reader's, its type (lines need a time, a date
 * or a number for the x axis, points a number, bars take any column's values as categories), the x column, the number columns of the y
 * axis that it can keep (not the x column itself), and what splits it: every other text column (a line or a set of points for each value
 * of them, bars of the values joined), one of them, or none.
 */
export function planChart(input: ChartInput, chosen?: Partial<ChartChoice>): ChartPlan {
  const { columns, types, total } = input
  const rows = input.rows.slice(0, MAX_POINTS)
  const auto = automatic(input)
  if (!chosen && auto.reason)
    return { kind: 'none', reason: auto.reason, choice: auto.choice }
  const x = chosen?.x !== undefined && columns.includes(chosen.x) ? chosen.x : auto.choice.x
  const kindOf = (column: string) => types[columns.indexOf(column)]
  const y = (chosen?.y ?? auto.choice.y).filter(column => column !== x && columns.includes(column) && isNumber(kindOf(column)!))
  const type = chosen?.type ?? auto.choice.type
  const split = chosen?.split ?? auto.choice.split
  const choice: ChartChoice = { type, x, y, split }
  if (!rows.length)
    return { kind: 'none', reason: 'empty', choice }
  if (!y.length)
    return { kind: 'none', reason: 'no-y', choice }
  const xKind = kindOf(x)
  const counted = { rowsDrawn: rows.length, rowsTotal: total, choice }
  // the text columns that are not the x axis: what splits the chart
  const splitBy = splitColumns(split, columns.filter((column, index) => types[index] === 'text' && column !== x))
  if (type === 'line') {
    if (xKind !== 'time' && xKind !== 'integer' && xKind !== 'number')
      return { kind: 'none', reason: 'x-line', choice }
    const scale = xKind === 'time' ? 'time' : 'value'
    return { kind: 'line', x: { column: x, scale }, y, split: splitBy, ...linesOf(rows, x, scale, y, splitBy), ...counted }
  }
  if (type === 'scatter') {
    if (xKind !== 'integer' && xKind !== 'number')
      return { kind: 'none', reason: 'x-scatter', choice }
    return { kind: 'scatter', x, split: splitBy, ...pointsOf(rows, x, y, splitBy), ...counted }
  }
  if (xKind === 'other' || xKind === undefined)
    return { kind: 'none', reason: 'shape', choice }
  const category = [x, ...splitBy]
  const shown = rows.slice(0, MAX_BARS)
  return {
    kind: 'bar',
    category,
    series: y.map(column => ({ column, values: shown.map(row => numberOf(row[column])) })),
    categories: shown.map(row => category.map(name => categoryOf(row[name], kindOf(name))).join(' · ')),
    categoriesTotal: rows.length,
    ...counted,
  }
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

/** The points of rows against `x`: a set for each value of the text columns and each number column, the first `MAX_LINES` */
function pointsOf(rows: readonly Record<string, unknown>[], x: string, numbers: readonly string[], texts: readonly string[]) {
  const sets = new Map<string, { label: string, series: string, column: string, points: [number, number][] }>()
  for (const row of rows) {
    const px = numberOf(row[x])
    if (px === null)
      continue
    const series = texts.map(column => textOf(row[column])).join(' · ')
    for (const column of numbers) {
      const py = numberOf(row[column])
      const label = [series, numbers.length > 1 || !series ? column : ''].filter(Boolean).join(' · ')
      let set = sets.get(label)
      if (!set) {
        set = { label, series, column, points: [] }
        sets.set(label, set)
      }
      if (py !== null)
        set.points.push([px, py])
    }
  }
  const all = [...sets.values()]
  return { series: all.slice(0, MAX_LINES), seriesTotal: all.length }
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
