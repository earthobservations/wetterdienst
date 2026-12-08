import type { EChartsCoreOption } from 'echarts/core'
import type { ChartTheme } from './chart-theme'
import type { ChartPlan } from './query-chart'
import { seriesColour } from './explorer-model'
import { momentLabel } from './explorer-option'
import { axisName, thinIndices, unitOfColumn } from './query-chart'

// The ECharts option of the chart of a result (GH-4554): what `planChart` says, drawn in the colours of the page's chart theme (light or
// dark, as the Explorer's charts have it), with no animation, in UTC. Nothing here fetches: the points are those of the plan.
//
// Every row of the plan is drawn (GH-4664). Lines and bars over time or numbers are thinned to what the chart's width can show, each pixel
// column keeping its extremes (`thinIndices`, once for each plan and width: `thinLines`), so that a peak among 20,000 rows is still there;
// points are all drawn.
// What has many elements is drawn on canvas (`rendererFor`), the rest as SVG: neither needs `eval`. A hover shows the values of the
// point under it, the real ones (a thinned row is a row of the result, never an average), in a tooltip whose text is escaped: the names
// and the values are the reader's SQL's.

const FONT_FAMILY = 'Arial, sans-serif'
const FONT_SIZE = 12
const DAY = 86_400_000

/** More elements than this are drawn on canvas, which an SVG of that many nodes is slow to move for */
export const CANVAS_ABOVE = 3000

export interface QueryChartContext {
  theme: ChartTheme
  /** The units of the parameters of the tables the query read, by parameter name (`unitOfColumn` tells which columns have one) */
  units: Readonly<Record<string, string>>
  /** The language to format numbers in: a tag the browser has data for (`useFormatLanguage`) */
  formatLanguage: string
  /** The width of the chart in pixels, which lines and bars are thinned to; none, nothing is thinned */
  width?: number
  /** What a value that is null is called in the tooltip, in the reader's language */
  noValue?: string
}

const ESCAPES: Record<string, string> = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', '\'': '&#39;' }

