import { describe, expect, it } from 'vitest'
import {
  durationLabel,
  KOSTRA_CURRENT_VERSION,
  KOSTRA_CURVE_COLOURS,
  KOSTRA_VERSIONS,
  linkPoint,
  linkVersion,
  parseKostra,
  pointText,
  quantityOf,
  queryOfPoint,
  queryOfVersion,
  roundLinkCoordinate,
} from '../../app/utils/kostra'
import { depthOf, DURATIONS, DURATIONS_2010R, kostraAnswer, RETURN_PERIODS } from '../helpers/kostra-answer'

// The Heavy-rainfall tool's reading of DWD's design rainfall (GH-4500): the table of an answer, the labels of the durations, the point
// and the version in the link and the cell on the map (the corners the answer gives, GH-4593).

function t(key: string, named: Record<string, unknown> = {}) {
  return ({ 'kostra.duration.minutes': `${named.n} min`, 'kostra.duration.hours': `${named.n} h`, 'kostra.duration.days': `${named.n} d` })[key] ?? key
}

describe('the durations and return periods', () => {
  it('are those the answer names: the 22 and the 9 of 2020, in the order of the table', () => {
    const table = parseKostra(kostraAnswer())!
    expect(table.durations).toEqual(DURATIONS)
    expect(table.durations).toHaveLength(22)
    expect(table.returnPeriods).toEqual(RETURN_PERIODS)
    expect(table.returnPeriods).toHaveLength(9)
  })

  it('are the 18 of 2010R, which stops at 72 hours, with the same 9 return periods', () => {
    const table = parseKostra(kostraAnswer({ version: '2010R' }))!
    expect(table.durations).toEqual(DURATIONS_2010R)
    expect(table.durations).toHaveLength(18)
    expect(table.durations.at(-1)).toBe(4320)
    expect(table.returnPeriods).toEqual(RETURN_PERIODS)
    expect(table.rows).toHaveLength(18)
  })

  it('are sorted whatever order the answer lists its values in', () => {
    const answer = kostraAnswer()
    answer.values.reverse()
    const table = parseKostra(answer)!
    expect(table.durations).toEqual(DURATIONS)
    expect(table.rows[table.durations.indexOf(60)]![8]!.depthMm).toBe(depthOf(60, 100))
  })

  it('fit the colours of the curves, which are nine', () => {
    for (const version of KOSTRA_VERSIONS)
      expect(parseKostra(kostraAnswer({ version }))!.returnPeriods.length).toBeLessThanOrEqual(KOSTRA_CURVE_COLOURS.light.length)
  })
})

describe('the version', () => {
  it('is the current one first, and the answer names it', () => {
    expect([...KOSTRA_VERSIONS]).toEqual(['2020', '2010R'])
    expect(KOSTRA_CURRENT_VERSION).toBe('2020')
    expect(parseKostra(kostraAnswer())!).toMatchObject({ version: '2020', edition: 'KOSTRA-DWD-2020' })
    expect(parseKostra(kostraAnswer({ version: '2010R' }))!).toMatchObject({ version: '2010R', edition: 'KOSTRA-DWD-2010R' })
  })

  it('takes the version from the edition where an answer names only that', () => {
    const answer: Record<string, unknown> = { ...kostraAnswer({ version: '2010R' }) }
    delete answer.version
    expect(parseKostra(answer)!.version).toBe('2010R')
  })

  it('has no uncertainty in 2010R, which has the depth and an intensity derived from it, and all three in 2020', () => {
    expect(parseKostra(kostraAnswer())).toMatchObject({ hasIntensity: true, hasUncertainty: true })
    const old = parseKostra(kostraAnswer({ version: '2010R' }))!
    expect(old).toMatchObject({ hasIntensity: true, hasUncertainty: false })
    const entry = old.rows[old.durations.indexOf(60)]![8]!
    expect(entry).toMatchObject({ depthMm: depthOf(60, 100), uncertaintyPercent: null })
    expect(entry.intensity).toBeCloseTo(depthOf(60, 100) / 60 * 10000 / 60, 0)
  })

  it('has no intensity where an answer has none (a version that derives none)', () => {
    const answer = kostraAnswer({ version: '2010R' })
    for (const value of answer.values)
      value.intensity_l_s_ha = null
    expect(parseKostra(answer)).toMatchObject({ hasIntensity: false, hasUncertainty: false })
  })

  it('is read from the link in any case, and is the current one where the link names none or another', () => {
    expect(linkVersion({ version: '2010R' })).toBe('2010R')
    expect(linkVersion({ version: '2010r' })).toBe('2010R')
    expect(linkVersion({ version: [' 2010R ', '2020'] })).toBe('2010R')
    expect(linkVersion({ version: '2020' })).toBe('2020')
    for (const query of [{}, { version: '' }, { version: '1999' }, { version: ['x'] }, { version: 2010 }])
      expect(linkVersion(query)).toBe('2020')
  })

  it('is left out of the link where it is the current one, and goes round', () => {
    expect(queryOfVersion('2020')).toEqual({})
    expect(queryOfVersion('2010R')).toEqual({ version: '2010R' })
    for (const version of KOSTRA_VERSIONS)
      expect(linkVersion(queryOfVersion(version))).toBe(version)
  })
})

