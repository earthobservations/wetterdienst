import type { TourStep } from '../../app/composables/useGuidedTour'
import type { ClimateTourTool } from '../../app/utils/climate-tour'
import type { HistoryTourSection, HistoryTourTool } from '../../app/utils/history-tour'
import type { KostraTourTool } from '../../app/utils/kostra-tour'
import type { MapTourTool } from '../../app/utils/map-tour'
import type { QueryTourTool } from '../../app/utils/query-tour'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { describe, expect, it, vi } from 'vitest'
import { CLIMATE_TOUR_EXAMPLE, climateTourSteps } from '../../app/utils/climate-tour'
import { HISTORY_TOUR_EXAMPLE, historyTourSteps } from '../../app/utils/history-tour'
import { KOSTRA_TOUR_EXAMPLE, kostraTourSteps } from '../../app/utils/kostra-tour'
import { MAP_TOUR_EXAMPLE, mapTourSteps } from '../../app/utils/map-tour'
import { QUERY_TOUR_EXAMPLE, queryTourSteps } from '../../app/utils/query-tour'

// The tours of the Query page, the Map, the History and the Heavy rainfall (GH-5035): each shows the example of the
// tool's "About", and what its steps wait for, do, and say of a failure

const t = (key: string) => key
const about = (tool: string) => readFileSync(fileURLToPath(new URL(`../../i18n/about/${tool}.en.md`, import.meta.url)), 'utf-8')
const linkOf = (tool: string) => Object.fromEntries(new URLSearchParams(new RegExp(`\\]\\(/${tool}\\?([^)]+)\\)`).exec(about(tool))![1]!))

describe('the examples of the tours', () => {
  it('are those of the "About" of each tool', () => {
    expect(QUERY_TOUR_EXAMPLE.sql).toBe(/```sql\n([\s\S]*?)\n```/.exec(about('query'))![1])
    expect(CLIMATE_TOUR_EXAMPLE).toEqual(linkOf('climate'))
    expect(MAP_TOUR_EXAMPLE).toEqual(linkOf('map'))
    expect(HISTORY_TOUR_EXAMPLE).toEqual(linkOf('history'))
    expect(KOSTRA_TOUR_EXAMPLE).toEqual(linkOf('kostra'))
  })
})

describe('the Query page\'s tour', () => {
  function tool(status: Partial<QueryTourTool['tourStatus']> = {}) {
    return { tourStatus: { busy: false, rows: null, failure: '', ...status }, runQuery: vi.fn(), showTable: vi.fn() }
  }
  const steps = (of: QueryTourTool) => queryTourSteps(t, () => of)

  it('has five steps, the third named for the button it stands for', () => {
    expect(steps(tool()).map(step => step.nextLabel?.())).toEqual([undefined, undefined, 'queryPage.run', undefined, undefined])
  })

  it('runs the query once its result is needed, and not while it runs or has failed', () => {
    const needed = tool()
    steps(needed)[3]!.prepare!()
    expect(needed.runQuery).toHaveBeenCalledOnce()
    for (const status of [{ busy: true }, { failure: 'down' }, { rows: 60 }]) {
      const other = tool(status)
      steps(other)[3]!.prepare!()
      expect(other.runQuery).not.toHaveBeenCalled()
    }
  })

  it('asks again by "Run" for what failed before', () => {
    const failed = tool({ failure: 'down' })
    steps(failed)[2]!.action!()
    expect(failed.runQuery).toHaveBeenCalledOnce()
  })

  it('does not speak of rows a result does not have', () => {
    const step = steps(tool({ rows: 0 }))[3]!
    expect(step.ready!()).toBe(false)
    expect(step.failure!()).toBe('queryPage.empty')
  })
})

describe('the Map\'s tour', () => {
  function tool(status: Partial<MapTourTool['tourStatus']> = {}) {
    return { tourStatus: { listReady: true, listFailed: false, picked: true, measuredReady: true, measuredFailed: false, warningsReady: true, warningsFailed: false, ...status }, showWarnings: vi.fn() }
  }
  const steps = (of: MapTourTool, oneColumn = false) => mapTourSteps(t, () => of, () => oneColumn)

  it('turns the warnings on at the last step alone', () => {
    const map = tool()
    const all = steps(map)
    expect(all).toHaveLength(4)
    all.forEach((step: TourStep) => step.prepare!())
    expect(map.showWarnings.mock.calls).toEqual([[false], [false], [false], [true]])
  })

  it('says of one column that the panel is below the map', () => {
    expect(steps(tool())[1]!.text()).toBe('tour.map.station.text')
    expect(steps(tool(), true)[1]!.text()).toBe('tour.map.station.textBelow')
  })

  it('says what failed: the stations, the warnings', () => {
    expect(steps(tool({ listFailed: true }))[0]!.failure!()).toBe('mapTool.stationsFailed')
    expect(steps(tool({ warningsFailed: true }))[3]!.failure!()).toBe('warnings.failed')
    expect(steps(tool())[3]!.failure!()).toBeNull()
  })
})

