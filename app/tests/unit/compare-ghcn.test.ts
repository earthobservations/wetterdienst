import type { SideFacts } from '../../app/utils/compare-report'
import { describe, expect, it } from 'vitest'
import { fetchGhcnRecords, scaledCount } from '../../app/utils/compare-ghcn'
import { compareLinkOfQuery, comparePath, queryOfCompareLink } from '../../app/utils/compare-link'
import { COMPARE_MEASURES, measuresOf } from '../../app/utils/compare-measures'
import { summaryRows } from '../../app/utils/compare-report'
import { ghcnYearsNeeded, monthKey, overlapOf, rollUpAll, rollUpGhcn } from '../../app/utils/compare-rollup'
import { ghcnStatisticsAnswer } from '../helpers/compare-answer'

// The comparison of stations worldwide, from GHCN's daily values (GH-5367)

const PERIOD = { from: 1991, to: 2020 }
const MAX = COMPARE_MEASURES.find(measure => measure.id === 'temperatureMax')!
const FROST = COMPARE_MEASURES.find(measure => measure.id === 'frostDays')!

/** The months of the years named, each with the value of `of` */
function months(years: number[], of: (year: number, month: number) => number) {
  return new Map(years.flatMap(year => Array.from({ length: 12 }, (_, index) => [monthKey(year, index + 1), of(year, index + 1)] as const)))
}
const years = (from: number, to: number) => Array.from({ length: to - from + 1 }, (_, index) => from + index)

describe('the link of a worldwide comparison', () => {
  it('keeps the stations of GHCN, and the source where no side is chosen', () => {
    const link = compareLinkOfQuery({ side: ['noaa/ghcn/USW00094728', 'noaa/ghcn/JA000047662'] })
    expect(link.source).toBe('ghcn')
    expect(link.sides.map(side => side?.id)).toEqual(['USW00094728', 'JA000047662'])
    expect(queryOfCompareLink(link)).toEqual({ side: ['noaa/ghcn/USW00094728', 'noaa/ghcn/JA000047662'] })
    expect(queryOfCompareLink(compareLinkOfQuery({ source: 'ghcn' }))).toEqual({ source: 'ghcn' })
    expect(comparePath(['USW00094728'], 'ghcn')).toBe('/compare?side=noaa/ghcn/USW00094728')
  })

  it('does not mix the sources: the side of the other one is left out', () => {
    const link = compareLinkOfQuery({ side: ['dwd/observation/01975', 'noaa/ghcn/USW00094728'] })
    expect(link.source).toBeUndefined()
    expect(link.sides.map(side => side?.id)).toEqual(['01975', undefined])
  })
})

describe('the records', () => {
  it('are asked for in four requests, the temperatures first, by the rules of WMO-No. 1203', async () => {
    const asked: Record<string, string>[] = []
    const steps: string[] = []
    const records = await fetchGhcnRecords((async (_url: string, options: { query: Record<string, string> }) => {
      asked.push(options.query)
      return ghcnStatisticsAnswer(options.query)
    }) as never, ['GM000010147', 'JA000047662'], PERIOD, step => steps.push(step))
    expect(steps).toEqual(['temperatures', 'rest'])
    expect(asked).toHaveLength(4)
    expect(asked[0]).toMatchObject({ provider: 'noaa', network: 'ghcn', timestamp: '1991-01-01/2020-12-31', by: 'year,month', aggregate: 'mean', max_missing: '10', max_missing_run: '4' })
    expect(asked[1]).toMatchObject({ aggregate: 'sum' })
    expect(asked[1]).not.toHaveProperty('max_missing')
    expect(asked.slice(2).map(query => query.filter)).toEqual(['value<0', 'value>=25'])
    expect(Object.keys(records.months.get('GM000010147')!).sort()).toEqual(measuresOf('ghcn').map(measure => measure.id).sort())
    // an incomplete month is a gap
    expect(records.months.get('JA000047662')!.temperatureMin!.get(monthKey(2020, 1))).toBeNull()
    expect(records.notRead).toEqual([])
  })

  it('scales a count of days from the days observed to the days of the month', () => {
    expect(scaledCount({ count: 7, searched: 21, expected: 30 })).toBe(10)
    expect(scaledCount({ count: 0, searched: 0, expected: 30 })).toBeNull()
  })

  it('asks again for the stations an answer had no time for, and says which stay unread', async () => {
    const asked: string[] = []
    const records = await fetchGhcnRecords((async (_url: string, options: { query: Record<string, string> }) => {
      asked.push(options.query.stations!)
      const first = options.query.stations!.split(',')[0]!
      const answer = ghcnStatisticsAnswer({ ...options.query, stations: first === 'JA000047662' ? '' : first })
      return { ...answer, metadata: { ...answer.metadata, warnings: options.query.stations === 'GM000010147' ? [] : [{ code: 'timeout-partial', message: 'x' }] } }
    }) as never, ['GM000010147', 'JA000047662'], PERIOD, () => {})
    expect(asked.slice(0, 2)).toEqual(['GM000010147,JA000047662', 'JA000047662'])
    expect(records.notRead).toEqual(['JA000047662'])
  })
})

