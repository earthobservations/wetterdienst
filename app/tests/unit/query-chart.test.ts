import type { ChartInput, ChartPlan } from '../../app/utils/query-chart'
import type { ColumnKind } from '../../app/utils/query-engine'
import { describe, expect, it } from 'vitest'
import { axisName, MAX_BARS, MAX_LINES, parameterOfColumn, planChart, thinIndices, unitOfColumn } from '../../app/utils/query-chart'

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
    expect(planChart(input([['d', 'time'], ['s', 'text']], [[day(1), 'a']]))).toMatchObject({ kind: 'none', reason: 'no-number' })
    expect(planChart(input([['a', 'time'], ['b', 'time'], ['t', 'number']], [[day(1), day(2), 1]]))).toMatchObject({ kind: 'none', reason: 'several-times' })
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
    expect(planChart(input([['year', 'integer']], [[2020]]))).toMatchObject({ kind: 'none', reason: 'shape' })
  })
})

describe('bars and points', () => {
  it('a text column and one number column is bars, the categories in the order of the rows', () => {
    const plan = planChart(input([['name', 'text'], ['n', 'integer']], [['Potsdam', 5], ['Kiel', null]]))
    expect(plan).toMatchObject({ kind: 'bar', category: ['name'], series: [{ column: 'n', values: [5, null] }], categories: ['Potsdam', 'Kiel'] })
  })

  it('whichever side the number is on, and the categories joined where there are several text columns', () => {
    const plan = planChart(input([['n', 'number'], ['a', 'text'], ['b', 'text']], [[1.5, 'x', 'y']]))
    expect(plan).toMatchObject({ kind: 'bar', categories: ['x · y'], series: [{ column: 'n', values: [1.5] }] })
  })

  it('two number columns and nothing else are points', () => {
    const plan = planChart(input([['elevation', 'number'], ['latitude', 'number']], [[10.5, 50], [null, 51], [20.5, 52]]))
    expect(plan).toMatchObject({ kind: 'scatter', x: 'elevation', series: [{ column: 'latitude', points: [[10.5, 50], [20.5, 52]] }] })
  })

  it('has no points where no row has a number on the x axis, and no set of none for the chart to take the axis from', () => {
    expect(planChart(input([['x', 'number'], ['y', 'number']], [[null, 1], [null, 2]]))).toMatchObject({ kind: 'none', reason: 'x-empty' })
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
    expect(planChart(input(columns, rows))).toMatchObject({ kind: 'none', reason })
  })
})

