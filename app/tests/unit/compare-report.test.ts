import type { ReportContext, SideFacts } from '../../app/utils/compare-report'
import { describe, expect, it } from 'vitest'
import { COMPARE_MEASURES } from '../../app/utils/compare-measures'
import { briefLine, compareCsv, compareFilename, differenceUnit, distanceBetween, honestyLines, measureLabel, monthNames, monthRows, summaryRows } from '../../app/utils/compare-report'
import { monthKey, overlapOf, rollUpAll } from '../../app/utils/compare-rollup'
import en from '../../i18n/locales/en.json'

// The sentences, cells and file of the comparison (GH-4826), with the English catalog as the translator

function flat(object: Record<string, unknown>, prefix = ''): Record<string, string> {
  return Object.fromEntries(Object.entries(object).flatMap(([key, value]) => value && typeof value === 'object' ? Object.entries(flat(value as Record<string, unknown>, `${prefix}${key}.`)) : [[`${prefix}${key}`, String(value)]]))
}
const CATALOG = flat(en as unknown as Record<string, unknown>)
const t = (key: string, params: Record<string, unknown> = {}) => (CATALOG[key] ?? `<${key}>`).replace(/\{(\w+)\}/g, (_, name: string) => String(params[name] ?? `{${name}}`))

const WINDOW = { from: 1991, to: 2020 }

function months(from: number, to: number, value: (month: number, year: number) => number, lacking: number[] = []) {
  const map = new Map<number, number | null>()
  for (let year = from; year <= to; year++) {
    for (let month = 1; month <= 12; month++)
      map.set(monthKey(year, month), lacking.includes(year) && month === 3 ? null : value(month, year))
  }
  return map
}

const MUNICH: SideFacts = { letter: 'A', id: '03379', name: 'München-Stadt', elevation: 515, latitude: 48.1632, longitude: 11.5429, place: null }
const HAMBURG: SideFacts = { letter: 'B', id: '01975', name: 'Hamburg-Fuhlsbüttel', elevation: 11, latitude: 53.6332, longitude: 9.9881, place: null }

function contextOf(options: { a?: SideFacts, b?: SideFacts, aFrom?: number, lackingB?: number[], outage?: boolean } = {}): ReportContext {
  const a = options.a ?? MUNICH
  const b = options.b ?? HAMBURG
  // A is warmer by 1 K and wetter by 10 mm a month
  const side = (first: number, offset: number, lacking: number[] = []) => ({
    temperatureMean: months(first, 2020, () => 10 + offset, lacking),
    precipitation: months(first, 2020, () => 50 + offset * 10, lacking),
  })
  const rollups = rollUpAll([side(options.aFrom ?? 1991, 1), side(1991, 0, options.lackingB)], WINDOW)
  return { sides: [a, b], reference: 0, sharedByCount: [overlapOf(rollups, WINDOW).shared], period: WINDOW, rollups, overlap: overlapOf(rollups, WINDOW), units: { temperatureMean: '°C', precipitation: 'mm', frostDays: '-' }, outage: options.outage ?? false, language: 'en', t }
}

