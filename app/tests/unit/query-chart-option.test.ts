import { describe, expect, it } from 'vitest'
import { EMPTY_CHART_THEME } from '../../app/utils/chart-theme'
import { planChart } from '../../app/utils/query-chart'
import { buildQueryChartOption, CANVAS_ABOVE, elementsOf, escapeHtml, isThinned, rendererFor, thinLines, tooltipHtml } from '../../app/utils/query-chart-option'

// The option of the chart of a result (GH-4554): the plan's lines, bars or points in the page's chart colours, with the columns and their
// units on the axes.

const theme = { ...EMPTY_CHART_THEME, text: 'rgb(1, 1, 1)', textMuted: 'rgb(2, 2, 2)', grid: 'rgb(3, 3, 3)', axis: 'rgb(4, 4, 4)' }
const context = { theme, units: { temperature_air_mean_2m: '°C' }, formatLanguage: 'en-GB' }
const day = (n: number) => `2020-01-${String(n).padStart(2, '0')}T00:00:00.000000+00:00`

describe('the option of a chart', () => {
  it('is none for a result that has no chart', () => {
    expect(buildQueryChartOption(planChart({ columns: ['a'], types: ['text'], rows: [{ a: 'x' }], total: 1 }), context)).toBeNull()
  })

  it('draws lines over time in UTC with no animation, the unit on the y axis of the one column it draws', () => {
    const plan = planChart({ columns: ['d', 'temperature_air_mean_2m'], types: ['time', 'number'], rows: [{ d: day(1), temperature_air_mean_2m: 1 }, { d: day(2), temperature_air_mean_2m: 2 }], total: 2 })
    const option = buildQueryChartOption(plan, context) as Record<string, any>
    expect(option).toMatchObject({ animation: false, useUTC: true })
    expect(option.xAxis).toMatchObject({ type: 'time', name: 'd' })
    expect(option.yAxis.name).toBe('temperature_air_mean_2m (°C)')
    expect(option.series).toHaveLength(1)
    expect(option.series[0]).toMatchObject({ type: 'line', data: [[Date.UTC(2020, 0, 1), 1], [Date.UTC(2020, 0, 2), 2]] })
    expect(option.legend.show).toBe(false)
  })

  it('has the colours of the theme, and other series colours on the dark page', () => {
    const rows = [{ s: 'a', d: day(1), t: 1 }, { s: 'b', d: day(1), t: 2 }]
    const plan = planChart({ columns: ['s', 'd', 't'], types: ['text', 'time', 'number'], rows, total: 2 })
    const light = buildQueryChartOption(plan, context) as Record<string, any>
    const dark = buildQueryChartOption(plan, { ...context, theme: { ...theme, dark: true } }) as Record<string, any>
    expect(light.legend.show).toBe(true)
    expect(light.yAxis.splitLine.lineStyle.color).toBe('rgb(3, 3, 3)')
    expect(light.series.map((item: any) => item.name)).toEqual(['a', 'b'])
    expect(light.series[0].lineStyle.color).not.toBe(light.series[1].lineStyle.color)
    expect(dark.series[1].lineStyle.color).toBeTypeOf('string')
  })

  it('names the lines of several columns by the column and its unit, and gives the shared axis no name', () => {
    const plan = planChart({ columns: ['d', 'temperature_air_mean_2m', 'rain'], types: ['time', 'number', 'number'], rows: [{ d: day(1), temperature_air_mean_2m: 1, rain: 2 }], total: 1 })
    const option = buildQueryChartOption(plan, context) as Record<string, any>
    expect(option.series.map((item: any) => item.name)).toEqual(['temperature_air_mean_2m (°C)', 'rain'])
    expect(option.yAxis.name).toBe('')
  })

  it('draws the integers as a value axis whose ticks are whole', () => {
    const plan = planChart({ columns: ['year', 'mean_temp'], types: ['integer', 'number'], rows: [{ year: 2019, mean_temp: 9 }, { year: 2020, mean_temp: 10 }], total: 2 })
    const option = buildQueryChartOption(plan, context) as Record<string, any>
    expect(option.xAxis).toMatchObject({ type: 'value', name: 'year', minInterval: 1, min: 'dataMin', max: 'dataMax' })
    expect(option.xAxis.axisLabel.formatter(2020)).toBe('2020')
    expect(option.yAxis.name).toBe('mean_temp')
  })

  it('draws bars and points with their columns on the axes', () => {
    const bars = buildQueryChartOption(planChart({ columns: ['name', 'avg(temperature_air_mean_2m)'], types: ['text', 'number'], rows: [{ 'name': 'a', 'avg(temperature_air_mean_2m)': 3 }], total: 1 }), context) as Record<string, any>
    expect(bars.xAxis).toMatchObject({ type: 'category', data: ['a'], name: 'name' })
    expect(bars.yAxis.name).toBe('avg(temperature_air_mean_2m) (°C)')
    expect(bars.series[0]).toMatchObject({ type: 'bar', data: [3] })
    const points = buildQueryChartOption(planChart({ columns: ['x', 'y'], types: ['number', 'number'], rows: [{ x: 1.5, y: 2.5 }], total: 1 }), context) as Record<string, any>
    expect(points.series[0]).toMatchObject({ type: 'scatter', data: [[1.5, 2.5]] })
    expect(points.xAxis.name).toBe('x')
    expect(points.yAxis.name).toBe('y')
  })
})