describe('what the reader chooses', () => {
  const columns: [string, ColumnKind][] = [['station_id', 'text'], ['name', 'text'], ['d', 'time'], ['year', 'integer'], ['t', 'number'], ['rain', 'number']]
  const rows = [['01975', 'Hamburg', day(1), 2020, 1.5, 10], ['03987', 'Potsdam', day(1), 2020, 2.5, 20], ['01975', 'Hamburg', day(2), 2021, 3.5, 30], ['03987', 'Potsdam', day(2), 2021, 4.5, 40]]
  const data = input(columns, rows)

  it('has the automatic choice as the plan\'s choice, which the pickers start on', () => {
    expect(planChart(data).kind).toBe('line')
    expect(planChart(data).choice).toEqual({ type: 'line', x: 'd', y: ['year', 't', 'rain'], split: 'all' })
    expect(planChart(input([['name', 'text'], ['n', 'integer']], [['a', 1]])).choice).toEqual({ type: 'bar', x: 'name', y: ['n'], split: 'all' })
    expect(planChart(input([['elevation', 'number'], ['latitude', 'number']], [[1.5, 2.5]])).choice).toEqual({ type: 'scatter', x: 'elevation', y: ['latitude'], split: 'all' })
    // a result with no chart starts the pickers at its first time or column, and with no number
    expect(planChart(input([['a', 'text'], ['b', 'text']], [['x', 'y']])).choice).toEqual({ type: 'line', x: 'a', y: [], split: 'all' })
  })

  it('draws the chosen columns: x a time, y one number, split by none, so one line', () => {
    const plan = planChart(data, { x: 'd', y: ['t'], split: 'none' })
    expect(plan).toMatchObject({ kind: 'line', x: { column: 'd', scale: 'time' }, y: ['t'], split: [] })
    expect(plan.kind === 'line' && plan.lines.map(line => line.label)).toEqual(['t'])
    // unsplit, the rows of both stations are one line
    expect(plan.kind === 'line' && plan.lines[0]!.points).toHaveLength(4)
  })

  it('splits by every text column that is not the x axis (the default), by one of them, or by none', () => {
    const all = planChart(data, { x: 'd', y: ['t'], split: 'all' })
    expect(all.kind === 'line' && all.lines.map(line => line.label)).toEqual(['01975 · Hamburg', '03987 · Potsdam'])
    const one = planChart(data, { x: 'd', y: ['t'], split: 'column:name' })
    expect(one.kind === 'line' && one.lines.map(line => line.label)).toEqual(['Hamburg', 'Potsdam'])
    expect(one).toMatchObject({ split: ['name'] })
    const none = planChart(data, { x: 'd', y: ['t'], split: 'none' })
    expect(none.kind === 'line' && none.lines).toHaveLength(1)
    // a column that is no text column, or the x axis itself, splits nothing
    expect(planChart(data, { x: 'name', type: 'bar', y: ['t'], split: 'column:name' })).toMatchObject({ category: ['name'] })
    expect(planChart(data, { x: 'd', y: ['t'], split: 'column:t' })).toMatchObject({ split: [] })
    const byName = planChart(data, { x: 'station_id', type: 'bar', y: ['t', 'rain'], split: 'all' })
    expect(byName).toMatchObject({ kind: 'bar', category: ['station_id', 'name'], categories: ['01975 · Hamburg', '03987 · Potsdam', '01975 · Hamburg', '03987 · Potsdam'] })
  })

  it('draws the type chosen: lines over a time, an integer or a number, points over a number, bars of any column', () => {
    expect(planChart(data, { type: 'line', x: 'year', y: ['t'] })).toMatchObject({ kind: 'line', x: { column: 'year', scale: 'value' } })
    expect(planChart(data, { type: 'line', x: 't', y: ['rain'], split: 'none' })).toMatchObject({ kind: 'line', x: { column: 't', scale: 'value' } })
    expect(planChart(data, { type: 'scatter', x: 't', y: ['rain'], split: 'none' })).toMatchObject({ kind: 'scatter', x: 't', series: [{ column: 'rain', points: [[1.5, 10], [2.5, 20], [3.5, 30], [4.5, 40]] }] })
    expect(planChart(data, { type: 'scatter', x: 'year', y: ['t'], split: 'none' })).toMatchObject({ kind: 'scatter', x: 'year' })
    expect(planChart(data, { type: 'bar', x: 'name', y: ['t', 'rain'], split: 'none' })).toMatchObject({ kind: 'bar', category: ['name'], series: [{ column: 't' }, { column: 'rain' }] })
    // a time or a number is an axis of bars as it is of lines: to scale, in the order of x
    expect(planChart(data, { type: 'bar', x: 'd', y: ['t'], split: 'none' })).toMatchObject({ kind: 'line', mark: 'bar', x: { column: 'd', scale: 'time' } })
    expect(planChart(data, { type: 'bar', x: 'year', y: ['t'], split: 'none' })).toMatchObject({ kind: 'line', mark: 'bar', x: { column: 'year', scale: 'value' } })
  })

  it('splits points as lines: a set for each value of the text columns', () => {
    const plan = planChart(data, { type: 'scatter', x: 't', y: ['rain'], split: 'column:name' })
    expect(plan.kind === 'scatter' && plan.series.map(set => set.label)).toEqual(['Hamburg', 'Potsdam'])
    expect(plan.kind === 'scatter' && plan.series[0]!.points).toEqual([[1.5, 10], [3.5, 30]])
  })

  it('says why the type cannot draw the column chosen: lines and points need a number on the x axis', () => {
    expect(planChart(data, { type: 'line', x: 'name', y: ['t'] })).toMatchObject({ kind: 'none', reason: 'x-line' })
    expect(planChart(data, { type: 'scatter', x: 'name', y: ['t'] })).toMatchObject({ kind: 'none', reason: 'x-scatter' })
    expect(planChart(data, { type: 'scatter', x: 'd', y: ['t'] })).toMatchObject({ kind: 'none', reason: 'x-scatter' })
    expect(planChart(data, { type: 'bar', x: 'name', y: ['t'] }).kind).toBe('bar')
  })

  it('draws several number columns as several lines, and keeps the units of each by its column', () => {
    const plan = planChart(data, { x: 'd', y: ['t', 'rain'], split: 'none' })
    expect(plan.kind === 'line' && plan.lines.map(line => line.column)).toEqual(['t', 'rain'])
  })

  it('leaves the x column out of the y columns, and a y that is no number', () => {
    expect(planChart(data, { x: 't', y: ['t', 'rain', 'name'], split: 'none' }).choice.y).toEqual(['rain'])
  })

  it('says why the chosen columns cannot be drawn', () => {
    expect(planChart(data, { x: 'd', y: [], split: 'none' })).toMatchObject({ kind: 'none', reason: 'no-y' })
    expect(planChart(data, { x: 'd', y: ['name'], split: 'none' })).toMatchObject({ kind: 'none', reason: 'no-y' })
    expect(planChart(input([['f', 'other'], ['t', 'number']], [[true, 1.5]]), { type: 'bar', x: 'f', y: ['t'] })).toMatchObject({ kind: 'none', reason: 'shape' })
    expect(planChart(input(columns, []), { x: 'd', y: ['t'] })).toMatchObject({ kind: 'none', reason: 'empty' })
  })

  it('draws a result the automatic choice has no chart for, once the reader chooses', () => {
    const two = input([['a', 'time'], ['b', 'time'], ['t', 'number']], [[day(1), day(2), 1]])
    expect(planChart(two).kind).toBe('none')
    expect(planChart(two, { x: 'a' }).kind).toBe('line')
    expect(planChart(two, { x: 'b' })).toMatchObject({ kind: 'line', x: { column: 'b' } })
    const texts = input([['a', 'text'], ['n', 'number'], ['m', 'number'], ['o', 'number']], [['x', 1.5, 2.5, 3.5]])
    expect(planChart(texts).kind).toBe('none')
    expect(planChart(texts, { type: 'bar', x: 'a', y: ['n', 'm'] })).toMatchObject({ kind: 'bar', series: [{ column: 'n' }, { column: 'm' }] })
  })

  it('keeps the parts of a partial choice that are not given at the automatic value', () => {
    expect(planChart(data, { x: 'year' }).choice).toEqual({ type: 'line', x: 'year', y: ['t', 'rain'], split: 'all' })
  })

  it('names the points of several number columns by the column, as lines are', () => {
    const plan = planChart(data, { type: 'scatter', x: 't', y: ['rain', 'year'], split: 'none' })
    expect(plan.kind === 'scatter' && plan.series.map(set => set.label)).toEqual(['rain', 'year'])
  })
})