describe('the honesty block', () => {
  it('names both stations with their heights and how far apart they are, and says what the years are', () => {
    const lines = honestyLines(contextOf())
    const text = lines.map(line => line.text)
    expect(text).toContain('A: München-Stadt (station 03379), 515 m above sea level.')
    expect(text).toContain('B: Hamburg-Fuhlsbüttel (station 01975), 11 m above sea level.')
    expect(text.some(line => /^The two stations are 6\d\d km apart\.$/.test(line))).toBe(true)
    // temperature is complete for both: 30 of 30 years
    expect(text).toContain('Years 1991–2020. Years in which both have all twelve months: 30 of 30.')
    expect(lines.filter(line => line.group === 'what')).toHaveLength(3)
  })

  it('says which side stands higher and, from 50 m, the rule of thumb, as a rule and not as a correction', () => {
    const text = honestyLines(contextOf()).map(line => line.text)
    expect(text).toContain('A stands 504 m higher than B.')
    const lapse = text.find(line => line.startsWith('As a rule of thumb'))!
    // 504 m is 5.04 hundreds of metres at 0.65 K: 3.3 K
    expect(lapse).toContain('about 0.65 K cooler for every 100 m')
    expect(lapse).toContain('about 3.3 K here')
    expect(lapse).toContain('no value is adjusted')
    const low = honestyLines(contextOf({ b: { ...HAMBURG, elevation: 480 } })).map(line => line.text)
    expect(low).toContain('A stands 35 m higher than B.')
    expect(low.some(line => line.startsWith('As a rule of thumb'))).toBe(false)
  })

  it('says that the heights cannot be compared where one is not given', () => {
    const text = honestyLines(contextOf({ b: { ...HAMBURG, elevation: null } })).map(line => line.text)
    expect(text).toContain('B: Hamburg-Fuhlsbüttel (station 01975), height not given.')
    expect(text).toContain('The height of a station is not given, so the heights cannot be compared.')
  })

  it('names the station that stands for a place, how far it is and how high', () => {
    const text = honestyLines(contextOf({ a: { ...MUNICH, place: { name: 'München', distanceKm: 3.2 } } })).map(line => line.text)
    expect(text).toContain('A: München, represented by the station München-Stadt (03379), 3.2 km away, 515 m above sea level.')
  })

  it('lists the years a side lacks months in, a few of them and how many more', () => {
    const lacking = Array.from({ length: 10 }, (_, index) => 1992 + index)
    const text = honestyLines(contextOf({ lackingB: lacking })).map(line => line.text)
    expect(text).toContain('B lacks months in these years: 1992, 1993, 1994, 1995, 1996, 1997, 1998, 1999 and 2 more.')
    expect(text).toContain('Years 1991–2020. Years in which both have all twelve months: 20 of 30.')
  })

  it('tells an outage apart from a gap, only where the answer says so', () => {
    expect(honestyLines(contextOf({ outage: true })).some(line => line.text.includes('This is an outage and no gap in the record'))).toBe(true)
    expect(honestyLines(contextOf()).some(line => line.text.includes('outage'))).toBe(false)
  })

  it('always says the rule of the years and what the stations differ in besides the weather', () => {
    const lines = honestyLines(contextOf())
    expect(lines.map(line => line.text)).toContain('A year counts only if both sides have all twelve of its months. Each measure is counted on its own, and where it has fewer years its row says so. A figure needs at least 20 shared years.')
    expect(lines.filter(line => line.group === 'differs').map(line => line.text).join(' ')).toContain('not homogenised')
  })

  it('says that no figure was made of too few shared years, naming the measures, those with no shared year at all among them', () => {
    const few = honestyLines(contextOf({ aFrom: 2005 })).map(line => line.text)
    // temperature and precipitation share 16 years; the five measures the test gives no months share none: all seven are named
    const named = few.find(line => line.startsWith('Too few shared years for a figure (20 are needed): '))!
    expect(named).toContain('Air temperature')
    expect(named).toContain('Sunshine duration')
    expect(named).toContain('Summer days')
  })

  it('says that there is no year in which both have all twelve months', () => {
    const none = honestyLines(contextOf({ aFrom: 2021 })).map(line => line.text)
    expect(none).toContain('Years 1991–2020. No year in which both have all twelve months.')
  })
})

describe('the short line above the table', () => {
  it('says the shared years of the period and how much higher one side stands, in a line', () => {
    expect(briefLine(contextOf())).toBe('Shared years 1991–2020: 30 of 30. A stands 504 m higher than B.')
  })

  it('has no sentence of height where it is equal or not given, and says where no year is shared', () => {
    expect(briefLine(contextOf({ b: { ...HAMBURG, elevation: 515 } }))).toBe('Shared years 1991–2020: 30 of 30.')
    expect(briefLine(contextOf({ b: { ...HAMBURG, elevation: null } }))).toBe('Shared years 1991–2020: 30 of 30.')
    expect(briefLine(contextOf({ aFrom: 2021 }))).toBe('Years 1991–2020. No year in which both have all twelve months. A stands 504 m higher than B.')
  })
})