describe('parseKostra', () => {
  it('reads the cell, the edition and the credit of an answer', () => {
    const table = parseKostra(kostraAnswer())!
    expect(table.cell).toMatchObject({ indexRc: '144197', latitude: 50.747211, longitude: 13.777738 })
    expect(table.edition).toBe('KOSTRA-DWD-2020')
    expect(table.credit?.attribution).toBe('Source: Deutscher Wetterdienst')
    expect(table.credit?.license?.name).toBe('CC BY 4.0')
  })

  it('puts every value in the row of its duration and the column of its return period', () => {
    const table = parseKostra(kostraAnswer())!
    expect(table.rows).toHaveLength(22)
    expect(table.rows.every(row => row.length === 9)).toBe(true)
    // 1 h is the 7th duration, 100 years the 9th period
    const entry = table.rows[table.durations.indexOf(60)]![table.returnPeriods.indexOf(100)]!
    expect(entry.depthMm).toBe(depthOf(60, 100))
    expect(entry.intensity).toBeCloseTo(depthOf(60, 100) / 60 * 10000 / 60, 0)
    expect(entry.uncertaintyPercent).toBe(12)
  })

  it('keeps a value DWD gives none for as a gap, not a zero', () => {
    const table = parseKostra(kostraAnswer({ missing: [[60, 100]] }))!
    const row = table.rows[table.durations.indexOf(60)]!
    expect(row[8]).toEqual({ depthMm: null, intensity: null, uncertaintyPercent: null })
    expect(quantityOf(row[8]!, 'depth')).toBeNull()
    expect(quantityOf(row[7]!, 'depth')).toBe(depthOf(60, 50))
  })

  it('reads a table with holes: a pair the answer does not name is a gap', () => {
    const answer = kostraAnswer()
    answer.values = [
      { duration_minutes: 7, return_period_years: 1, depth_mm: 1, intensity_l_s_ha: 1, uncertainty_percent: 1 },
      { duration_minutes: 5, return_period_years: 4, depth_mm: 1, intensity_l_s_ha: 1, uncertainty_percent: 1 },
      answer.values[0]!,
    ]
    const table = parseKostra(answer)!
    // the table has the durations and return periods the values name: 7 minutes and 4 years are there, with one value
    // where the answer has one, and a hole where it has none
    expect(table.durations).toEqual([5, 7])
    expect(table.returnPeriods).toEqual([1, 4])
    expect(table.rows.flat().filter(entry => entry !== null)).toHaveLength(3)
    expect(table.rows[0]![0]!.depthMm).toBe(depthOf(5, 1))
    expect(table.rows[1]![1]).toBeNull()
  })

  it.each([
    ['nothing', null],
    ['a text, as a proxy\'s page is', '<html></html>'],
    ['an answer with no cell', { values: [] }],
    ['an answer with no values', { cell: { index_rc: '1', latitude: 50, longitude: 10 } }],
    ['a cell with no centre', { cell: { index_rc: '1' }, values: [] }],
  ])('is not a table: %s', (_what, answer) => {
    expect(parseKostra(answer)).toBeNull()
  })
})

