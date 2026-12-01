import { describe, expect, it } from 'vitest'
import { EMPTY_CHART_THEME } from '../../app/utils/chart-theme'
import { planChart } from '../../app/utils/query-chart'
import { buildQueryChartOption } from '../../app/utils/query-chart-option'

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