describe('the rows of the summary', () => {
  it('writes the figures of A and B and the signed difference, kelvin for a temperature', () => {
    const rows = summaryRows(contextOf())
    const temperature = rows.find(row => row.measure === 'temperatureMean')!
    expect(temperature).toMatchObject({ values: ['11.0', '10.0'], differences: [{ minuend: 1, subtrahend: 0, text: '-1.0' }], unit: '°C', differenceUnit: 'K', years: 30, fewerThanHeading: false, note: null })
    expect(temperature.differences[0]!.speech).toBe('B is 1.0 K lower than A')
    const rain = rows.find(row => row.measure === 'precipitation')!
    // 12 months of 60 and of 50 mm
    expect(rain).toMatchObject({ values: ['720', '600'], differences: [{ text: '-120' }], unit: 'mm', differenceUnit: 'mm' })
  })

  it('has the sign of a fall as the language\'s minus, and words for a difference that is none', () => {
    // the second of the two as the reference
    const swapped = { ...contextOf({ a: HAMBURG, b: MUNICH }), reference: 1 }
    const rows = summaryRows({ ...swapped, rollups: rollUpAll([{ temperatureMean: months(1991, 2020, () => 10), precipitation: months(1991, 2020, () => 50) }, { temperatureMean: months(1991, 2020, () => 11), precipitation: months(1991, 2020, () => 50) }], WINDOW) })
    expect(rows.find(row => row.measure === 'temperatureMean')!.differences[0]!.text).toBe('-1.0')
    expect(rows.find(row => row.measure === 'temperatureMean')!.differences[0]!.speech).toBe('B is 1.0 K lower than A')
    expect(rows.find(row => row.measure === 'precipitation')!.differences[0]!.speech).toBe('B and A are equal at this precision')
  })

  it('writes one more decimal for a difference that would round to nothing, and says equal only where it is none', () => {
    const rows = summaryRows({ ...contextOf(), rollups: rollUpAll([{ summerDays: months(1991, 2020, () => 0.4) }, { summerDays: months(1991, 2020, () => 0.3) }], WINDOW) })
    const summer = rows.find(row => row.measure === 'summerDays')!
    // 4.8 and 3.6 days a year, 1.2 apart; and with 0.45 against 0.4 a month, 5.4 against 4.8
    expect(summer.differences[0]!.text).toBe('-1')
    const near = summaryRows({ ...contextOf(), rollups: rollUpAll([{ summerDays: months(1991, 2020, () => 0.38) }, { summerDays: months(1991, 2020, () => 0.37) }], WINDOW) }).find(row => row.measure === 'summerDays')!
    // 4.56 and 4.44: both 5 and 4 at no decimals, the difference 0.12 is written with one
    expect(near).toMatchObject({ values: ['5', '4'], differences: [{ text: '-0.1' }] })
    expect(near.differences[0]!.speech).toBe('B is 0.1 days lower than A')
  })

  it('has the unit of the measure where the answer holds no series of it, and days only for a count', () => {
    const rows = summaryRows({ ...contextOf(), units: {} })
    expect(rows.map(row => row.unit)).toEqual(['°C', '°C', '°C', 'mm', 'h', 'days', 'days'])
    expect(rows.find(row => row.measure === 'temperatureMax')!.differenceUnit).toBe('K')
  })

  it('writes no number for a measure with too few shared years and says why, in the row', () => {
    const rows = summaryRows(contextOf({ aFrom: 2005 }))
    const temperature = rows.find(row => row.measure === 'temperatureMean')!
    expect(temperature).toMatchObject({ values: null, differences: [], years: 16 })
    expect(temperature.note).toBe('No figure: shared years 16, at least 20 are needed.')
  })

  it('says how many years a measure has where it has fewer than the heading, and nothing where it has as many', () => {
    const context = contextOf({ lackingB: [2001, 2002] })
    // temperature and rain both lack the two years here, so give the rain more
    const rollups = rollUpAll([
      { temperatureMean: months(1991, 2020, () => 10), precipitation: months(1991, 2020, () => 50) },
      { temperatureMean: months(1991, 2020, () => 10), precipitation: months(1991, 2020, () => 50, [2001, 2002, 2003]) },
    ], WINDOW)
    const rows = summaryRows({ ...context, rollups, overlap: overlapOf(rollups, WINDOW) })
    expect(rows.find(row => row.measure === 'temperatureMean')).toMatchObject({ years: 30, fewerThanHeading: false, note: null })
    expect(rows.find(row => row.measure === 'precipitation')).toMatchObject({ years: 27, fewerThanHeading: true, note: 'Years: 27' })
  })

  it('has a row for each of the seven measures, in order, with days as the unit of a count', () => {
    const rows = summaryRows(contextOf())
    expect(rows.map(row => row.measure)).toEqual(COMPARE_MEASURES.map(measure => measure.id))
    expect(rows.find(row => row.measure === 'frostDays')!.unit).toBe('days')
  })

  it('writes the numbers in the language\'s way', () => {
    const rows = summaryRows({ ...contextOf(), language: 'de' })
    expect(rows.find(row => row.measure === 'temperatureMean')!.values![0]).toBe('11,0')
  })

  it('calls the unit of a difference of temperatures kelvin and no other unit anything else', () => {
    expect(differenceUnit(COMPARE_MEASURES[0]!, '°C')).toBe('K')
    expect(differenceUnit(COMPARE_MEASURES[3]!, 'mm')).toBe('mm')
  })
})

