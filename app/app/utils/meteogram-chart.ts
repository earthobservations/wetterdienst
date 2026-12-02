/**
 * What the forecast chart is drawn from, in one place for the page (`MeteogramChart.vue`) and for the image route (`/meteogram.svg`, GH-4583):
 * the model of a forecast, the frame it is drawn in (the layout of its panels, the gutters, the width of the plot), the window of time, and the
 * ECharts option. The page keeps each of these as a computed of its own, as the reader's zoom and the size of the screen move them; the route asks
 * for all at once, at the width and hours it was asked for. Both build the option with `meteogramOption`, so a change to the chart is a change to
 * both, and neither has a copy of the other's numbers.
 */
import type { EChartsCoreOption } from 'echarts/core'
import type { ChartTheme } from './chart-theme'
import type { ChartLayout, TimeWindow } from './meteogram-geometry'
import type { MeteogramModel, ModelInput } from './meteogram-model'
import type { YrSymbol } from './weather-symbols'
import { hourFormatter } from './format'
import { chartLayout, clampWindow, GUTTER_LEFT, GUTTER_RIGHT, HOUR_MS, hourWidth, plotWidthFor } from './meteogram-geometry'
import { buildMeteogramModel } from './meteogram-model'
import { buildMeteogramOption, gutterLeftFor } from './meteogram-option'

/** The size of the chart and where its panels stand, for a width the screen (or the image) gives it */
export interface ChartFrame {
  /** null where there is no forecast to draw */
  layout: ChartLayout | null
  gutterLeft: number
  /** the width of the plot, from the gutters to the right edge, and of the whole chart in px */
  plotPx: number
  outerPx: number
  /** the hours of the forecast that are drawn, and the span of time (null where none) */
  hours: number
  bounds: TimeWindow | null
  /** the px an hour is wide where nothing is zoomed */
  defaultPxPerHour: number
}

/**
 * The frame of `model` in `availablePx`: fixed panel heights and a fixed width for each hour (`utils/meteogram-geometry.ts`), the plot as wide
 * as the forecast needs and the width allows
 */
export function meteogramFrame(model: MeteogramModel | null, locale: string, availablePx: number): ChartFrame {
  const bounds: TimeWindow | null = model ? { start: model.minTime, end: model.maxTime } : null
  const hours = bounds ? (bounds.end - bounds.start) / HOUR_MS : 0
  const gutterLeft = model ? gutterLeftFor(model, locale) : GUTTER_LEFT
  const freePlotPx = Math.max(0, availablePx - gutterLeft - GUTTER_RIGHT)
  const plotPx = plotWidthFor(availablePx, hours, gutterLeft)
  return {
    layout: model ? chartLayout(model.panels, model.symbols.length > 0) : null,
    gutterLeft,
    plotPx,
    outerPx: plotPx + gutterLeft + GUTTER_RIGHT,
    hours,
    bounds,
    defaultPxPerHour: hourWidth(freePlotPx, hours),
  }
}

/**
 * The window of time the chart shows: from `start` (the forecast's first hour where null) and `pxPerHour` px an hour wide (the frame's own
 * spacing where null), kept inside the forecast
 */
export function meteogramWindow(frame: ChartFrame, start: number | null = null, pxPerHour: number | null = null): TimeWindow {
  const bounds = frame.bounds
  if (!bounds)
    return { start: 0, end: HOUR_MS }
  const px = pxPerHour ?? frame.defaultPxPerHour
  const span = Math.min(bounds.end - bounds.start, (frame.plotPx / px) * HOUR_MS)
  const from = start ?? bounds.start
  return clampWindow({ start: from, end: from + span }, bounds)
}

export interface ChartOptionInput {
  model: MeteogramModel
  frame: ChartFrame & { layout: ChartLayout }
  theme: ChartTheme
  window: TimeWindow
  /** the moment it is, which a line marks while the forecast spans it; null for none */
  now: number | null
  fontFamily: string
  locale: string
  /** the hour as the page writes it */
  hourLabel: (ms: number) => string
  /** the file of a symbol, which a test or the image route points elsewhere */
  symbolUrl?: (symbol: YrSymbol, dark: boolean) => string
}

/** The ECharts option of a forecast in a frame and a window: the page's, and the image's */
export function meteogramOption({ model, frame, theme, window, now, fontFamily, locale, hourLabel, symbolUrl }: ChartOptionInput): EChartsCoreOption {
  return buildMeteogramOption({
    model,
    theme,
    layout: frame.layout,
    outerPx: frame.outerPx,
    plotPx: frame.plotPx,
    gutterLeft: frame.gutterLeft,
    window,
    now,
    fontFamily,
    locale,
    hourLabel,
    ...(symbolUrl ? { symbolUrl } : {}),
  })
}

export interface DrawingInput extends ModelInput {
  theme: ChartTheme
  /** the width of the chart in px */
  width: number
  fontFamily: string
  /** the app's language code (`en`), which the labels' digits and separators follow */
  locale: string
  symbolUrl?: (symbol: YrSymbol, dark: boolean) => string
}

/** A forecast drawn whole: its model, its frame and its option, for a width and the hours the input names */
export interface Drawing {
  model: MeteogramModel
  frame: ChartFrame & { layout: ChartLayout }
  option: EChartsCoreOption
  width: number
  height: number
}

/**
 * The forecast as the chart draws it in a given width (the image route's): the same model, frame and option as the page builds, with no line for the moment it
 * is (an image is the same until the next run). The page opens on as many hours as its plot holds at its fixed spacing of an hour and scrolls to the rest; an
 * image cannot scroll, so its window is **all** of the hours it was asked for, which is where a reader of the page who zooms right out arrives (the hours are
 * then nearer than the page's spacing, and the labels, symbols and barbs thin out as they do there). Null where the forecast has no value to draw.
 */
export function meteogramDrawing({ theme, width, fontFamily, locale, symbolUrl, ...input }: DrawingInput): Drawing | null {
  const model = buildMeteogramModel(input)
  if (!model)
    return null
  const frame = meteogramFrame(model, locale, width)
  if (!frame.layout)
    return null
  const solid = { ...frame, layout: frame.layout }
  const option = meteogramOption({
    model,
    frame: solid,
    theme,
    window: frame.bounds!,
    now: null,
    fontFamily,
    locale,
    hourLabel: hourFormatter(input.language, input.zone),
    symbolUrl,
  })
  return { model, frame: solid, option, width: frame.outerPx, height: frame.layout.height }
}