describe('every row is drawn, thinned to the width (GH-4664)', () => {
  const units = { precipitation_height: 'mm' }
  const days = 20_409
  const spike = 19_000
  const start = Date.UTC(1950, 0, 1)
  const rows = Array.from({ length: days }, (_, index) => ({ timestamp: new Date(start + index * 86_400_000).toISOString(), precipitation_height: index === spike ? 312 : (index * 7919) % 13 / 2 }))
  const input = { columns: ['timestamp', 'precipitation_height'], types: ['time', 'number'] as ('time' | 'number')[], rows, total: days, sums: new Set(['precipitation_height']) }

  it('draws the 312 mm of a bar chart of 20,409 days as bars on a time axis, thinned to the width of the chart', () => {
    const plan = planChart(input)
    expect(plan).toMatchObject({ kind: 'line', mark: 'bar', x: { scale: 'time' } })
    const option = buildQueryChartOption(plan, { ...context, units, width: 900 }) as Record<string, any>
    expect(option.xAxis.type).toBe('time')
    expect(option.series[0].type).toBe('bar')
    const data = option.series[0].data as [number, number][]
    // one bar for each pixel column, the one that stands out (two ends besides): no two bars of a pixel for a hover to choose between
    expect(data.length).toBeLessThanOrEqual(902)
    expect(data).toContainEqual([start + spike * 86_400_000, 312])
    // to scale: each bar is where its day is, and a bar is a pixel wide at least
    expect(data.map(point => point[0])).toEqual(data.map(point => point[0]).sort((a, b) => a - b))
    expect(option.series[0].barMinWidth).toBe(1)
    expect(option.tooltip.axisPointer.type).toBe('line')
    expect(isThinned(plan, 900)).toBe(true)
    expect(isThinned(plan, 20_000)).toBe(false)
  })

  it('thins a plan once for a width: the option and the note share it, and a resize to the same width costs nothing', () => {
    const plan = planChart(input, { type: 'line' })
    if (plan.kind !== 'line')
      throw new Error('lines')
    const first = thinLines(plan, 900)
    expect(thinLines(plan, 900)).toBe(first)
    buildQueryChartOption(plan, { ...context, units, width: 900 })
    isThinned(plan, 900)
    expect(thinLines(plan, 900)).toBe(first)
    expect(thinLines(plan, 500)).not.toBe(first)
  })

  it('draws every row where there is no width to thin to, and the 312 mm of a line chart as well', () => {
    const plan = planChart(input, { type: 'line' })
    const whole = buildQueryChartOption(plan, { ...context, units }) as Record<string, any>
    expect(whole.series[0].data).toHaveLength(days)
    const thin = buildQueryChartOption(plan, { ...context, units, width: 700 }) as Record<string, any>
    expect(thin.series[0].data.length).toBeLessThanOrEqual(1402)
    expect(thin.series[0].data).toContainEqual([start + spike * 86_400_000, 312])
    // the rows are in time order, and none is an average
    const times = thin.series[0].data.map((point: number[]) => point[0])
    expect(times).toEqual([...times].sort((a: number, b: number) => a - b))
    const all = new Map<number, number>((whole.series[0].data as [number, number][]).map(([at, value]) => [at, value]))
    for (const [at, value] of thin.series[0].data as [number, number][])
      expect(all.get(at)).toBe(value)
  })

  it('keeps the same x for the lines of one result, so that a hover finds both: the highest and the lowest temperature of 20,000 days', () => {
    const wave = (index: number) => 9 + 9 * Math.sin(index / 58)
    const temps = Array.from({ length: 20_000 }, (_, index) => ({ d: new Date(start + index * 86_400_000).toISOString(), max: wave(index) + 5 + (index === 15_000 ? 20 : 0), min: wave(index) - 5 - (index === 12_345 ? 20 : 0) }))
    const plan = planChart({ columns: ['d', 'max', 'min'], types: ['time', 'number', 'number'], rows: temps, total: temps.length })
    const option = buildQueryChartOption(plan, { ...context, width: 900 }) as Record<string, any>
    const [highest, lowest] = option.series.map((item: { data: [number, number][] }) => item.data)
    expect(highest.length).toBeLessThanOrEqual(1802)
    // the same x for both lines: the thinning of one is the thinning of the other, so an x that has one line has the other
    expect(lowest.map((point: number[]) => point[0])).toEqual(highest.map((point: number[]) => point[0]))
    // and each line keeps what stands out of it
    expect(highest.map((point: number[]) => point[1])).toContain(wave(15_000) + 25)
    expect(lowest.map((point: number[]) => point[1])).toContain(wave(12_345) - 25)
    // the axis tooltip of any x shows both, the rows of the result at that x
    const html = option.tooltip.formatter(option.series.map((item: { data: [number, number][] }, seriesIndex: number) => ({ seriesIndex, value: item.data[10], color: '#000' })))
    expect(html).toContain('max')
    expect(html).toContain('min')
  })

  it('thins lines that do not share their x each on its own, and the stations of one x together', () => {
    const rowsOf = (station: string, step: number) => Array.from({ length: 6000 }, (_, index) => ({ station, d: new Date(start + index * step).toISOString(), t: index % 17 }))
    const plan = planChart({ columns: ['station', 'd', 't'], types: ['text', 'time', 'number'], rows: [...rowsOf('a', 86_400_000), ...rowsOf('b', 86_400_000), ...rowsOf('c', 43_200_000)], total: 18_000 })
    const option = buildQueryChartOption(plan, { ...context, width: 600 }) as Record<string, any>
    const [a, b, c] = option.series.map((item: { data: [number, number][] }) => item.data.map(point => point[0]))
    expect(a).toEqual(b)
    expect(c).not.toEqual(a)
  })

  it('draws a result that has no more rows than pixels as it is, and thins no points', () => {
    const few = planChart({ ...input, rows: rows.slice(0, 100) })
    const option = buildQueryChartOption(few, { ...context, units, width: 900 }) as Record<string, any>
    expect(option.series[0].data).toHaveLength(100)
    expect(isThinned(few, 900)).toBe(false)
    const points = planChart({ columns: ['x', 'y'], types: ['number', 'number'], rows: Array.from({ length: 6000 }, (_, index) => ({ x: index, y: index })), total: 6000 })
    const scatter = buildQueryChartOption(points, { ...context, width: 300 }) as Record<string, any>
    expect(scatter.series[0].data).toHaveLength(6000)
    expect(scatter.series[0]).toMatchObject({ type: 'scatter', large: true })
    expect(isThinned(points, 300)).toBe(false)
  })

  it('draws on canvas where there are many elements, and as SVG where there are few', () => {
    const many = buildQueryChartOption(planChart({ columns: ['x', 'y'], types: ['number', 'number'], rows: Array.from({ length: CANVAS_ABOVE + 1 }, (_, index) => ({ x: index, y: index })), total: CANVAS_ABOVE + 1 }), context)
    expect(elementsOf(many)).toBe(CANVAS_ABOVE + 1)
    expect(rendererFor(many)).toBe('canvas')
    const few = buildQueryChartOption(planChart({ columns: ['x', 'y'], types: ['number', 'number'], rows: Array.from({ length: CANVAS_ABOVE }, (_, index) => ({ x: index, y: index })), total: CANVAS_ABOVE }), context)
    expect(rendererFor(few)).toBe('svg')
    expect(rendererFor(null)).toBe('svg')
    // the whole 20,409 days thinned to a chart's width are SVG, which the width keeps small
    const thinned = buildQueryChartOption(planChart(input), { ...context, units, width: 900 })
    expect(rendererFor(thinned)).toBe('svg')
  })
})