describe('the labels', () => {
  it('say what a figure is of: the year in the table, the month in a chart of the months', () => {
    const [mean, , , rain] = COMPARE_MEASURES
    expect(measureLabel(mean!, t, 'year')).toBe('Air temperature, mean of the year')
    expect(measureLabel(mean!, t, 'month')).toBe('Air temperature, mean of the month')
    expect(measureLabel(rain!, t, 'year')).toBe('Precipitation, total of the year')
    expect(measureLabel(rain!, t, 'month')).toBe('Precipitation, total of the month')
  })
})

describe('the months', () => {
  it('names the twelve months in the language, January first', () => {
    expect(monthNames('en', 'long')[0]).toBe('January')
    expect(monthNames('de', 'long')[2]).toBe('März')
    expect(monthNames('en', 'narrow')).toHaveLength(12)
  })

  it('has a row for each month with A, B and the difference at one decimal', () => {
    const rollup = contextOf().rollups.find(entry => entry.measure === 'temperatureMean')!
    const rows = monthRows(rollup, 'en', '–')
    expect(rows).toHaveLength(12)
    expect(rows[0]).toEqual(['January', '11.0', '10.0', '-1.0'])
  })

  it('has a dash for a month with no figure', () => {
    const rollup = contextOf({ aFrom: 2005 }).rollups.find(entry => entry.measure === 'temperatureMean')!
    expect(monthRows(rollup, 'en', '–')[0]).toEqual(['January', '–', '–', '–'])
  })
})

describe('the distance between the stations', () => {
  it('is the great-circle distance, and none where a position is missing', () => {
    expect(distanceBetween(MUNICH, HAMBURG)).toBeGreaterThan(600)
    expect(distanceBetween(MUNICH, HAMBURG)).toBeLessThan(640)
    expect(distanceBetween(MUNICH, { ...HAMBURG, latitude: null })).toBeNull()
  })
})

