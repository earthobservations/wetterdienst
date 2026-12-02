import * as SunCalc from 'suncalc'
import { describe, expect, it } from 'vitest'
import { STATIC_CHART_THEMES } from '../../app/utils/chart-theme'
import { meteogramDrawing, meteogramFrame, meteogramWindow } from '../../app/utils/meteogram-chart'
import { clampWindow, GUTTER_LEFT, GUTTER_RIGHT, HOUR_MS, hourWidth, plotWidthFor } from '../../app/utils/meteogram-geometry'
import { buildMeteogramModel } from '../../app/utils/meteogram-model'
import { gutterLeftFor } from '../../app/utils/meteogram-option'
import { buildSeries } from '../../app/utils/meteogram-series'
import { meteogramUnits } from '../../app/utils/meteogram-units'
import { FORECAST_UNITS, forecastValues } from '../helpers/meteogram-forecast'

// What the page (`MeteogramChart.vue`) and the image route (`/meteogram.svg`, GH-4583) build the chart from: the frame, the window and the option. The page's computeds were these
// calculations before they were moved here; the tests hold them to the geometry functions they call, and the drawing to showing every hour it was asked for.
const t = (key: string, named?: Record<string, unknown>) => key + (named?.unit ? ` ${named.unit}` : '')
const PANELS = { temp: true, wind: true, precip: true, snow: true, cloud: true, pressure: true }

function modelOf(hours: number, horizonHours: number | null = null) {
  return buildMeteogramModel({
    series: buildSeries(forecastValues({ hours }) as never),
    panels: PANELS,
    horizonHours,
    zone: 'Europe/Berlin',
    language: 'en-GB',
    coords: { latitude: 52.5, longitude: 13.4 },
    sun: SunCalc as never,
    units: meteogramUnits(FORECAST_UNITS, t),
    t,
  })!
}

describe('meteogramFrame', () => {
  it.each([
    [48, 320],
    [48, 800],
    [48, 1400],
    [48, 2400],
    [240, 320],
    [240, 800],
    [240, 2400],
  ])('is the geometry of the page for %i hours in %i px: the gutter, a plot as wide as the hours need and the width allows, the spacing of an hour', (hours, available) => {
    const model = modelOf(hours, hours)
    const frame = meteogramFrame(model, 'en', available)
    const gutter = gutterLeftFor(model, 'en')
    const shown = (model.maxTime - model.minTime) / HOUR_MS

    expect(frame.hours).toBe(shown)
    expect(frame.bounds).toEqual({ start: model.minTime, end: model.maxTime })
    expect(frame.gutterLeft).toBe(gutter)
    expect(frame.plotPx).toBe(plotWidthFor(available, shown, gutter))
    expect(frame.outerPx).toBe(frame.plotPx + gutter + GUTTER_RIGHT)
    expect(frame.defaultPxPerHour).toBe(hourWidth(Math.max(0, available - gutter - GUTTER_RIGHT), shown))
    expect(frame.layout!.height).toBeGreaterThan(300)
    // never wider than what is given, wider only where the gutters do not fit in it
    expect(frame.outerPx).toBeLessThanOrEqual(Math.max(available, gutter + GUTTER_RIGHT))
  })

  it('has no layout and the page\'s defaults where there is no forecast', () => {
    const frame = meteogramFrame(null, 'en', 800)

    expect(frame.layout).toBeNull()
    expect(frame.bounds).toBeNull()
    expect(frame.hours).toBe(0)
    expect(frame.gutterLeft).toBe(GUTTER_LEFT)
    expect(frame.plotPx).toBe(0)
    expect(frame.outerPx).toBe(GUTTER_LEFT + GUTTER_RIGHT)
  })
})