describe('what a series is: its raw values, not the text they are joined into', () => {
  const columns: [string, ColumnKind][] = [['a', 'text'], ['b', 'text'], ['d', 'time'], ['t', 'number']]
  const labelsOf = (plan: ReturnType<typeof planChart>) => plan.kind === 'line' ? plan.lines.map(line => line.label) : plan.kind === 'bar' ? plan.categories : []

  it('keeps apart two values that join to the same text: a=\'x · y\', b=\'z\' and a=\'x\', b=\'y · z\'', () => {
    const plan = planChart(input(columns, [['x · y', 'z', day(1), 1], ['x', 'y · z', day(1), 2], ['x · y', 'z', day(2), 3], ['x', 'y · z', day(2), 4]]), { x: 'd', y: ['t'], split: 'all' })
    expect(plan.kind === 'line' && plan.lines).toHaveLength(2)
    expect(plan.kind === 'line' && plan.lines.map(line => line.points.length)).toEqual([2, 2])
    // told apart in the legend too
    expect(labelsOf(plan)).toEqual(['x · y · z', 'x · y · z (2)'])
  })

  it('gives each key a label of its own, also where a number that is free is a value some row has: z and z (2)', () => {
    const plan = planChart(input(columns, [['x · y', 'z', day(1), 1], ['x', 'y · z', day(1), 2], ['x · y', 'z (2)', day(1), 3], ['x', 'y · z (2)', day(1), 4]]), { x: 'd', y: ['t'], split: 'all' })
    const labels = labelsOf(plan)
    expect(labels).toEqual(['x · y · z', 'x · y · z (2)', 'x · y · z (2) (2)', 'x · y · z (2) (3)'])
    expect(new Set(labels).size).toBe(4)
    // the same key is the same label however often it comes
    const again = planChart(input(columns, [['a', 'b', day(1), 1], ['a', 'b', day(2), 2], ['a · b', '', day(1), 3]]), { x: 'd', y: ['t'], split: 'all' })
    expect(labelsOf(again)).toEqual(['a · b', 'a · b · '])
  })

  it('keeps apart a null and an empty text, and shows the null as the label it is given', () => {
    const data = input(columns, [[null, 'b', day(1), 1], ['', 'b', day(1), 2], [null, 'b', day(2), 3], ['', 'b', day(2), 4]])
    const plan = planChart({ ...data, nullLabel: '(no value)' }, { x: 'd', y: ['t'], split: 'column:a' })
    expect(plan.kind === 'line' && plan.lines.map(line => [line.label, line.points.length])).toEqual([['(no value)', 2], ['t', 2]])
    // an empty text has no name to show, and the line is the column's; a null with no language given is `(null)`
    expect(labelsOf(planChart(data, { x: 'd', y: ['t'], split: 'column:a' }))).toEqual(['(null)', 't'])
    // and two nulls of two columns are two nulls, not one text
    const both = planChart({ ...data, nullLabel: '(no value)' }, { x: 'd', y: ['t'], split: 'all' })
    expect(labelsOf(both)).toEqual(['(no value) · b', ' · b'])
  })

  it('gives a label that is the null label itself a number after it, and the same key one label', () => {
    const plan = planChart(input(columns, [[null, 'b', day(1), 1], ['(null)', 'b', day(1), 2], [null, 'b', day(2), 3]]), { x: 'd', y: ['t'], split: 'column:a' })
    expect(labelsOf(plan)).toEqual(['(null)', '(null) (2)'])
    expect(plan.kind === 'line' && plan.lines[0]!.points).toHaveLength(2)
  })

  it('keys the points of a scatter chart and the categories of bars the same way', () => {
    const data = input([['a', 'text'], ['b', 'text'], ['n', 'number'], ['m', 'number']], [['x · y', 'z', 1.5, 1], ['x', 'y · z', 2.5, 2], ['x · y', 'z', 3.5, 3]])
    const points = planChart(data, { type: 'scatter', x: 'n', y: ['m'], split: 'all' })
    expect(points.kind === 'scatter' && points.series.map(set => [set.label, set.points.length])).toEqual([['x · y · z', 2], ['x · y · z (2)', 1]])
    const bars = planChart(data, { type: 'bar', x: 'a', y: ['m'], split: 'all' })
    expect(bars.kind === 'bar' && bars.categories).toEqual(['x · y · z', 'x · y · z (2)', 'x · y · z'])
    // a bar with no value for its text is the null label
    const nulls = planChart({ ...input([['a', 'text'], ['m', 'number']], [[null, 1], ['', 2]]), nullLabel: '(no value)' })
    expect(nulls.kind === 'bar' && nulls.categories).toEqual(['(no value)', ''])
  })
})