describe('the file', () => {
  const context = contextOf()
  const comments = ['Compare', ...honestyLines(context).map(line => line.text), 'Source: Deutscher Wetterdienst']
  const csv = compareCsv(context, comments)
  const lines = csv.replace('﻿', '').split('\n')

  it('starts with a byte order mark and carries what was compared, over what and the credit as comment lines', () => {
    expect(csv.startsWith('﻿')).toBe(true)
    const header = lines.filter(line => line.startsWith('# '))
    expect(header.join('\n')).toContain('# A: München-Stadt (station 03379), 515 m above sea level.')
    expect(header.join('\n')).toContain('# Years 1991–2020. Years in which both have all twelve months: 30 of 30.')
    expect(header.join('\n')).toContain('# Source: Deutscher Wetterdienst')
    expect(header.every(line => !line.includes('\n'))).toBe(true)
  })

  it('has one table: the year and the twelve months of each measure, A, B and B - A, and the years they rest on', () => {
    const table = lines.filter(line => !line.startsWith('# ') && line !== '')
    expect(table[0]).toBe('Measure,Unit,Year or month,A,B,B - A,Shared years')
    expect(table).toHaveLength(1 + 7 * 13)
    // the unit cell says the unit of the difference where it is another one
    expect(table[1]).toBe('Air temperature,°C (B - A: K),Year,11,10,-1,30')
    expect(table[2]).toBe('Air temperature,°C (B - A: K),January,11,10,-1,30')
    expect(table.find(line => line.startsWith('Precipitation,'))).toBe('Precipitation,mm,Year,720,600,-120,30')
    // plain numbers with a point whatever the language
    expect(csv).not.toContain('11,0')
  })

  it('has empty cells for a measure with no figure, and says how many years it has', () => {
    const short = compareCsv(contextOf({ aFrom: 2005 }), ['x'])
    expect(short).toContain('Air temperature,°C (B - A: K),Year,,,,16')
  })

  it('names the file by the stations and the years', () => {
    expect(compareFilename([MUNICH, HAMBURG], WINDOW, 'csv')).toBe('compare_03379_01975_1991-2020.csv')
  })
})

describe('three sides (GH-4871)', () => {
  const BERLIN: SideFacts = { letter: 'C', id: '00433', name: 'Berlin-Tempelhof', elevation: null, latitude: 52.4676, longitude: 13.4021, place: null }
  const sides = [10, 11, 12].map(value => ({ temperatureMean: months(1991, 2020, () => value) }))
  const rollups = rollUpAll(sides, WINDOW)
  const context: ReportContext = { ...contextOf(), sides: [MUNICH, HAMBURG, BERLIN], reference: 1, sharedByCount: [30, 30], rollups, overlap: overlapOf(rollups, WINDOW) }

  it('writes the file and the month rows with each side\'s difference from the reference', () => {
    const lines = compareCsv(context, []).replace('\uFEFF', '').split('\n')
    expect(lines[0]).toBe('Measure,Unit,Year or month,A,B,C,A - B,C - B,Shared years')
    expect(lines[1]).toBe('Air temperature,"°C (A - B, C - B: K)",Year,10,11,12,-1,1,30')
    expect(monthRows(rollups[0]!, 'en', '–', 1)[0]).toEqual(['January', '10.0', '11.0', '12.0', '-1.0', '+1.0'])
  })

  it('names the side whose height is not given', () => {
    const text = honestyLines(context).map(line => line.text)
    expect(text).toContain('The height of C is not given, so it cannot be compared.')
    expect(text).toContain('A stands 504 m higher than B.')
  })
})