/** Text as it is written into the tooltip's HTML: the names and values are the reader's, and are never markup */
export function escapeHtml(text: string): string {
  return text.replace(/[&<>"']/g, char => ESCAPES[char]!)
}

export interface TooltipRow {
  name: string
  value: string
  /** The colour of the series, as the legend has it: none for a row of no series */
  colour?: string
}

/** The HTML of a tooltip: a title and a row for each value, with the name, the value and its unit, all escaped */
export function tooltipHtml(title: string, rows: readonly TooltipRow[]): string {
  const lines = rows.map((row) => {
    const swatch = row.colour ? `<span class="qc-tip-swatch" style="background:${escapeHtml(row.colour)}"></span>` : ''
    return `<div class="qc-tip-row">${swatch}<span class="qc-tip-name">${escapeHtml(row.name)}</span><span class="qc-tip-value">${escapeHtml(row.value)}</span></div>`
  })
  return `<div class="qc-tip"><div class="qc-tip-title">${escapeHtml(title)}</div>${lines.join('')}</div>`
}

/** What an option draws as elements: the points and bars of its series */
export function elementsOf(option: EChartsCoreOption | null): number {
  const series = (option as { series?: { data?: unknown[] }[] } | null)?.series ?? []
  return series.reduce((sum, item) => sum + (item.data?.length ?? 0), 0)
}

/** The renderer an option is drawn with: SVG, and canvas where there are many elements */
export function rendererFor(option: EChartsCoreOption | null): 'svg' | 'canvas' {
  return elementsOf(option) > CANVAS_ABOVE ? 'canvas' : 'svg'
}

type LinePlan = Extract<ChartPlan, { kind: 'line' }>
interface Thinned {
  /** The points of each line, thinned where there are more rows than pixels */
  data: [number, number | null][][]
  thinned: boolean
}

/** The last thinning of each plan, for its width: a resize that ends where it began, and the option and the note, thin once */
const thinnedLast = new WeakMap<LinePlan, { width: number | undefined, result: Thinned }>()

/**
 * The points of the lines of a plan as the chart of that width draws them. Lines that share their x (the columns of one result, the
 * lines of the stations that report at the same times) are thinned together, so that each keeps the same x and a tooltip over an x finds
 * all of them; bars stand on 0 and keep what stands out of it.
 */
export function thinLines(plan: LinePlan, width: number | undefined): Thinned {
  const last = thinnedLast.get(plan)
  if (last && last.width === width)
    return last.result
  const data = plan.lines.map(line => line.points)
  let thinned = false
  if (width && width > 0) {
    const groups: number[][] = []
    for (const [index, line] of plan.lines.entries()) {
      const group = groups.find(members => sameX(plan.lines[members[0]!]!.points, line.points))
      if (group)
        group.push(index)
      else
        groups.push([index])
    }
    for (const members of groups) {
      const points = plan.lines[members[0]!]!.points
      const kept = thinIndices(points.map(point => point[0]), members.map(index => plan.lines[index]!.points.map(point => point[1])), width, plan.mark === 'bar' ? 0 : undefined)
      if (!kept)
        continue
      thinned = true
      for (const index of members)
        data[index] = kept.map(at => plan.lines[index]!.points[at]!)
    }
  }
  const result = { data, thinned }
  thinnedLast.set(plan, { width, result })
  return result
}

function sameX(a: readonly [number, unknown][], b: readonly [number, unknown][]): boolean {
  if (a.length !== b.length)
    return false
  for (let index = 0; index < a.length; index++) {
    if (a[index]![0] !== b[index]![0])
      return false
  }
  return true
}

/** Whether the chart has more rows than pixels to draw them in, so that what is drawn is each pixel column's extremes */
export function isThinned(plan: ChartPlan, width: number | undefined): boolean {
  return plan.kind === 'line' && thinLines(plan, width).thinned
}

/** The option of a plan that is a chart, or null for one that is none */
export function buildQueryChartOption(plan: ChartPlan, context: QueryChartContext): EChartsCoreOption | null {
  if (plan.kind === 'none')
    return null
  const { theme, units, formatLanguage, width } = context
  const noValue = context.noValue ?? '–'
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
  // the page's chart colours; the box can be moved onto (it holds text to select) and Escape closes it (the component)
  const tip = {
    confine: true,
    enterable: true,
    transitionDuration: 0,
    hideDelay: 150,
    backgroundColor: theme.paper,
    borderColor: theme.axis,
    borderWidth: 1,
    padding: [8, 10],
    textStyle: { color: theme.text, fontSize: FONT_SIZE, fontFamily: FONT_FAMILY },
    extraCssText: 'border-radius:8px;box-shadow:0 4px 14px rgb(0 0 0 / 0.18);',
  }
  /** A value with its unit, or what a missing one is called */
  const shown = (value: unknown, unit: string | null) => typeof value === 'number' && Number.isFinite(value) ? `${number.format(value)}${unit ? ` ${unit}` : ''}` : noValue
  const legend = (names: string[]) => names.length > 1
    ? { show: true, type: 'scroll' as const, top: 0, left: 8, right: 8, textStyle: { color: theme.text, fontSize: FONT_SIZE, fontFamily: FONT_FAMILY }, pageIconColor: theme.text, pageTextStyle: { color: theme.text }, data: names }
    : { show: false }

  if (plan.kind === 'line') {
    const bars = plan.mark === 'bar'
    const several = plan.y.length > 1
    // one number column names the y axis (with its unit); several share an axis the legend names the lines of
    const yName = several ? '' : axisName(plan.y[0]!, units)
    const names = plan.lines.map(line => several ? [line.series, axisName(line.column, units)].filter(Boolean).join(' · ') : line.label)
    // the time of day is told where any moment has one, else the day alone
    const withTime = plan.x.scale === 'time' && plan.lines.some(line => line.points.some(point => point[0] % DAY !== 0))
    const xLabel = (at: number) => plan.x.scale === 'time' ? momentLabel(at, formatLanguage, withTime) : String(at)
    const { data } = thinLines(plan, width)
    const thin = data.some((points, index) => points.length < plan.lines[index]!.points.length)
    return {
      ...base,
      legend: legend(names),
      grid: { ...grid, top: names.length > 1 ? 64 : 40 },
      tooltip: {
        ...tip,
        trigger: 'axis',
        axisPointer: { type: 'line', snap: true, lineStyle: { color: theme.axis, width: 1, type: 'dashed' } },
        formatter: (raw: unknown) => {
          const found = (Array.isArray(raw) ? raw : [raw]) as { seriesIndex: number, value: [number, number | null], color: string }[]
          if (!found.length)
            return ''
          return tooltipHtml(xLabel(found[0]!.value[0]), found.map(item => ({
            name: names[item.seriesIndex] ?? '',
            value: shown(item.value[1], unitOfColumn(plan.lines[item.seriesIndex]!.column, units)),
            colour: item.color,
          })))
        },
      },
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
        // (a bar has half its width of room each side); a time axis of bars has a little room, or the first and last bars are cut
        ...(plan.x.scale === 'value'
          ? { scale: true, minInterval: 1, ...(bars ? { min: (extent: { min: number }) => extent.min - 0.5, max: (extent: { max: number }) => extent.max + 0.5 } : { min: 'dataMin', max: 'dataMax' }) }
          : bars ? { boundaryGap: ['1%', '1%'] } : {}),
        axisLabel: { ...axisLabel, ...(plan.x.scale === 'value' ? { formatter: (value: number) => String(value) } : {}) },
      },
      yAxis: bars ? { ...valueAxis(yName), scale: false } : valueAxis(yName),
      series: plan.lines.map((line, index) => bars
        ? {
            type: 'bar',
            name: names[index],
            data: data[index],
            // as many bars as pixels: a bar is a pixel wide at least, or the thin ones are not there
            ...(thin ? { barMinWidth: 1, barGap: 0 } : {}),
            itemStyle: { color: seriesColour(index, dark) },
            animation: false,
          }
        : {
            type: 'line',
            name: names[index],
            data: data[index],
            showSymbol: data[index]!.length <= 60,
            symbolSize: 5,
            lineStyle: { width: 2, color: seriesColour(index, dark) },
            itemStyle: { color: seriesColour(index, dark) },
            animation: false,
          }),
    }
  }
  // a number column's name for the legend, with its unit
  const several = plan.series.length > 1
  if (plan.kind === 'bar') {
    const names = plan.series.map(item => axisName(item.column, units))
    const { categories } = plan
    return {
      ...base,
      legend: legend(names),
      grid: { ...grid, top: names.length > 1 ? 64 : 40, bottom: 44 },
      tooltip: {
        ...tip,
        trigger: 'axis',
        axisPointer: { type: 'shadow', shadowStyle: { color: theme.grid, opacity: 0.2 } },
        formatter: (raw: unknown) => {
          const found = (Array.isArray(raw) ? raw : [raw]) as { seriesIndex: number, value: number | null, name: string, color: string }[]
          if (!found.length)
            return ''
          return tooltipHtml(String(found[0]!.name), found.map(item => ({
            name: plan.series[item.seriesIndex]!.column,
            value: shown(item.value, unitOfColumn(plan.series[item.seriesIndex]!.column, units)),
            colour: item.color,
          })))
        },
      },
      xAxis: {
        type: 'category',
        data: categories,
        name: plan.category.join(' · '),
        nameLocation: 'middle',
        nameGap: 34,
        nameTextStyle: nameStyle,
        axisLine,
        axisTick: { show: false },
        axisLabel: { ...axisLabel, interval: 'auto', rotate: categories.length > 8 ? 40 : 0 },
      },
      yAxis: { ...valueAxis(several ? '' : names[0]!), scale: false },
      series: plan.series.map((item, index) => ({
        type: 'bar',
        name: names[index],
        data: item.values,
        itemStyle: { color: seriesColour(index, dark) },
        animation: false,
      })),
    }
  }
  const columnsDrawn = new Set(plan.series.map(item => item.column)).size
  const names = plan.series.map(item => columnsDrawn > 1 ? [item.series, axisName(item.column, units)].filter(Boolean).join(' · ') : item.label)
  return {
    ...base,
    legend: legend(names),
    grid: { ...grid, top: names.length > 1 ? 64 : 40, bottom: 44 },
    tooltip: {
      ...tip,
      trigger: 'item',
      formatter: (raw: unknown) => {
        const item = raw as { seriesIndex: number, value: [number, number], color: string }
        const set = plan.series[item.seriesIndex]
        if (!set)
          return ''
        return tooltipHtml(names[item.seriesIndex] ?? '', [
          { name: plan.x, value: shown(item.value[0], unitOfColumn(plan.x, units)), colour: item.color },
          { name: set.column, value: shown(item.value[1], unitOfColumn(set.column, units)) },
        ])
      },
    },
    xAxis: { ...valueAxis(''), name: axisName(plan.x, units), nameLocation: 'middle', nameGap: 30, nameTextStyle: nameStyle, axisLine, splitLine: { show: false } },
    yAxis: valueAxis(columnsDrawn > 1 ? '' : axisName(plan.series[0]!.column, units)),
    series: plan.series.map((item, index) => ({ type: 'scatter', name: names[index], data: item.points, large: true, largeThreshold: 2000, symbolSize: 6, itemStyle: { color: seriesColour(index, dark), opacity: 0.8 }, animation: false })),
  }
}