describe('the number of series a chart draws', () => {
  const wide = Array.from({ length: MAX_LINES + 8 }, (_, index) => [`c${index}`, 'number'] as [string, ColumnKind])
  const data = input([['name', 'text'], ['d', 'time'], ...wide], [['a', day(1), ...wide.map((_, index) => index)], ['b', day(2), ...wide.map((_, index) => index)]])

  it.each(['line', 'bar', 'scatter'] as const)('draws the first MAX_LINES number columns of the y axis of %s, and says there were more', (type) => {
    const x = type === 'bar' ? 'name' : type === 'scatter' ? 'c0' : 'd'
    const y = wide.map(([name]) => name).filter(name => name !== x)
    const plan = planChart(data, { type, x, y, split: 'none' })
    const drawn = plan.kind === 'line' ? plan.lines.length : plan.kind === 'bar' || plan.kind === 'scatter' ? plan.series.length : 0
    expect(drawn).toBe(MAX_LINES)
    expect(plan).toMatchObject({ columnsTotal: y.length })
    // the choice keeps what was picked
    expect(plan.choice.y).toEqual(y)
  })

  it('says nothing of columns where the y axis has no more than it draws', () => {
    expect(planChart(data, { x: 'd', y: ['c0', 'c1'], split: 'none' })).toMatchObject({ columnsTotal: 2 })
  })
})