describe('quantityOf', () => {
  it('is the depth or the intensity of an entry, and nothing of no entry', () => {
    const entry = { depthMm: 12.5, intensity: 41.7, uncertaintyPercent: 11 }
    expect(quantityOf(entry, 'depth')).toBe(12.5)
    expect(quantityOf(entry, 'intensity')).toBe(41.7)
    expect(quantityOf(null, 'depth')).toBeNull()
  })
})

describe('durationLabel', () => {
  it('writes minutes under an hour, and where the minutes are not a whole number of hours', () => {
    expect(durationLabel(5, t)).toBe('5 min')
    expect(durationLabel(45, t)).toBe('45 min')
    expect(durationLabel(90, t)).toBe('90 min')
  })

  it('writes a whole number of hours under a day in h', () => {
    expect(durationLabel(60, t)).toBe('1 h')
    expect(durationLabel(120, t)).toBe('2 h')
    expect(durationLabel(540, t)).toBe('9 h')
    expect(durationLabel(720, t)).toBe('12 h')
  })

  it('writes a whole number of days in d', () => {
    expect(durationLabel(1440, t)).toBe('1 d')
    expect(durationLabel(4320, t)).toBe('3 d')
    expect(durationLabel(10080, t)).toBe('7 d')
  })

  it('gives every one of the 22 durations a label of its own', () => {
    const labels = DURATIONS.map(minutes => durationLabel(minutes, t))
    expect(new Set(labels).size).toBe(22)
    expect(labels).toEqual(['5 min', '10 min', '15 min', '20 min', '30 min', '45 min', '1 h', '90 min', '2 h', '3 h', '4 h', '6 h', '9 h', '12 h', '18 h', '1 d', '2 d', '3 d', '4 d', '5 d', '6 d', '7 d'])
  })
})

describe('the point in the link', () => {
  it('is read from lat and lon', () => {
    expect(linkPoint({ lat: '50.7313', lon: '13.7516' })).toEqual({ latitude: 50.7313, longitude: 13.7516 })
    expect(linkPoint({ lat: '-33.87', lon: '-151.2' })).toEqual({ latitude: -33.87, longitude: -151.2 })
    // the first of a repeated parameter
    expect(linkPoint({ lat: ['50.1', '51'], lon: ['8.7'] })).toEqual({ latitude: 50.1, longitude: 8.7 })
    // a decimal number as a link writes it: a sign, a bare fraction and a trailing point are decimals too
    expect(linkPoint({ lat: '+50.5', lon: '.5' })).toEqual({ latitude: 50.5, longitude: 0.5 })
    expect(linkPoint({ lat: '50.', lon: ' 8 ' })).toEqual({ latitude: 50, longitude: 8 })
  })

  it.each([
    ['no point', {}],
    ['a latitude alone', { lat: '50' }],
    ['a longitude alone', { lon: '8' }],
    ['text', { lat: 'north', lon: 'east' }],
    ['empty values', { lat: '', lon: ' ' }],
    ['a latitude beyond 90', { lat: '91', lon: '8' }],
    ['a longitude beyond 180', { lat: '50', lon: '181' }],
    ['infinity', { lat: '1e999', lon: '8' }],
    ['a hexadecimal number, which Number reads as 52', { lat: '0x34', lon: '8' }],
    ['an exponent, which Number reads as 10', { lat: '1e1', lon: '8' }],
    ['a binary and an octal number', { lat: '0b11', lon: '0o7' }],
    ['text round a number', { lat: '50 north', lon: '8' }],
    ['a comma for the point', { lat: '50,7', lon: '8' }],
    ['a sign alone or a point alone', { lat: '-', lon: '.' }],
  ])('is none for %s', (_what, query) => {
    expect(linkPoint(query)).toBeNull()
  })

  it('goes round: a point written to the link is the point read from it, to its four decimals', () => {
    const point = { latitude: 50.731299, longitude: 13.751601 }
    const query = queryOfPoint(point)
    expect(query).toEqual({ lat: '50.7313', lon: '13.7516' })
    expect(linkPoint(query)).toEqual({ latitude: 50.7313, longitude: 13.7516 })
    // and what is read from a link is written back as it was
    expect(queryOfPoint(linkPoint(query)!)).toEqual(query)
  })

  it('is written with a point and never in exponent form', () => {
    expect(queryOfPoint({ latitude: 0.00001, longitude: -0.00004 })).toEqual({ lat: '0', lon: '0' })
    expect(queryOfPoint({ latitude: 1e-7, longitude: 52.00005 })).toEqual({ lat: '0', lon: '52.0001' })
    expect(roundLinkCoordinate(13.75155)).toBe(13.7516)
    expect(pointText({ latitude: 50.7, longitude: 13.75 })).toBe('50.7000, 13.7500')
  })
})

