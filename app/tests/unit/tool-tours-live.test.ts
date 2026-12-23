import type { ForecastTourTool } from '../../app/utils/forecast-tour'
import type { RadarTourTool } from '../../app/utils/radar-tour'
import type { StripesTourTool } from '../../app/utils/stripes-tour'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { describe, expect, it, vi } from 'vitest'
import { FORECAST_TOUR_EXAMPLE, forecastTourSteps } from '../../app/utils/forecast-tour'
import { radarTourSteps } from '../../app/utils/radar-tour'
import { STRIPES_TOUR_EXAMPLE, stripesTourSteps } from '../../app/utils/stripes-tour'

// The tours of the Climate stripes, the Forecast and the Radar (GH-5035): each shows the example of the tool's "About",
// and what its steps wait for, do, and say of live data and of a failure

const t = (key: string, values?: unknown) => typeof values === 'number' ? `${key} ${values}` : key
const about = (tool: string) => readFileSync(fileURLToPath(new URL(`../../i18n/about/${tool}.en.md`, import.meta.url)), 'utf-8')
const linkOf = (tool: string, page = tool) => Object.fromEntries(new URLSearchParams(new RegExp(`\\]\\(/${page}\\?([^)]+)\\)`).exec(about(tool))![1]!))

describe('the examples of the tours', () => {
  it('are those of the "About" of each tool', () => {
    expect(STRIPES_TOUR_EXAMPLE).toEqual(linkOf('stripes'))
    expect(FORECAST_TOUR_EXAMPLE).toEqual(linkOf('forecast', 'meteogram'))
  })
})

describe('the Climate stripes\' tour', () => {
  function tool(status: Partial<StripesTourTool['tourStatus']> = {}) {
    return { tourStatus: { stationReady: true, listFailed: false, drawn: false, pending: false, failure: null, ...status }, drawStripes: vi.fn() }
  }
  const steps = (of: StripesTourTool) => stripesTourSteps(t, () => of)

  it('has four steps, the first named for the button it stands for', () => {
    expect(steps(tool()).map(step => step.nextLabel?.())).toEqual(['common.fetch', undefined, undefined, undefined])
  })

  it('draws the stripes once they are needed, and not while they are drawn or have failed', () => {
    const needed = tool()
    steps(needed)[1]!.prepare!()
    expect(needed.drawStripes).toHaveBeenCalledOnce()
    for (const status of [{ drawn: true }, { pending: true }, { failure: 'down' }, { stationReady: false }]) {
      const other = tool(status)
      steps(other)[1]!.prepare!()
      expect(other.drawStripes).not.toHaveBeenCalled()
    }
  })

  it('says what failed: the list of the stations, or the stripes', () => {
    expect(steps(tool({ listFailed: true }))[0]!.failure!()).toBe('stationSelection.loadFailed')
    expect(steps(tool({ failure: 'down' }))[1]!.failure!()).toBe('down')
  })
})

describe('the Forecast\'s tour', () => {
  const issued = '2026-10-14T09:00:00+00:00'
  const steps = (status: Partial<ForecastTourTool['tourStatus']>, after = 3, phone = false) => forecastTourSteps(
    t,
    () => ({ tourStatus: { stationReady: true, ready: true, failure: null, issuedAt: issued, clockSkew: 0, earlierRuns: true, ...status } }),
    iso => `at ${iso}`,
    () => phone,
    () => Date.parse(issued) + after * 3_600_000,
  )
  const run = (status: Partial<ForecastTourTool['tourStatus']>, after?: number) => steps(status, after)[2]!.text()

  it('says on a phone alone that the chart is swiped', () => {
    expect(steps({})[1]!.text()).toBe('tour.forecast.curves.text')
    expect(steps({}, 3, true)[1]!.text()).toBe('tour.forecast.curves.text tour.forecast.curves.swipe')
    expect(steps({})[1]!.interactive).toBe(true)
  })

  it('says when the run was issued and how old it is', () => {
    expect(run({})).toBe('tour.forecast.run.text tour.forecast.run.issued tour.forecast.run.age 3 tour.forecast.run.cycle tour.forecast.run.earlier')
    expect(run({}, 0.5)).toContain('tour.forecast.run.ageUnder')
    // by the server's clock, where the device's is six hours slow
    expect(run({ clockSkew: 6 * 3_600_000 }, -1)).toContain('tour.forecast.run.age 5')
    // the nearest hour, not the hours gone by in full
    expect(run({}, 5.7)).toContain('tour.forecast.run.age 6')
  })

  it('claims no time and no earlier runs that the answers do not give', () => {
    expect(run({ issuedAt: null, earlierRuns: false })).toBe('tour.forecast.run.text tour.forecast.run.cycle')
  })
})

describe('the Radar\'s tour', () => {
  function tool(status: Partial<RadarTourTool['tourStatus']> = {}) {
    return { tourStatus: { ready: true, listed: true, hasForecast: true, failure: null, ...status }, play: vi.fn() }
  }
  const steps = (of: RadarTourTool) => radarTourSteps(t, () => of)

  it('plays the loop as the reader goes on from the first step, and not before', () => {
    const radar = tool()
    const all = steps(radar)
    expect(all).toHaveLength(4)
    all.forEach(step => step.prepare?.())
    expect(radar.play).not.toHaveBeenCalled()
    all[0]!.action!()
    expect(radar.play).toHaveBeenCalledOnce()
  })

  it('does not speak of a forecast the loop does not have', () => {
    expect(steps(tool())[1]!.text()).toBe('tour.radar.forecast.text')
    expect(steps(tool({ hasForecast: false }))[1]!.text()).toBe('tour.radar.forecast.none')
    expect(steps(tool())[0]!.text()).toBe('tour.radar.play.text')
    expect(steps(tool({ hasForecast: false }))[0]!.text()).toBe('tour.radar.play.none')
  })

  it('claims nothing of a list that is not in', () => {
    const all = steps(tool({ ready: false, listed: false, hasForecast: false }))
    expect(all[0]!.text()).toBe('tour.radar.play.text')
    expect(all[1]!.text()).toBe('tour.radar.forecast.text')
  })

  it('says what failed', () => {
    expect(steps(tool({ ready: false, failure: 'radar.failed' }))[0]!.failure!()).toBe('radar.failed')
  })
})
