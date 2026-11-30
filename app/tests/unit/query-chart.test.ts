import type { ChartInput } from '../../app/utils/query-chart'
import type { ColumnKind } from '../../app/utils/query-engine'
import { describe, expect, it } from 'vitest'
import { axisName, MAX_BARS, MAX_LINES, MAX_POINTS, planChart, unitOfColumn } from '../../app/utils/query-chart'

// Which chart a result is (GH-4554), from the kinds of its columns: the shapes the page draws, what is capped, and why a result has none.

function input(columns: [string, ColumnKind][], rows: unknown[][], total = rows.length): ChartInput {
  return {
    columns: columns.map(([name]) => name),
    types: columns.map(([, kind]) => kind),
    rows: rows.map(row => Object.fromEntries(columns.map(([name], index) => [name, row[index]]))),
    total,
  }
}
const day = (n: number) => `2020-01-${String(n).padStart(2, '0')}T00:00:00.000000+00:00`
const ms = (n: number) => Date.UTC(2020, 0, n)

describe('lines over time', () => {
  it('a time column and a number column is one line', () => {
    const plan = planChart(input([['timestamp', 'time'], ['t', 'number']], [[day(1), 1.5], [day(2), 2.5]]))
    expect(plan).toMatchObject({ kind: 'line', x: { column: 'timestamp', scale: 'time' }, y: ['t'], split: [], linesTotal: 1, rowsDrawn: 2, rowsTotal: 2 })
    expect(plan.kind === 'line' && plan.lines).toEqual([{ label: 't', series: '', column: 't', points: [[ms(1), 1.5], [ms(2), 2.5]] }])
  })

  it('draws a line for each number column, whatever order the columns come in', () => {
    const plan = planChart(input([['mean', 'number'], ['day', 'time'], ['rain', 'integer']], [[1, day(1), 3], [2, day(2), 4]]))
    expect(plan.kind === 'line' && plan.lines.map(line => line.label)).toEqual(['mean', 'rain'])
  })

  it('draws a line for each value of a text column, and for each number column of it', () => {
    const rows = [['01975', day(1), 1, 10], ['03987', day(1), 2, 20], ['01975', day(2), 3, 30], ['03987', day(2), 4, 40]]
    const columns: [string, ColumnKind][] = [['station_id', 'text'], ['timestamp', 'time'], ['t', 'number'], ['rain', 'number']]
    const plan = planChart(input(columns, rows))
    expect(plan.kind === 'line' && plan.lines.map(line => line.label)).toEqual(['01975 · t', '01975 · rain', '03987 · t', '03987 · rain'])
    const one = planChart(input(columns.slice(0, 3), rows.map(row => row.slice(0, 3))))
    expect(one.kind === 'line' && one.lines.map(line => line.label)).toEqual(['01975', '03987'])
    expect(one.kind === 'line' && one.lines[1]!.points).toEqual([[ms(1), 2], [ms(2), 4]])
  })

  it('names a line by all the text columns, so that two stations of one name are two lines only where the text differs', () => {
    const plan = planChart(input([['name', 'text'], ['station_id', 'text'], ['day', 'time'], ['t', 'number']], [['A', '1', day(1), 1], ['A', '2', day(1), 2]]))
    expect(plan.kind === 'line' && plan.lines.map(line => line.label)).toEqual(['A · 1', 'A · 2'])
  })

  it('sorts a line by time and leaves a gap where a row has no number', () => {
    const plan = planChart(input([['d', 'time'], ['t', 'number']], [[day(3), 3], [day(1), null], [day(2), 2]]))
    expect(plan.kind === 'line' && plan.lines[0]!.points).toEqual([[ms(1), null], [ms(2), 2], [ms(3), 3]])
  })

  it('leaves out a row with no time', () => {
    const plan = planChart(input([['d', 'time'], ['t', 'number']], [[null, 1], [day(1), 2]]))
    expect(plan.kind === 'line' && plan.lines[0]!.points).toEqual([[ms(1), 2]])
  })

  it('has no chart for a time and no number, or two times', () => {
    expect(planChart(input([['d', 'time'], ['s', 'text']], [[day(1), 'a']]))).toEqual({ kind: 'none', reason: 'no-number' })
    expect(planChart(input([['a', 'time'], ['b', 'time'], ['t', 'number']], [[day(1), day(2), 1]]))).toEqual({ kind: 'none', reason: 'several-times' })
  })

  it('ignores a column of something else (a flag, a list) beside the time and the numbers', () => {
    const plan = planChart(input([['d', 'time'], ['t', 'number'], ['f', 'other']], [[day(1), 1, true]]))
    expect(plan.kind).toBe('line')
  })
})

describe('lines over integers', () => {
  it('a first column of integers is the x axis, as a time is', () => {
    const plan = planChart(input([['year', 'integer'], ['mean_temp', 'number']], [[2020, 9.5], [2019, 9.1]]))
    expect(plan).toMatchObject({ kind: 'line', x: { column: 'year', scale: 'value' }, y: ['mean_temp'] })
    expect(plan.kind === 'line' && plan.lines).toEqual([{ label: 'mean_temp', series: '', column: 'mean_temp', points: [[2019, 9.1], [2020, 9.5]] }])
  })

  it('and a line for each value of a text column: the mean by year of the example', () => {
    const plan = planChart(input([['year', 'integer'], ['name', 'text'], ['mean_temp', 'number']], [[2019, 'Hamburg', 9], [2019, 'Potsdam', 10], [2020, 'Hamburg', 9.5], [2020, 'Potsdam', 10.5]]))
    expect(plan.kind === 'line' && plan.lines.map(line => line.label)).toEqual(['Hamburg', 'Potsdam'])
    expect(plan.kind === 'line' && plan.y).toEqual(['mean_temp'])
  })

  it('is not for a first column that is no integer, or an integer with no number beside it (a text beside it makes bars)', () => {
    expect(planChart(input([['a', 'number'], ['b', 'integer'], ['c', 'number']], [[1.5, 2, 3]])).kind).toBe('none')
    expect(planChart(input([['year', 'integer'], ['name', 'text']], [[2020, 'x']])).kind).toBe('bar')
    expect(planChart(input([['year', 'integer']], [[2020]]))).toEqual({ kind: 'none', reason: 'shape' })
  })
})

