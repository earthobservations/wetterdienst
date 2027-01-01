import type { CompareLink } from '../../app/utils/compare-link'
import { describe, expect, it } from 'vitest'
import { compareLinkOfQuery, comparePath, DEFAULT_PERIOD, periodOfQuery, queryOfCompareLink, stationOfSide } from '../../app/utils/compare-link'

// What the address of a comparison keeps (GH-4826)

const NOW = Date.UTC(2026, 11, 17)

describe('a side of a link', () => {
  it('is a station of DWD\'s observations, five digits', () => {
    expect(stationOfSide('dwd/observation/03379')).toBe('03379')
    for (const bad of ['dwd/observation/3379', 'dwd/observation/033790', 'dwd/mosmix/03379', 'noaa/ghcn/03379', 'dwd/observation/0337x', 'dwd/observation/03379/x', '03379', '']) {
      expect(stationOfSide(bad), bad).toBeNull()
    }
  })
})

describe('the comparison a link names', () => {
  it('keeps the sides in the order of the link: the first is A', () => {
    expect(compareLinkOfQuery({ side: ['dwd/observation/03379', 'dwd/observation/01975'] }, NOW).sides.map(side => side?.id)).toEqual(['03379', '01975'])
    expect(compareLinkOfQuery({ side: ['dwd/observation/01975', 'dwd/observation/03379'] }, NOW).sides.map(side => side?.id)).toEqual(['01975', '03379'])
  })

  it('takes one side given once as a text, and none as no side', () => {
    expect(compareLinkOfQuery({ side: 'dwd/observation/03379' }, NOW).sides).toEqual([{ id: '03379', place: null }, null])
    expect(compareLinkOfQuery({}, NOW).sides).toEqual([null, null])
  })

  it('leaves what is invalid out of its side, which keeps its letter', () => {
    expect(compareLinkOfQuery({ side: ['bad', 'dwd/observation/01975'] }, NOW).sides).toEqual([null, { id: '01975', place: null }])
    expect(compareLinkOfQuery({ side: ['', 'dwd/observation/01975'] }, NOW).sides).toEqual([null, { id: '01975', place: null }])
    expect(compareLinkOfQuery({ side: ['dwd/observation/03379', 'dwd/observation/01975', 'dwd/observation/00433'] }, NOW).sides.map(side => side?.id)).toEqual(['03379', '01975', '00433'])
  })

  it('keeps a station named twice as both sides, which the page says is the same station, so that the link reads back as it was written', () => {
    expect(compareLinkOfQuery({ side: ['dwd/observation/03379', 'dwd/observation/03379'] }, NOW).sides.map(side => side?.id)).toEqual(['03379', '03379'])
  })

  it('reads the place a side stands for from the names and positions in the order of the sides', () => {
    const link = compareLinkOfQuery({
      side: ['dwd/observation/03379', 'dwd/observation/01975'],
      placeName: ['', 'Hamburg'],
      placeAt: ['', '53.5511,9.9937'],
    }, NOW)
    expect(link.sides[0]!.place).toBeNull()
    expect(link.sides[1]!.place).toEqual({ name: 'Hamburg', region: null, latitude: 53.5511, longitude: 9.9937 })
  })

  it('takes a place with a name and no position, or a position out of range, for no place', () => {
    expect(compareLinkOfQuery({ side: 'dwd/observation/03379', placeName: 'München' }, NOW).sides[0]!.place).toBeNull()
    expect(compareLinkOfQuery({ side: 'dwd/observation/03379', placeName: 'x', placeAt: '95,10' }, NOW).sides[0]!.place).toBeNull()
    expect(compareLinkOfQuery({ side: 'dwd/observation/03379', placeName: 'x'.repeat(500), placeAt: '48,11' }, NOW).sides[0]!.place).toBeNull()
  })

  it('has the summary and the standard years unless the link says otherwise', () => {
    const link = compareLinkOfQuery({ side: 'dwd/observation/03379' }, NOW)
    expect(link.view).toBe('summary')
    expect(link.period).toEqual(DEFAULT_PERIOD)
    expect(compareLinkOfQuery({ view: 'table' }, NOW).view).toBe('table')
    expect(compareLinkOfQuery({ view: 'stripes' }, NOW).view).toBe('summary')
  })
})