describe('the tooltip of a chart (GH-4664)', () => {
  type Format = (params: unknown) => string
  const formatterOf = (option: unknown) => (option as { tooltip: { formatter: Format } }).tooltip.formatter
  const units = { temperature_air_mean_2m: '°C', precipitation_height: 'mm' }

  it('shows the moment of a line, and the name and the value with its unit of each line, in the colour of the line', () => {
    const plan = planChart({ columns: ['d', 'temperature_air_mean_2m'], types: ['time', 'number'], rows: [{ d: day(1), temperature_air_mean_2m: 1.5 }, { d: day(2), temperature_air_mean_2m: -2 }], total: 2 })
    const option = buildQueryChartOption(plan, { ...context, units, noValue: '(no value)' }) as Record<string, any>
    expect(option.tooltip).toMatchObject({ trigger: 'axis', confine: true, enterable: true, backgroundColor: '', borderColor: 'rgb(4, 4, 4)' })
    expect(option.tooltip.axisPointer.type).toBe('line')
    const html = formatterOf(option)([{ seriesIndex: 0, value: [Date.UTC(2020, 0, 2), -2], color: '#123456' }])
    expect(html).toContain('2 Jan 2020')
    expect(html).toContain('temperature_air_mean_2m')
    expect(html).toContain('-2 °C')
    expect(html).toContain('background:#123456')
    expect(html).not.toContain('UTC')
  })

  it('tells the time of day, in UTC, where a moment has one', () => {
    const plan = planChart({ columns: ['d', 'temperature_air_mean_2m'], types: ['time', 'number'], rows: [{ d: '2020-01-01T13:00:00.000000+00:00', temperature_air_mean_2m: 1 }], total: 1 })
    const option = buildQueryChartOption(plan, { ...context, units })
    expect(formatterOf(option)([{ seriesIndex: 0, value: [Date.UTC(2020, 0, 1, 13), 1], color: '#000' }])).toContain('13:00 UTC')
  })

  it('writes the value of a gap as the no-value text, and a year as the year', () => {
    const plan = planChart({ columns: ['year', 'm'], types: ['integer', 'number'], rows: [{ year: 2019, m: 1 }, { year: 2020, m: null }], total: 2 })
    const option = buildQueryChartOption(plan, { ...context, noValue: '(no value)' })
    const html = formatterOf(option)([{ seriesIndex: 0, value: [2020, null], color: '#000' }])
    expect(html).toContain('2020')
    expect(html).toContain('(no value)')
  })

  it('shows a bar on a time axis as a line is shown: the day, the column and the value with its unit, with a line under it', () => {
    const plan = planChart({ columns: ['d', 'precipitation_height'], types: ['time', 'number'], rows: [{ d: day(1), precipitation_height: 312 }], total: 1, sums: new Set(['precipitation_height']) })
    const option = buildQueryChartOption(plan, { ...context, units }) as Record<string, any>
    expect(option.tooltip.axisPointer.type).toBe('line')
    const html = formatterOf(option)([{ seriesIndex: 0, value: [Date.UTC(2020, 0, 1), 312], color: '#000' }])
    expect(html).toContain('1 Jan 2020')
    expect(html).toContain('precipitation_height')
    expect(html).toContain('312 mm')
    expect(formatterOf(option)([{ seriesIndex: 0, value: [Date.UTC(2020, 0, 1), null], color: '#000' }])).toContain('–')
  })

  it('shows a bar of a text by its category, the column and the value with its unit, with a shadow under it', () => {
    const plan = planChart({ columns: ['name', 'precipitation_height'], types: ['text', 'number'], rows: [{ name: 'Potsdam', precipitation_height: 312 }], total: 1 })
    const option = buildQueryChartOption(plan, { ...context, units }) as Record<string, any>
    expect(option.tooltip.axisPointer.type).toBe('shadow')
    const html = formatterOf(option)([{ seriesIndex: 0, name: 'Potsdam', value: 312, color: '#000' }])
    expect(html).toContain('Potsdam')
    expect(html).toContain('312 mm')
    expect(formatterOf(option)([{ seriesIndex: 0, name: 'Potsdam', value: null, color: '#000' }])).toContain('–')
  })

  it('shows a point by both of its values with their units, one point at a time', () => {
    const plan = planChart({ columns: ['temperature_air_mean_2m', 'precipitation_height'], types: ['number', 'number'], rows: [{ temperature_air_mean_2m: 12.5, precipitation_height: 3 }], total: 1 })
    const option = buildQueryChartOption(plan, { ...context, units }) as Record<string, any>
    expect(option.tooltip.trigger).toBe('item')
    const html = formatterOf(option)({ seriesIndex: 0, value: [12.5, 3], color: '#000' })
    expect(html).toContain('12.5 °C')
    expect(html).toContain('3 mm')
    expect(html).toContain('temperature_air_mean_2m')
  })

  it('formats numbers in the language of the page', () => {
    const plan = planChart({ columns: ['x', 'y'], types: ['number', 'number'], rows: [{ x: 1, y: 1234.5 }], total: 1 })
    const html = formatterOf(buildQueryChartOption(plan, { ...context, formatLanguage: 'de-DE' }))({ seriesIndex: 0, value: [1, 1234.5], color: '#000' })
    expect(html).toContain('1.234,5')
  })

  it('draws the series so that they can be hovered: none is silent', () => {
    const lines = buildQueryChartOption(planChart({ columns: ['d', 't'], types: ['time', 'number'], rows: [{ d: day(1), t: 1 }], total: 1 }), context) as Record<string, any>
    const bars = buildQueryChartOption(planChart({ columns: ['n', 't'], types: ['text', 'number'], rows: [{ n: 'a', t: 1 }], total: 1 }), context) as Record<string, any>
    const points = buildQueryChartOption(planChart({ columns: ['x', 't'], types: ['number', 'number'], rows: [{ x: 1, t: 1 }], total: 1 }), context) as Record<string, any>
    for (const option of [lines, bars, points])
      expect(option.series.some((item: { silent?: boolean }) => item.silent)).toBe(false)
  })
})