describe('meteogramWindow', () => {
  const model = modelOf(240, null)
  const frame = meteogramFrame(model, 'en', 800)

  it('opens at the first hour as wide as the plot holds at the spacing of an hour, which is a part of a long forecast and all of a short one', () => {
    const window = meteogramWindow(frame)

    expect(window.start).toBe(model.minTime)
    expect(window.end - window.start).toBeCloseTo((frame.plotPx / frame.defaultPxPerHour) * HOUR_MS, 0)
    expect(window.end).toBeLessThan(model.maxTime)
    const short = meteogramFrame(modelOf(24, 24), 'en', 800)
    expect(meteogramWindow(short)).toEqual(short.bounds)
  })

  it('starts where the reader has put it and spaces the hours as zoomed, kept inside the forecast', () => {
    const start = model.minTime + 30 * HOUR_MS
    const zoomed = meteogramWindow(frame, start, 40)

    expect(zoomed.start).toBe(start)
    expect(zoomed.end - zoomed.start).toBeCloseTo((frame.plotPx / 40) * HOUR_MS, 0)
    // past the end: moved back, as the page's own clamp does
    expect(meteogramWindow(frame, model.maxTime, 40)).toEqual(clampWindow({ start: model.maxTime, end: model.maxTime + (frame.plotPx / 40) * HOUR_MS }, frame.bounds!))
    // zoomed right out: all of it
    expect(meteogramWindow(frame, null, 0.5)).toEqual(frame.bounds)
  })

  it('is the page\'s empty window where there is no forecast', () => {
    expect(meteogramWindow(meteogramFrame(null, 'en', 800))).toEqual({ start: 0, end: HOUR_MS })
  })
})

describe('meteogramDrawing', () => {
  const draw = (hours: number | null, width: number, options: { panels?: typeof PANELS, series?: ReturnType<typeof buildSeries> } = {}) => meteogramDrawing({
    series: options.series ?? buildSeries(forecastValues({ hours: 240 }) as never),
    panels: options.panels ?? PANELS,
    horizonHours: hours,
    zone: 'Europe/Berlin',
    language: 'en-GB',
    coords: { latitude: 52.5, longitude: 13.4 },
    sun: SunCalc as never,
    units: meteogramUnits(FORECAST_UNITS, t),
    t,
    theme: STATIC_CHART_THEMES.light,
    width,
    fontFamily: 'sans-serif',
    locale: 'en',
    symbolUrl: symbol => `wetterdienst-symbol:${symbol}`,
  })!
  const zoomOf = (drawing: ReturnType<typeof draw>) => (drawing.option as { dataZoom: Array<{ startValue: number, endValue: number }> }).dataZoom[0]!

  it.each([
    [6, 800],
    [24, 800],
    [48, 800],
    [48, 1400],
    [120, 800],
    [240, 800],
    [240, 1400],
    [264, 320],
  ])('shows every hour it was asked for, %i of them in %i px: the window of the option is the whole forecast, not the part of it the plot holds at the page\'s spacing', (hours, width) => {
    const drawing = draw(hours, width)

    expect(zoomOf(drawing).startValue).toBe(drawing.model.minTime)
    expect(zoomOf(drawing).endValue).toBe(drawing.model.maxTime)
    // the hours are those asked for (the run has 240): one is 6 at the least
    const shown = (drawing.model.maxTime - drawing.model.minTime) / HOUR_MS
    expect(shown).toBe(Math.min(240, hours))
    expect(drawing.width).toBe(drawing.frame.outerPx)
    expect(drawing.width).toBeLessThanOrEqual(width)
    expect(drawing.height).toBe(drawing.frame.layout.height)
  })

  it('is as wide as it is asked for where the hours need it: 240 hours are squeezed into 800 px, and 48 hours are not drawn wider than 22 px each', () => {
    expect(draw(240, 800).width).toBeGreaterThan(780)
    expect(draw(240, 800).width).toBeLessThanOrEqual(800)
    // 48 hours at 22 px each, whatever the width
    const wide = draw(48, 2400)

    expect(wide.width).toBeLessThan(1300)
    expect(wide.frame.plotPx).toBeCloseTo(48 * 22, 0)
  })

  it('draws the panels it is given and the height follows them', () => {
    const all = draw(48, 800)
    const one = draw(48, 800, { panels: { temp: true, wind: false, precip: false, snow: false, cloud: false, pressure: false } })

    expect(one.model.panels).toEqual(['temp'])
    expect(one.height).toBeLessThan(all.height / 2)
  })

  it('draws no line for the moment it is', () => {
    const series = JSON.stringify((draw(48, 800).option as { series: unknown[] }).series)

    expect(series).not.toContain('rgba(234,88,12')
    expect(series).not.toContain('rgba(251,146,60')
  })

  it('is nothing where the forecast has nothing to draw', () => {
    expect(meteogramDrawing({
      series: buildSeries([]),
      panels: PANELS,
      horizonHours: 48,
      zone: 'UTC',
      language: 'en-GB',
      coords: null,
      sun: null,
      units: meteogramUnits(FORECAST_UNITS, t),
      t,
      theme: STATIC_CHART_THEMES.light,
      width: 800,
      fontFamily: 'sans-serif',
      locale: 'en',
    })).toBeNull()
  })
})