describe('the period of a link', () => {
  it('is from/to in years, at least 20 and at most 140 of them, not after this year', () => {
    expect(periodOfQuery('1981/2010', NOW)).toEqual({ from: 1981, to: 2010 })
    expect(periodOfQuery('2000/2019', NOW)).toEqual({ from: 2000, to: 2019 })
    expect(periodOfQuery('2001/2019', NOW)).toEqual(DEFAULT_PERIOD)
    expect(periodOfQuery('1880/2020', NOW)).toEqual(DEFAULT_PERIOD)
    expect(periodOfQuery('1881/2020', NOW)).toEqual({ from: 1881, to: 2020 })
    expect(periodOfQuery('1996/2027', NOW)).toEqual(DEFAULT_PERIOD)
    expect(periodOfQuery('2020/1991', NOW)).toEqual(DEFAULT_PERIOD)
    expect(periodOfQuery('1991-2020', NOW)).toEqual(DEFAULT_PERIOD)
    expect(periodOfQuery(undefined, NOW)).toEqual(DEFAULT_PERIOD)
  })
})

describe('the keys of a comparison', () => {
  it('writes the sides repeated and in order, and leaves out the standard period and the summary', () => {
    expect(queryOfCompareLink({ sides: [{ id: '03379', place: null }, { id: '01975', place: null }], reference: 0, view: 'summary', period: DEFAULT_PERIOD })).toEqual({
      side: ['dwd/observation/03379', 'dwd/observation/01975'],
    })
  })

  it('writes the place of a side beside the sides, an empty text for a side that is a station', () => {
    const query = queryOfCompareLink({
      sides: [{ id: '03379', place: null }, { id: '01975', place: { name: 'Hamburg', region: null, latitude: 53.55111, longitude: 9.99372 } }],
      reference: 0,
      view: 'table',
      period: { from: 1981, to: 2010 },
    })
    expect(query).toEqual({
      side: ['dwd/observation/03379', 'dwd/observation/01975'],
      placeName: ['', 'Hamburg'],
      placeAt: ['', '53.5511,9.9937'],
      view: 'table',
      period: '1981/2010',
    })
  })

  it('holds the place of side A with an empty side where only B is chosen, so that B stays B', () => {
    const link = { reference: 0, sides: [null, { id: '03379', place: null }] as CompareLink['sides'], view: 'summary' as const, period: DEFAULT_PERIOD }
    expect(queryOfCompareLink(link)).toEqual({ side: ['', 'dwd/observation/03379'] })
    expect(compareLinkOfQuery(queryOfCompareLink(link), NOW)).toEqual(link)
  })

  it('writes side A alone as one side', () => {
    expect(queryOfCompareLink({ sides: [{ id: '03379', place: null }, null], reference: 0, view: 'summary', period: DEFAULT_PERIOD })).toEqual({ side: ['dwd/observation/03379'] })
  })

  it('reads back what it wrote, a station twice included', () => {
    const link = { reference: 0, sides: [{ id: '01975', place: { name: 'Hamburg', region: null, latitude: 53.5511, longitude: 9.9937 } }, { id: '03379', place: null }] as CompareLink['sides'], view: 'table' as const, period: { from: 1981, to: 2010 } }
    expect(compareLinkOfQuery(queryOfCompareLink(link), NOW)).toEqual(link)
    const same = { reference: 0, sides: [{ id: '03379', place: null }, { id: '03379', place: null }] as CompareLink['sides'], view: 'summary' as const, period: DEFAULT_PERIOD }
    expect(compareLinkOfQuery(queryOfCompareLink(same), NOW)).toEqual(same)
  })

  it('has no sides in the keys of a link with none', () => {
    expect(queryOfCompareLink({ sides: [null, null], reference: 0, view: 'summary', period: DEFAULT_PERIOD })).toEqual({})
  })
})