describe('bars and points', () => {
  it('a text column and one number column is bars, the categories in the order of the rows', () => {
    const plan = planChart(input([['name', 'text'], ['n', 'integer']], [['Potsdam', 5], ['Kiel', null]]))
    expect(plan).toMatchObject({ kind: 'bar', category: ['name'], value: 'n', categories: ['Potsdam', 'Kiel'], values: [5, null] })
  })

  it('whichever side the number is on, and the categories joined where there are several text columns', () => {
    const plan = planChart(input([['n', 'number'], ['a', 'text'], ['b', 'text']], [[1.5, 'x', 'y']]))
    expect(plan).toMatchObject({ kind: 'bar', categories: ['x · y'], values: [1.5] })
  })

  it('two number columns and nothing else are points', () => {
    const plan = planChart(input([['elevation', 'number'], ['latitude', 'number']], [[10.5, 50], [null, 51], [20.5, 52]]))
    expect(plan).toMatchObject({ kind: 'scatter', x: 'elevation', y: 'latitude', points: [[10.5, 50], [20.5, 52]] })
  })

  it('is not either with a column of something else beside it', () => {
    expect(planChart(input([['a', 'number'], ['b', 'number'], ['f', 'other']], [[1.5, 2.5, true]])).kind).toBe('none')
    expect(planChart(input([['t', 'text'], ['n', 'number'], ['f', 'other']], [['a', 1.5, true]])).kind).toBe('none')
  })
})

describe('no chart, and why', () => {
  it.each<[string, [string, ColumnKind][], unknown[][], string]>([
    ['no rows', [['a', 'number']], [], 'empty'],
    ['only texts', [['a', 'text'], ['b', 'text']], [['x', 'y']], 'no-number'],
    ['three numbers and no axis', [['a', 'number'], ['b', 'number'], ['c', 'number']], [[1.5, 2.5, 3.5]], 'shape'],
    ['two texts and two numbers', [['a', 'text'], ['b', 'text'], ['c', 'number'], ['d', 'number']], [['x', 'y', 1.5, 2.5]], 'shape'],
    ['a flag', [['a', 'other']], [[true]], 'no-number'],
  ])('%s', (_name, columns, rows, reason) => {
    expect(planChart(input(columns, rows))).toEqual({ kind: 'none', reason })
  })
})

describe('what is capped', () => {
  it('draws the first rows only, and says how many there are', () => {
    const rows = Array.from({ length: MAX_POINTS + 50 }, (_, index) => [index, index * 2])
    const plan = planChart(input([['x', 'number'], ['y', 'number']], rows, 100_000))
    expect(plan).toMatchObject({ kind: 'scatter', rowsDrawn: MAX_POINTS, rowsTotal: 100_000 })
    expect(plan.kind === 'scatter' && plan.points).toHaveLength(MAX_POINTS)
  })

  it('draws the first lines only, and says how many there are', () => {
    const rows = Array.from({ length: MAX_LINES + 5 }, (_, index) => [`s${index}`, day(1), index])
    const plan = planChart(input([['station_id', 'text'], ['d', 'time'], ['t', 'number']], rows))
    expect(plan).toMatchObject({ kind: 'line', linesTotal: MAX_LINES + 5 })
    expect(plan.kind === 'line' && plan.lines).toHaveLength(MAX_LINES)
    expect(plan.kind === 'line' && plan.lines[0]!.label).toBe('s0')
  })

  it('draws the first bars only, and says how many rows there are', () => {
    const rows = Array.from({ length: MAX_BARS + 5 }, (_, index) => [`c${index}`, index])
    const plan = planChart(input([['c', 'text'], ['n', 'integer']], rows))
    expect(plan.kind === 'bar' && plan.categories).toHaveLength(MAX_BARS)
    expect(plan).toMatchObject({ categoriesTotal: MAX_BARS + 5 })
  })
})

describe('the unit of a column', () => {
  const units = { temperature_air_mean_2m: '°C', precipitation_height: 'mm' }

  it.each([
    ['temperature_air_mean_2m', '°C'],
    ['Temperature_Air_Mean_2m', '°C'],
    ['"precipitation_height"', 'mm'],
    ['avg(temperature_air_mean_2m)', '°C'],
    ['max(v.temperature_air_mean_2m)', null],
    ['round(avg(precipitation_height), 2)', 'mm'],
    ['sum(precipitation_height)', 'mm'],
    ['count(temperature_air_mean_2m)', null],
    ['temperature_air_mean_2m * 1.8 + 32', null],
    ['mean_temp', null],
    ['value', null],
    ['stddev(temperature_air_mean_2m)', null],
    ['round(avg(precipitation_height / 10), 2)', null],
  ])('%s has the unit %s', (column, unit) => {
    expect(unitOfColumn(column, units)).toBe(unit)
  })

  it('writes the unit beside the name for an axis', () => {
    expect(axisName('avg(temperature_air_mean_2m)', units)).toBe('avg(temperature_air_mean_2m) (°C)')
    expect(axisName('mean_temp', units)).toBe('mean_temp')
  })
})