describe('the cell on the map', () => {
  const corners = [[50.77, 13.73], [50.77, 13.82], [50.72, 13.82], [50.72, 13.73]]

  it('is the four corners the answer gives, north-west first, as latitude and longitude', () => {
    const table = parseKostra(kostraAnswer({ cell: { index_rc: '144197', row: 144, column: 197, latitude: 50.747211, longitude: 13.777738, corners } }))!
    expect(table.cell.corners).toEqual(corners)
  })

  it('is each version\'s own: the answer of 2010R has the corners of its cell', () => {
    const table = parseKostra(kostraAnswer({ version: '2010R' }))!
    expect(table.cell.corners).toHaveLength(4)
    expect(table.cell.indexRc).toBe('70029')
  })

  it.each([
    ['none', undefined],
    ['three', [[1, 2], [3, 4], [5, 6]]],
    ['a corner that is no pair', [[1, 2], [3, 4], [5, 6], [7]]],
    ['a corner that is no number', [[1, 2], [3, 4], [5, 6], ['x', 8]]],
    ['text', 'corners'],
  ])('is none where the answer has %s', (_what, value) => {
    const answer = kostraAnswer()
    const cell = { ...answer.cell, corners: value } as Record<string, unknown>
    if (value === undefined)
      delete cell.corners
    expect(parseKostra({ ...answer, cell })!.cell.corners).toBeNull()
  })
})

describe('the colours of the curves', () => {
  const luminance = (hex: string) => {
    const [r, g, b] = [1, 3, 5].map(i => Number.parseInt(hex.slice(i, i + 2), 16) / 255).map(c => c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4) as [number, number, number]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b
  }
  const contrast = (a: string, b: string) => (Math.max(luminance(a), luminance(b)) + 0.05) / (Math.min(luminance(a), luminance(b)) + 0.05)

  it('are nine, one for each return period, in each scheme', () => {
    expect(KOSTRA_CURVE_COLOURS.light).toHaveLength(9)
    expect(KOSTRA_CURVE_COLOURS.dark).toHaveLength(9)
  })

  it.each([
    ['by day, on the white of a card', 'light' as const, '#ffffff'],
    ['at night, on the dark card (--ui-bg)', 'dark' as const, '#12233f'],
  ])('clear 3:1 against the paper they are drawn on, %s (WCAG 1.4.11)', (_when, scheme, paper) => {
    for (const colour of KOSTRA_CURVE_COLOURS[scheme])
      expect(contrast(colour, paper), colour).toBeGreaterThanOrEqual(3)
  })

  it('go from light to dark by day and from dark to light at night: the longer the return period, the stronger the line', () => {
    const light = KOSTRA_CURVE_COLOURS.light.map(luminance)
    const dark = KOSTRA_CURVE_COLOURS.dark.map(luminance)
    expect([...light].sort((a, b) => b - a)).toEqual(light)
    expect([...dark].sort((a, b) => a - b)).toEqual(dark)
  })
})