describe('a station that is too slow on its own', () => {
  it('leaves the ones that arrived, and is not asked for by the other requests', async () => {
    const asked: string[] = []
    const records = await fetchGhcnRecords((async (_url: string, options: { query: Record<string, string> }) => {
      asked.push(options.query.stations!)
      if (options.query.stations === 'JA000047662')
        throw new Error('504')
      const answer = ghcnStatisticsAnswer({ ...options.query, stations: 'GM000010147' })
      return { ...answer, metadata: { ...answer.metadata, warnings: options.query.stations!.includes('JA') ? [{ code: 'timeout-partial', message: 'x' }] : [] } }
    }) as never, ['GM000010147', 'JA000047662'], PERIOD, () => {})
    expect(records.notRead).toEqual(['JA000047662'])
    expect(records.months.has('GM000010147')).toBe(true)
    expect(asked.slice(2)).toEqual(['GM000010147', 'GM000010147', 'GM000010147'])
  })
})

describe('the requests', () => {
  it('all four count a value NOAA flags as suspect as missing', async () => {
    const asked: Record<string, string>[] = []
    await fetchGhcnRecords((async (_url: string, options: { query: Record<string, string> }) => {
      asked.push(options.query)
      return ghcnStatisticsAnswer(options.query)
    }) as never, ['GM000010147'], PERIOD, () => {})
    expect(asked.map(query => query.plausibility_source)).toEqual(['hard', 'hard', 'hard', 'hard'])
  })
})

describe('a later request', () => {
  const answerOf = (query: Record<string, string>) => ghcnStatisticsAnswer(query)

  it('that fails leaves the other measures, and names its own as failed', async () => {
    const records = await fetchGhcnRecords((async (_url: string, options: { query: Record<string, string> }) => {
      if (options.query.aggregate === 'sum')
        throw new Error('503')
      return answerOf(options.query)
    }) as never, ['GM000010147'], PERIOD, () => {})
    expect(records.failed).toEqual(['precipitation'])
    expect(records.notRead).toEqual([])
    expect(records.months.get('GM000010147')).toHaveProperty('temperatureMean')
  })

  it('whose repeat fails costs its measure and no station', async () => {
    let sums = 0
    const records = await fetchGhcnRecords((async (_url: string, options: { query: Record<string, string> }) => {
      if (options.query.aggregate !== 'sum')
        return answerOf(options.query)
      if (++sums > 1)
        throw new Error('504')
      const answer = answerOf({ ...options.query, stations: 'GM000010147' })
      return { ...answer, metadata: { ...answer.metadata, warnings: [{ code: 'timeout-partial', message: 'x', stations: ['JA000047662'] }] } }
    }) as never, ['GM000010147', 'JA000047662'], PERIOD, () => {})
    expect(records.failed).toEqual(['precipitation'])
    expect(records.notRead).toEqual([])
  })

  it('of a load that was given up ends it, and no next step is told', async () => {
    const controller = new AbortController()
    const steps: string[] = []
    await expect(fetchGhcnRecords((async () => {
      controller.abort()
      throw new Error('aborted')
    }) as never, ['GM000010147'], PERIOD, step => steps.push(step), controller.signal)).rejects.toThrow()
    expect(steps).toEqual(['temperatures'])
  })

  it('asks again for the stations the warning names, not for one that was read and is empty', async () => {
    const asked: string[] = []
    const records = await fetchGhcnRecords((async (_url: string, options: { query: Record<string, string> }) => {
      asked.push(options.query.stations!)
      const answer = answerOf({ ...options.query, stations: 'GM000010147' })
      if (!options.query.stations!.includes(','))
        return answerOf(options.query)
      return { ...answer, series: [], metadata: { ...answer.metadata, warnings: [{ code: 'timeout-partial', message: 'x', stations: ['GM000010147'] }] } }
    }) as never, ['GME00000001', 'GM000010147'], PERIOD, () => {})
    expect(asked.slice(0, 2)).toEqual(['GME00000001,GM000010147', 'GM000010147'])
    expect(records.notRead).toEqual([])
  })
})

