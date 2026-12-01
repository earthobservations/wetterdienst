import type { EChartsCoreOption } from 'echarts/core'
import type { ChartTheme } from './chart-theme'
import type { ChartPlan } from './query-chart'
import { seriesColour } from './explorer-model'
import { axisName } from './query-chart'

// The ECharts option of the chart of a result (GH-4554): what `planChart` says, drawn in the colours of the page's chart theme (light or
// dark, as the Explorer's charts have it), as SVG, with no animation, in UTC. Nothing here fetches: the points are those of the plan.

const FONT_FAMILY = 'Arial, sans-serif'
const FONT_SIZE = 12

export interface QueryChartContext {
  theme: ChartTheme
  /** The units of the parameters of the tables the query read, by parameter name (`unitOfColumn` tells which columns have one) */
  units: Readonly<Record<string, string>>
  /** The language to format numbers in: a tag the browser has data for (`useFormatLanguage`) */
  formatLanguage: string
}

/** The option of a plan that is a chart, or null for one that is none */
export function buildQueryChartOption(plan: ChartPlan, context: QueryChartContext): EChartsCoreOption | null {
  if (plan.kind === 'none')
    return null
  const { theme, units, formatLanguage } = context
  const dark = theme.dark
  const muted = theme.textMuted
  const axisLabel = { color: muted, fontSize: FONT_SIZE, fontFamily: FONT_FAMILY, hideOverlap: true }
  const nameStyle = { color: theme.text, fontSize: FONT_SIZE, fontFamily: FONT_FAMILY }
  const grid = { left: 12, right: 24, top: 40, bottom: 28, containLabel: true }
  const splitLine = { show: true, lineStyle: { color: theme.grid, width: 1 } }
  const axisLine = { show: true, lineStyle: { color: theme.axis } }
  const number = new Intl.NumberFormat(formatLanguage, { maximumFractionDigits: 6 })
  const valueAxis = (name: string) => ({
    type: 'value' as const,
    scale: true,
    name,
    nameLocation: 'end' as const,
    nameGap: 12,
    nameTextStyle: { ...nameStyle, align: 'left' as const },
    axisLine: { show: false },
    axisTick: { show: false },
    splitLine,
    axisLabel: { ...axisLabel, formatter: (value: number) => number.format(value) },
  })
  const base = {
    animation: false,
    useUTC: true,
    backgroundColor: 'transparent',
    textStyle: { fontFamily: FONT_FAMILY, color: theme.text },
  }
  const legend = (names: string[]) => names.length > 1
    ? { show: true, type: 'scroll' as const, top: 0, left: 8, right: 8, textStyle: { color: theme.text, fontSize: FONT_SIZE, fontFamily: FONT_FAMILY }, pageIconColor: theme.text, pageTextStyle: { color: theme.text }, data: names }
    : { show: false }

  if (plan.kind === 'line') {
    const several = plan.y.length > 1
    // one number column names the y axis (with its unit); several share an axis the legend names the lines of
    const yName = several ? '' : axisName(plan.y[0]!, units)
    const names = plan.lines.map(line => several ? [line.series, axisName(line.column, units)].filter(Boolean).join(' · ') : line.label)
    return {
      ...base,
      legend: legend(names),
      grid: { ...grid, top: names.length > 1 ? 64 : 40 },
      xAxis: {
        type: plan.x.scale,
        name: plan.x.column,
        nameLocation: 'middle',
        nameGap: 28,
        nameTextStyle: nameStyle,
        axisLine,
        axisTick: { show: true, lineStyle: { color: theme.axis } },
        splitLine: { show: false },
        // the axis of integers (years) runs from the first to the last of them, so that no year is drawn that the result has no row of
        ...(plan.x.scale === 'value' ? { scale: true, minInterval: 1, min: 'dataMin', max: 'dataMax' } : {}),
        axisLabel: { ...axisLabel, ...(plan.x.scale === 'value' ? { formatter: (value: number) => String(value) } : {}) },
      },
      yAxis: valueAxis(yName),
      series: plan.lines.map((line, index) => ({
        type: 'line',
        name: names[index],
        data: line.points,
        showSymbol: line.points.length <= 60,
        symbolSize: 5,
        lineStyle: { width: 2, color: seriesColour(index, dark) },
        itemStyle: { color: seriesColour(index, dark) },
        silent: true,
        animation: false,
      })),
    }
  }
  // a number column's name for the legend, with its unit
  const several = plan.series.length > 1
  if (plan.kind === 'bar') {
    const names = plan.series.map(item => axisName(item.column, units))
    return {
      ...base,
      legend: legend(names),
      grid: { ...grid, top: names.length > 1 ? 64 : 40, bottom: 44 },
      xAxis: {
        type: 'category',
        data: plan.categories,
        name: plan.category.join(' · '),
        nameLocation: 'middle',
        nameGap: 34,
        nameTextStyle: nameStyle,
        axisLine,
        axisTick: { show: false },
        axisLabel: { ...axisLabel, interval: 'auto', rotate: plan.categories.length > 8 ? 40 : 0 },
      },
      yAxis: { ...valueAxis(several ? '' : names[0]!), scale: false },
      series: plan.series.map((item, index) => ({ type: 'bar', name: names[index], data: item.values, itemStyle: { color: seriesColour(index, dark) }, silent: true, animation: false })),
    }
  }
  const columnsDrawn = new Set(plan.series.map(item => item.column)).size
  const names = plan.series.map(item => columnsDrawn > 1 ? [item.series, axisName(item.column, units)].filter(Boolean).join(' · ') : item.label)
  return {
    ...base,
    legend: legend(names),
    grid: { ...grid, top: names.length > 1 ? 64 : 40, bottom: 44 },
    xAxis: { ...valueAxis(''), name: axisName(plan.x, units), nameLocation: 'middle', nameGap: 30, nameTextStyle: nameStyle, axisLine, splitLine: { show: false } },
    yAxis: valueAxis(columnsDrawn > 1 ? '' : axisName(plan.series[0]!.column, units)),
    series: plan.series.map((item, index) => ({ type: 'scatter', name: names[index], data: item.points, symbolSize: 6, itemStyle: { color: seriesColour(index, dark), opacity: 0.8 }, silent: true, animation: false })),
  }
}