describe('the text of a tooltip is escaped: the names and values are the reader\'s SQL\'s', () => {
  const hostile = '<img src=x onerror=alert(1)> & "quoted" \'single\''

  it('escapes the five characters of markup', () => {
    expect(escapeHtml(hostile)).toBe('&lt;img src=x onerror=alert(1)&gt; &amp; &quot;quoted&quot; &#39;single&#39;')
    expect(escapeHtml('plain 12.5 °C')).toBe('plain 12.5 °C')
  })

  it('writes the title, the names, the values and the colours as text', () => {
    const html = tooltipHtml(hostile, [{ name: hostile, value: hostile, colour: `red;" onmouseover="alert(1)` }, { name: 'b', value: '1' }])
    expect(html).not.toContain('<img')
    expect(html).not.toMatch(/onmouseover="/)
    expect(html.match(/&lt;img/g)).toHaveLength(3)
    // the one tag the tooltip has of its own is its structure
    expect([...html.matchAll(/<(\w+)/g)].map(match => match[1])).toEqual(['div', 'div', 'div', 'span', 'span', 'span', 'div', 'span', 'span'])
  })

  it('escapes a column that is called as markup, in a chart as in the tooltip', () => {
    const plan = planChart({ columns: ['d', hostile], types: ['time', 'number'], rows: [{ d: day(1), [hostile]: 1 }], total: 1 })
    const option = buildQueryChartOption(plan, context) as Record<string, any>
    const html = option.tooltip.formatter([{ seriesIndex: 0, value: [Date.UTC(2020, 0, 1), 1], color: '#000' }])
    expect(html).not.toContain('<img')
    expect(html).toContain('&lt;img')
  })

  it('escapes a category of bars that is a text of the data', () => {
    const plan = planChart({ columns: ['name', 'n'], types: ['text', 'number'], rows: [{ name: hostile, n: 1 }], total: 1 })
    const option = buildQueryChartOption(plan, context) as Record<string, any>
    const html = option.tooltip.formatter([{ seriesIndex: 0, name: hostile, value: 1, color: '#000' }])
    expect(html).not.toContain('<img')
  })
})