describe('what is capped', () => {
  it('draws every row of lines, bars over time and points: the result is not cut (GH-4664)', () => {
    const rows = Array.from({ length: 20_409 }, (_, index) => [index, index * 2])
    const points = planChart(input([['x', 'number'], ['y', 'number']], rows))
    expect(points).toMatchObject({ kind: 'scatter', rowsDrawn: 20_409, rowsTotal: 20_409 })
    expect(points.kind === 'scatter' && points.series[0]!.points).toHaveLength(20_409)
    const days = Array.from({ length: 20_409 }, (_, index) => [new Date(Date.UTC(1950, 0, 1 + index)).toISOString(), index])
    const lines = planChart(input([['timestamp', 'time'], ['t', 'number']], days))
    expect(lines.kind === 'line' && lines.lines[0]!.points).toHaveLength(20_409)
    const bars = planChart(input([['timestamp', 'time'], ['t', 'number']], days), { type: 'bar' })
    expect(bars).toMatchObject({ kind: 'line', mark: 'bar' })
    expect(bars.kind === 'line' && bars.lines[0]!.points).toHaveLength(20_409)
  })

  it('knows how many rows of the result are in hand, which is fewer until the chart has read them all', () => {
    expect(planChart(input([['x', 'number'], ['y', 'number']], [[1, 2]], 100_000))).toMatchObject({ rowsDrawn: 1, rowsTotal: 100_000 })
  })

  it('draws the first lines only, and says how many there are', () => {
    const rows = Array.from({ length: MAX_LINES + 5 }, (_, index) => [`s${index}`, day(1), index])
    const plan = planChart(input([['station_id', 'text'], ['d', 'time'], ['t', 'number']], rows))
    expect(plan).toMatchObject({ kind: 'line', linesTotal: MAX_LINES + 5 })
    expect(plan.kind === 'line' && plan.lines).toHaveLength(MAX_LINES)
    expect(plan.kind === 'line' && plan.lines[0]!.label).toBe('s0')
  })

  it('draws the first bars of a text column only, and says how many rows there are: a text is a label to be read', () => {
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

describe('the parameter a column is', () => {
  it.each([
    ['precipitation_height', 'precipitation_height'],
    ['"Precipitation_Height"', 'precipitation_height'],
    ['sum(precipitation_height)', 'precipitation_height'],
    ['round(avg(precipitation_height), 1)', 'precipitation_height'],
    ['precipitation_height * 25.4', null],
    ['a + b', null],
  ])('%s is %s', (column, parameter) => {
    expect(parameterOfColumn(column)).toBe(parameter)
  })
})

describe('the chart a result is by default: bars for sums, lines for the rest (GH-4664)', () => {
  const sums = new Set(['precipitation_height', 'sunshine_duration'])
  const withSums = (columns: [string, ColumnKind][], rows: unknown[][]): ChartInput => ({ ...input(columns, rows), sums })
  /** What is drawn: bars over an axis are a plan of lines with bars for a mark, which is what the stage tells */
  const drawn = (plan: ChartPlan) => plan.kind === 'line' ? plan.mark : plan.kind

  it('a time and a parameter that is a sum is bars on the time axis, one for each row', () => {
    const plan = planChart(withSums([['timestamp', 'time'], ['precipitation_height', 'number']], [[day(1), 0], [day(2), 12.5]]))
    expect(plan).toMatchObject({ kind: 'line', mark: 'bar', x: { column: 'timestamp', scale: 'time' }, lines: [{ column: 'precipitation_height', points: [[ms(1), 0], [ms(2), 12.5]] }] })
    expect(plan.choice).toMatchObject({ type: 'bar', x: 'timestamp', y: ['precipitation_height'] })
  })

  it('a time and any other parameter is lines, as it was', () => {
    const plan = planChart(withSums([['timestamp', 'time'], ['temperature_air_mean_2m', 'number']], [[day(1), 1], [day(2), 2]]))
    expect(drawn(plan)).toBe('line')
    expect(plan.choice.type).toBe('line')
  })

  it('knows a sum parameter through the functions that keep it: the sum, the mean or the largest of a rainfall', () => {
    for (const column of ['sum(precipitation_height)', 'round(avg(precipitation_height), 1)', 'max(precipitation_height)'])
      expect(drawn(planChart(withSums([['month', 'time'], [column, 'number']], [[day(1), 3]])))).toBe('bar')
  })

  it('is bars only where every number column drawn is a sum: a rainfall beside a temperature is lines', () => {
    expect(drawn(planChart(withSums([['timestamp', 'time'], ['precipitation_height', 'number'], ['temperature_air_mean_2m', 'number']], [[day(1), 1, 2]])))).toBe('line')
    expect(drawn(planChart(withSums([['timestamp', 'time'], ['precipitation_height', 'number'], ['sunshine_duration', 'number']], [[day(1), 1, 2]])))).toBe('bar')
  })

  it('is lines where a text column splits it by station: bars are one series, and lines are one for each station', () => {
    const plan = planChart(withSums([['station_id', 'text'], ['timestamp', 'time'], ['precipitation_height', 'number']], [['a', day(1), 1], ['b', day(1), 2]]))
    expect(drawn(plan)).toBe('line')
  })

  it('is lines where two rows share a time and nothing splits them: bars of them would stand on one another', () => {
    expect(drawn(planChart(withSums([['timestamp', 'time'], ['precipitation_height', 'number']], [[day(1), 1], [day(1), 2], [day(2), 3]])))).toBe('line')
    expect(drawn(planChart(withSums([['timestamp', 'time'], ['precipitation_height', 'number']], [[day(1), 1], [day(2), 2], [day(3), 3]])))).toBe('bar')
  })

  it('a first column of integers (a year) and a sum is bars on a value axis as well, and a column the query named itself is lines', () => {
    expect(planChart(withSums([['year', 'integer'], ['sum(precipitation_height)', 'number']], [[2019, 700], [2020, 650]]))).toMatchObject({ kind: 'line', mark: 'bar', x: { scale: 'value' }, lines: [{ points: [[2019, 700], [2020, 650]] }] })
    expect(drawn(planChart(withSums([['year', 'integer'], ['total', 'number']], [[2019, 700]])))).toBe('line')
  })

  it('is lines where the query read no parameter that sums, or none is known (the coverage not read, a name two datasets disagree on)', () => {
    const rows = [[day(1), 1], [day(2), 2]]
    expect(drawn(planChart(input([['timestamp', 'time'], ['precipitation_height', 'number']], rows)))).toBe('line')
    expect(drawn(planChart({ ...input([['timestamp', 'time'], ['precipitation_height', 'number']], rows), sums: new Set() }))).toBe('line')
  })

  it('two number columns and no time are points, a text column is bars over categories, and the reader\'s choice wins', () => {
    expect(drawn(planChart(withSums([['elevation', 'number'], ['precipitation_height', 'number']], [[1, 2]])))).toBe('scatter')
    expect(planChart(withSums([['name', 'text'], ['sum(precipitation_height)', 'number']], [['a', 2]]))).toMatchObject({ kind: 'bar', categories: ['a'] })
    const rows = [[day(1), 1], [day(2), 2]]
    expect(planChart(withSums([['timestamp', 'time'], ['precipitation_height', 'number']], rows), { type: 'line' })).toMatchObject({ kind: 'line', mark: 'line', choice: { type: 'line' } })
    expect(planChart(withSums([['timestamp', 'time'], ['temperature_air_mean_2m', 'number']], rows), { type: 'bar' })).toMatchObject({ kind: 'line', mark: 'bar' })
  })
})

describe('bars over a time or a number are in the order of x, whatever the order of the rows (a GROUP BY has none)', () => {
  it('sorts the bars of a shuffled result by time, and by year', () => {
    const shuffled = [[day(3), 3], [day(1), 1], [day(5), 5], [day(2), 2], [day(4), 4]]
    const plan = planChart(input([['d', 'time'], ['n', 'number']], shuffled), { type: 'bar' })
    expect(plan.kind === 'line' && plan.lines[0]!.points).toEqual([[ms(1), 1], [ms(2), 2], [ms(3), 3], [ms(4), 4], [ms(5), 5]])
    const years = planChart(input([['year', 'integer'], ['n', 'number']], [[2021, 1], [2019, 2], [2020, 3]]), { type: 'bar' })
    expect(years.kind === 'line' && years.lines[0]!.points.map(point => point[0])).toEqual([2019, 2020, 2021])
  })

  it('leaves a row with no time or number out, as lines do, and keeps the text of a category bar', () => {
    const plan = planChart({ ...input([['d', 'time'], ['t', 'number']], [[null, 1], [day(1), 2]]), nullLabel: '(no value)' }, { type: 'bar', x: 'd', y: ['t'] })
    expect(plan.kind === 'line' && plan.lines[0]!.points).toEqual([[ms(1), 2]])
  })
})

describe('what a pixel column of a long series shows', () => {
  // 20,409 daily values of a station, with the 312 mm of a flood day at row 19,000: far past the 5,000 rows the chart once stopped at
  const days = 20_409
  const spike = 19_000
  const rain = Array.from({ length: days }, (_, index) => index === spike ? 312 : (index * 7919) % 13 / 2)
  const daily = Array.from({ length: days }, (_, index) => index)

  it('keeps the highest value of every span, so that a peak 14,000 rows past the old cut is drawn', () => {
    const kept = thinIndices(daily, [rain], 1000)
    expect(kept).not.toBeNull()
    expect(kept!.length).toBeLessThanOrEqual(2 * 1000 + 2)
    expect(kept).toContain(spike)
    expect(kept!.map(index => rain[index])).toContain(312)
  })

  it('keeps the lowest value of every span too, in the order of the rows', () => {
    const values = Array.from({ length: 10_000 }, (_, index) => index === 4321 ? -40 : 5)
    const kept = thinIndices(values.map((_, index) => index), [values], 500)!
    expect(kept).toContain(4321)
    expect(kept).toEqual([...kept].sort((a, b) => a - b))
    expect(new Set(kept).size).toBe(kept.length)
  })

  it('keeps the peak of a span whose first row is a gap (ECharts\' minmax sampling starts a frame at its first row, which a null is not past)', () => {
    const values: (number | null)[] = Array.from<number | null>({ length: 4000 }).fill(1)
    for (let index = 0; index < values.length; index += 40)
      values[index] = null
    values[2013] = 99
    expect(thinIndices(values.map((_, index) => index), [values], 100)).toContain(2013)
  })

  it('cuts by where the rows are on x, not by how many there are: a stretch with no rows is a gap, and the rows after it are a span of their own', () => {
    // rows daily for 1,000 days, none for 3,000, then daily again: 10 spans of the x axis over 5,000 days
    const xs = [...Array.from({ length: 1000 }, (_, index) => index), ...Array.from({ length: 1000 }, (_, index) => 4000 + index)]
    const values = xs.map(x => x === 4500 ? 77 : x % 7)
    const kept = thinIndices(xs, [values], 10)!
    expect(kept).toContain(1500)
    // the spans the gap covers hold no row, so they keep none: nothing is bridged by rows that are not there
    expect(kept.filter(index => xs[index]! > 1000 && xs[index]! < 4000)).toEqual([])
  })

  it('thins a result in any order once it is sorted by x: a GROUP BY result in shuffled order has its peak in the thinned rows', () => {
    const rows = rain.map((value, index) => ({ d: new Date(Date.UTC(1971, 0, 1 + index)).toISOString(), n: value }))
    const shuffled = [...rows.filter((_, index) => index % 3 === 0), ...rows.filter((_, index) => index % 3 === 1).reverse(), ...rows.filter((_, index) => index % 3 === 2)]
    const plan = planChart(input([['d', 'time'], ['n', 'number']], shuffled.map(row => [row.d, row.n])), { type: 'line' })
    const points = plan.kind === 'line' ? plan.lines[0]!.points : []
    const times = points.map(point => point[0])
    expect(times).toEqual([...times].sort((a, b) => a - b))
    const kept = thinIndices(times, [points.map(point => point[1])], 900)!
    expect(kept.map(index => points[index]![1])).toContain(312)
  })

  it('keeps the first and the last row', () => {
    const values = Array.from({ length: 5000 }, (_, index) => index % 2 ? 5 : 1)
    const kept = thinIndices(values.map((_, index) => index), [values], 100)!
    expect(kept[0]).toBe(0)
    expect(kept.at(-1)).toBe(4999)
    // also where the ends are neither the lowest nor the highest of their span
    const ends = Array.from({ length: 5000 }, (_, index) => index === 0 ? 3 : index === 4999 ? 3 : index % 50 === 7 ? 9 : index % 50 === 8 ? 0 : 3)
    const keptEnds = thinIndices(ends.map((_, index) => index), [ends], 100)!
    expect(keptEnds[0]).toBe(0)
    expect(keptEnds.at(-1)).toBe(4999)
  })

  it('keeps a gap a gap: a null between values is kept, so the line breaks and a short gap is not bridged', () => {
    const values: (number | null)[] = Array.from<number | null>({ length: 4000 }).fill(2)
    values[1503] = null
    values[1504] = null
    values[1500] = 9
    values[1510] = 0
    const kept = thinIndices(values.map((_, index) => index), [values], 100)!
    // the first null of the stretch is kept, between the values of its span that come before and after it
    expect(kept).toContain(1503)
    expect(kept.filter(index => index > 1500 && index < 1510)).toEqual([1503])
    // two stretches in one span break in two places
    const twice: (number | null)[] = Array.from<number | null>({ length: 4000 }).fill(2)
    twice[1501] = null
    twice[1505] = null
    expect(thinIndices(twice.map((_, index) => index), [twice], 100)).toEqual(expect.arrayContaining([1501, 1505]))
  })

  it('keeps a span with no value as its first row, which is a gap in the line', () => {
    const values: (number | null)[] = [...Array.from<number | null>({ length: 100 }).fill(1), ...Array.from<number | null>({ length: 100 }).fill(null), ...Array.from<number | null>({ length: 100 }).fill(1)]
    const kept = thinIndices(values.map((_, index) => index), [values], 3)!
    expect(kept).toContain(100)
    expect(kept.filter(index => index >= 100 && index < 200)).toEqual([100])
  })

  it('keeps the extremes of each of several series together, so that they share their x (the lines of one result, bars of several columns)', () => {
    const a = Array.from({ length: 3000 }, (_, index) => index === 10 ? 50 : 1)
    const b = Array.from({ length: 3000 }, (_, index) => index === 2999 ? 70 : 2)
    const kept = thinIndices(a.map((_, index) => index), [a, b], 100)!
    expect(kept).toContain(10)
    expect(kept).toContain(2999)
  })

  it('keeps one value of a span for bars that stand on a baseline: the one that stands out of it, and no gap', () => {
    const kept = thinIndices(daily, [rain], 1000, 0)!
    expect(kept.length).toBeLessThanOrEqual(1002)
    expect(kept).toContain(19_000)
    // below the baseline as well as above it: both stand out, and a span that is the baseline alone keeps one value
    const mixed = [...Array.from<number>({ length: 100 }).fill(0), ...Array.from({ length: 100 }, (_, index) => index === 7 ? -5 : index === 50 ? 9 : 1)]
    expect(thinIndices(mixed.map((_, index) => index), [mixed], 2, 0)).toEqual([0, 107, 150, 199])
    const gaps: (number | null)[] = [...Array.from<number | null>({ length: 100 }).fill(4), null, ...Array.from<number | null>({ length: 100 }).fill(4)]
    expect(thinIndices(gaps.map((_, index) => index), [gaps], 1, 0)!.includes(100)).toBe(false)
  })

  it('leaves a series that has no more rows than the spans can hold alone: nothing is thinned', () => {
    expect(thinIndices(Array.from({ length: 1000 }, (_, index) => index), [Array.from<number | null>({ length: 1000 }).fill(1)], 1000)).toBeNull()
    expect(thinIndices(Array.from({ length: 1900 }, (_, index) => index), [Array.from({ length: 1900 }, (_, index) => index)], 1000)).toBeNull()
    expect(thinIndices([], [[]], 100)).toBeNull()
  })
})