describe('the roll-up', () => {
  it('needs 80 % of the years of the period, for each month, in every side', () => {
    expect(ghcnYearsNeeded(PERIOD)).toBe(24)
    const all = months(years(1991, 2020), () => 10)
    const enough = months(years(1997, 2020), () => 12)
    const short = months(years(1998, 2020), () => 12)
    expect(rollUpGhcn(MAX, [all, enough], PERIOD)).toMatchObject({ usable: true, year: [10, 12], commonMonthYears: Array.from({ length: 12 }).fill(24) })
    expect(rollUpGhcn(MAX, [all, short], PERIOD)).toMatchObject({ usable: false, year: [null, null] })
  })

  it('makes the year from the twelve monthly figures, each over the years in common for that month', () => {
    // a January that only 24 years have: the other months keep all 30
    const a = months(years(1991, 2020), year => year < 1997 ? 100 : 1)
    for (const year of years(1991, 1996))
      a.delete(monthKey(year, 1))
    const rollup = rollUpGhcn(FROST, [a, months(years(1991, 2020), () => 0)], PERIOD)
    expect(rollup.months[0]![0]).toBe(1)
    expect(rollup.months[0]![1]).toBeCloseTo((6 * 100 + 24) / 30)
    expect(rollup.year[0]).toBeCloseTo(1 + 11 * (6 * 100 + 24) / 30)
  })

  it('leaves the sunshine out', () => {
    expect(rollUpAll([{}, {}], PERIOD, 'ghcn').map(rollup => rollup.measure)).not.toContain('sunshine')
  })
})

describe('the rows', () => {
  const side = (letter: 'A' | 'B', name: string): SideFacts => ({ letter, id: name, name, elevation: null, latitude: null, longitude: null, place: null })
  const rows = (first: ReturnType<typeof months>, second: ReturnType<typeof months>) => {
    const rollups = rollUpAll([{ temperatureMax: first }, { temperatureMax: second }], PERIOD, 'ghcn')
    return summaryRows({
      source: 'ghcn',
      sides: [side('A', 'one'), side('B', 'two')],
      reference: 0,
      sharedByCount: [],
      period: PERIOD,
      rollups,
      overlap: overlapOf(rollups, PERIOD),
      units: {},
      outage: false,
      language: 'en',
      t: (key, params) => `${key} ${JSON.stringify(params ?? {})}`,
    }).find(row => row.measure === 'temperatureMax')!
  }

  it('say how many years stand behind a figure, and why there is none', () => {
    const all = months(years(1991, 2020), () => 10)
    expect(rows(all, all).note).toContain('compare.ghcn.rowYearsAll {"years":30}')
    expect(rows(all, months(years(2001, 2020), () => 1))).toMatchObject({ values: null, note: 'compare.ghcn.rowTooFew {"month":"January","years":20,"needed":24}' })
    expect(rows(all, new Map())).toMatchObject({ values: null, note: 'compare.ghcn.rowNone {"list":"B"}' })
  })
})