describe('the History\'s tour', () => {
  function tool(status: Partial<HistoryTourTool['tourStatus']> = {}) {
    const sections: HistoryTourSection[] = ['geography', 'device', 'missing_data']
    return { tourStatus: { placeReady: true, placeFailed: false, answered: false, pending: false, sections, fetchFailure: null, ...status }, fetchHistory: vi.fn(), refetchHistory: vi.fn(), openSection: vi.fn() }
  }
  const steps = (of: HistoryTourTool, phone = false) => historyTourSteps(t, () => of, () => phone)

  it('asks for the history once it is needed, and opens each step\'s section once', () => {
    const needed = tool()
    steps(needed)[2]!.prepare!()
    expect(needed.fetchHistory).toHaveBeenCalledOnce()
    const answered = tool({ answered: true })
    const all = steps(answered)
    all[2]!.prepare!()
    all[2]!.prepare!()
    all[3]!.prepare!()
    all[4]!.prepare!()
    expect(answered.openSection.mock.calls).toEqual([['geography'], ['device'], ['missing_data']])
  })

  it('says on a phone alone how to reach the columns out of sight', () => {
    const wide = steps(tool()).slice(2).map(step => step.text())
    expect(wide).toEqual(['tour.history.moves.text', 'tour.history.instruments.text', 'tour.history.gaps.text'])
    const narrow = steps(tool(), true).slice(2).map(step => step.text())
    expect(narrow).toEqual(['moves', 'instruments', 'gaps'].map(key => `tour.history.${key}.text tour.history.${key}.swipe`))
  })

  it('does not speak of a section an answer does not have', () => {
    const step = steps(tool({ answered: true, sections: ['geography'] }))[3]!
    expect(step.ready!()).toBe(false)
    expect(step.failure!()).toBe('history.noneFound')
  })

  it('asks again by "Show" for what failed before', () => {
    const failed = tool({ fetchFailure: 'down' })
    steps(failed)[1]!.action!()
    expect(failed.refetchHistory).toHaveBeenCalledOnce()
    expect(steps(failed)[2]!.failure!()).toBe('history.errorcommon.colon down')
  })
})

describe('the Heavy rainfall\'s tour', () => {
  function tool(status: Partial<KostraTourTool['tourStatus']> = {}) {
    return { tourStatus: { ready: true, failure: null, ...status }, showLongestReturn: vi.fn() }
  }
  const steps = (of: KostraTourTool) => kostraTourSteps(t, () => of)

  it('scrolls the table to the column it speaks of, once the table is there', () => {
    const there = tool()
    steps(there)[2]!.prepare!()
    steps(there)[3]!.prepare!()
    expect(there.showLongestReturn).toHaveBeenCalledTimes(2)
    const waiting = tool({ ready: false })
    steps(waiting)[2]!.prepare!()
    expect(waiting.showLongestReturn).not.toHaveBeenCalled()
  })

  it('says what the tool says of a table it does not have', () => {
    expect(steps(tool({ ready: false, failure: 'kostra.outside' }))[0]!.failure!()).toBe('kostra.outside')
  })
})

describe('the tour of the climate of a place', () => {
  function tool(status: Partial<ClimateTourTool['tourStatus']> = {}) {
    const read = { drawn: true, failure: null }
    return { tourStatus: { stationReady: true, stationFailed: false, view: 'chart' as const, chart: read, days: read, ...status }, showView: vi.fn() }
  }
  const steps = (of: ClimateTourTool) => climateTourSteps(t, () => of)

  it('shows the view a step speaks of, once there is a station', () => {
    const there = tool()
    steps(there)[1]!.prepare!()
    expect(there.showView).not.toHaveBeenCalled()
    steps(there)[2]!.prepare!()
    steps(there)[3]!.prepare!()
    expect(there.showView.mock.calls).toEqual([['days'], ['records']])
    const none = tool({ stationReady: false })
    steps(none)[2]!.prepare!()
    expect(none.showView).not.toHaveBeenCalled()
  })

  it('waits for its own view to be drawn, and says what failed', () => {
    expect(steps(tool())[2]!.ready!()).toBe(false)
    expect(steps(tool({ view: 'days' }))[2]!.ready!()).toBe(true)
    expect(steps(tool({ view: 'records', chart: { drawn: false, failure: null } }))[3]!.ready!()).toBe(false)
    expect(steps(tool({ view: 'days', days: { drawn: false, failure: 'down' } }))[2]!.failure!()).toBe('down')
    expect(steps(tool({ stationFailed: true }))[0]!.failure!()).toBe('stationSelection.loadFailed')
  })
})