describe('the address the pages that lead to it write', () => {
  it('names up to four stations in order, and a station alone', () => {
    expect(comparePath(['03379', '01975', '00433'])).toBe('/compare?side=dwd/observation/03379&side=dwd/observation/01975&side=dwd/observation/00433')
    expect(comparePath(['03379', '01975', '00433', '05792', '00011'])).toBe('/compare?side=dwd/observation/03379&side=dwd/observation/01975&side=dwd/observation/00433&side=dwd/observation/05792')
    expect(comparePath(['03379'])).toBe('/compare?side=dwd/observation/03379')
    expect(comparePath([])).toBe('/compare')
  })

  it('is read back by the page', () => {
    const path = comparePath(['03379', '01975'])
    const query = Object.fromEntries([...new URLSearchParams(path.split('?')[1]!).entries()].map(([key]) => [key, new URLSearchParams(path.split('?')[1]!).getAll(key)]))
    expect(compareLinkOfQuery(query, NOW).sides.map(side => side?.id)).toEqual(['03379', '01975'])
  })
})

describe('a link of three or four sides (GH-4871)', () => {
  const sides = (...ids: string[]) => ids.map(id => id && `dwd/observation/${id}`)

  it('takes up to four sides, keeps the letter of each, and never has fewer than two', () => {
    expect(compareLinkOfQuery({ side: sides('03379', '01975', '00433', '05792', '00011') }, NOW).sides.map(side => side?.id)).toEqual(['03379', '01975', '00433', '05792'])
    expect(compareLinkOfQuery({ side: sides('03379', '', '00433') }, NOW).sides.map(side => side?.id)).toEqual(['03379', undefined, '00433'])
    expect(compareLinkOfQuery({ side: sides('03379', '', '') }, NOW).sides).toHaveLength(2)
  })

  it('reads the side the differences are taken from, only where it names one of the sides', () => {
    expect(compareLinkOfQuery({ side: sides('03379', '01975', '00433'), ref: 'c' }, NOW).reference).toBe(2)
    expect(compareLinkOfQuery({ side: sides('03379', '01975'), ref: 'b' }, NOW).reference).toBe(1)
    expect(compareLinkOfQuery({ side: sides('03379', '01975', '00433'), ref: 'd' }, NOW).reference).toBe(0)
    expect(compareLinkOfQuery({ side: sides('03379', '01975', '00433'), ref: 'z' }, NOW).reference).toBe(0)
  })

  it('writes a link back as it was read', () => {
    const query = { side: sides('03379', '01975', '', '05792'), ref: 'd' }
    expect(queryOfCompareLink(compareLinkOfQuery(query, NOW))).toEqual(query)
  })
})

describe('a side that is an estimate (GH-5424)', () => {
  it('is read and written with its place', () => {
    const query = { side: ['dwd/observation/01975', 'dwd/observation/estimate'], placeName: ['', 'Kiel'], placeAt: ['', '54.3230,10.1390'] }
    const link = compareLinkOfQuery(query)
    expect(link.sides[1]).toEqual({ id: 'estimate', place: { name: 'Kiel', region: null, latitude: 54.323, longitude: 10.139 } })
    expect(queryOfCompareLink(link)).toEqual(query)
  })

  it('is no side without its place, and none of GHCN', () => {
    expect(compareLinkOfQuery({ side: ['dwd/observation/01975', 'dwd/observation/estimate'] }).sides[1]).toBeNull()
    expect(compareLinkOfQuery({ side: 'noaa/ghcn/estimate', source: 'ghcn' }).sides[0]).toBeNull()
  })
})