describe('a side that is an estimate for a place (GH-5424)', () => {
  const KIEL: SideFacts = { letter: 'B', id: 'estimate_54.3230_10.1390', name: 'Estimate for Kiel', elevation: null, latitude: 54.323, longitude: 10.139, place: null, estimate: { place: 'Kiel', stations: 3, heights: [2, 60], nearby: null } }

  function mixed(b: SideFacts = KIEL, years: [number, number] = [1991, 2020]): ReportContext {
    const station = { temperatureMean: months(1991, 2020, () => 10), frostDays: months(1991, 2020, () => 5) }
    const estimate = { temperatureMean: months(...years, () => 9) }
    const rollups = rollUpAll([station, estimate], WINDOW, 'dwd', [false, true])
    return { sides: [MUNICH, b], reference: 0, sharedByCount: [overlapOf(rollups, WINDOW).shared], period: WINDOW, rollups, overlap: overlapOf(rollups, WINDOW), units: {}, outage: false, language: 'en', t }
  }

  it('keeps the frost days of the station, says that there is no estimate and gives no difference', () => {
    const rows = summaryRows(mixed())
    const frost = rows.find(row => row.measure === 'frostDays')!
    expect(frost.values).toEqual(['60', ''])
    expect(frost.noEstimate).toEqual([false, true])
    expect(frost.differences).toEqual([])
    expect(frost.note).toBeNull()
    const temperature = rows.find(row => row.measure === 'temperatureMean')!
    expect(temperature.values).toEqual(['10.0', '9.0'])
    expect(temperature.differences).toHaveLength(1)
    expect(temperature.noEstimate).toBeUndefined()
  })

  it('writes the station\'s frost days in the file, with the estimate\'s cell and the difference empty', () => {
    const csv = compareCsv(mixed(), honestyLines(mixed()).map(line => line.text))
    expect(csv).toContain('Frost days,days,Year,60,,,30')
    expect(csv).toContain('# B: Kiel, an estimate and not a measurement')
    expect(csv).toContain('# Frost days and summer days are not estimated')
  })

  it('says what the estimate was made from, warns of heights far apart and names a station at the place', () => {
    const text = honestyLines(mixed()).map(line => line.text)
    expect(text).toContain('B: the stations used for Kiel stand between 2 and 60 m above sea level. The height of the place is not known and nothing is corrected for height.')
    expect(text.some(line => line.startsWith('A and B are '))).toBe(true)
    expect(text).not.toContain('The height of a station is not given, so the heights cannot be compared.')
    const far = honestyLines(mixed({ ...KIEL, estimate: { place: 'Kiel', stations: 3, heights: [10, 900], nearby: { name: 'Kiel-Holtenau', distanceKm: 0.5 } } })).map(line => line.text)
    expect(far.some(line => line.includes('can be off by more than usual'))).toBe(true)
    expect(far.some(line => line.startsWith('B: the station Kiel-Holtenau is '))).toBe(true)
  })

  it('says that the estimate has too few years, where that is why there is no figure', () => {
    const row = summaryRows(mixed(KIEL, [2011, 2020])).find(entry => entry.measure === 'temperatureMean')!
    expect(row.values).toBeNull()
    expect(row.note).toBe('No figure: the estimate for B has every month in only 10 years, at least 20 are needed.')
    // the station's own counts are not taken away by the estimate
    expect(summaryRows(mixed(KIEL, [2011, 2020])).find(entry => entry.measure === 'frostDays')!.values).toEqual(['60', ''])
  })
})

describe('a side that is an estimate, what the heading and the lines say (GH-5424)', () => {
  const KIEL: SideFacts = { letter: 'B', id: 'estimate_54.3230_10.1390', name: 'Estimate for Kiel', elevation: null, latitude: 54.323, longitude: 10.139, place: null, estimate: { place: 'Kiel', stations: 3, heights: [10, 900], nearby: null } }
  function short(): ReportContext {
    const rollups = rollUpAll([{ temperatureMean: months(1991, 2020, () => 10), frostDays: months(1991, 2020, () => 5) }, { temperatureMean: months(2011, 2020, () => 9) }], WINDOW, 'dwd', [false, true])
    return { sides: [MUNICH, KIEL], reference: 0, sharedByCount: [overlapOf(rollups, WINDOW).shared], period: WINDOW, rollups, overlap: overlapOf(rollups, WINDOW), units: {}, outage: false, language: 'en', t }
  }

  it('counts the shared years by the measures the estimate takes part in, not by the frost days', () => {
    expect(short().overlap.shared).toBe(10)
  })

  it('keeps the warning of heights out from behind the control, and does not call the estimate measured', () => {
    const lines = honestyLines(short())
    expect(lines.find(line => line.text.includes('can be off by more than usual'))?.group).toBe('left')
    expect(lines.some(line => line.text.includes('as measured'))).toBe(false)
  })
})
