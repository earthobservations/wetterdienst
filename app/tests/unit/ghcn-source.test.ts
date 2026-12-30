import { describe, expect, it } from 'vitest'
import { checkRunningYear, readFromMirror } from '../helpers/ghcn-source'

// What the GHCN stripes e2e decides from (GH-4387): whether the backend read a station from the AWS mirror while NCEI was down, and
// what that leaves of the check of the running year.

const warning = (code: string) => ({ code, message: '...' })
function years(last: number, value: number | null = null) {
  return [
    { timestamp: '1869-01-01T00:00:00+00:00', value: 11.2 },
    { timestamp: `${last - 1}-01-01T00:00:00+00:00`, value: 13.5 },
    { timestamp: `${last}-01-01T00:00:00+00:00`, value },
  ]
}

describe('readFromMirror', () => {
  it('is true for an answer with the source-fallback warning, among others', () => {
    expect(readFromMirror({ values: [], metadata: { warnings: [warning('parameter-without-rows'), warning('source-fallback')] } })).toBe(true)
  })

  it('is false for an answer without it, and for one that carries no warnings at all', () => {
    expect(readFromMirror({ metadata: { warnings: [warning('file-skipped')] } })).toBe(false)
    expect(readFromMirror({ metadata: { warnings: [] } })).toBe(false)
    expect(readFromMirror({ metadata: {} })).toBe(false)
    expect(readFromMirror({ metadata: { warnings: null } })).toBe(false)
    expect(readFromMirror({})).toBe(false)
    expect(readFromMirror(null)).toBe(false)
    expect(readFromMirror({ metadata: { warnings: [null, 'source-fallback'] } })).toBe(false)
  })
})

/** A day on which the running year, 2026, may have no value */
const MAY = new Date('2026-05-15T12:00:00Z')

describe('checkRunningYear', () => {
  it('without the warning asks for the running year with no value, and checks it', () => {
    expect(checkRunningYear(years(2026), MAY, false)).toEqual({ checked: true, problem: null })
  })

  it('without the warning fails when the last year is 2025 in 2026 (NCEI answered without the running year)', () => {
    const { checked, problem } = checkRunningYear(years(2025), MAY, false)
    expect(checked).toBe(true)
    expect(problem).toContain('not the running 2026')
  })

  it('without the warning fails when the running year has a value', () => {
    expect(checkRunningYear(years(2026, 12.1), MAY, false).problem).toContain('not null')
  })

  it('with the warning accepts a last year before the running one, and says the running year was not checked', () => {
    expect(checkRunningYear(years(2025), MAY, true)).toEqual({ checked: false, problem: null })
    expect(checkRunningYear(years(2026), MAY, true)).toEqual({ checked: false, problem: null })
  })

  it('with the warning accepts a value for a year that is over: the mirror\'s file may end at any year\'s end', () => {
    expect(checkRunningYear(years(2025, 12.1), MAY, true)).toEqual({ checked: false, problem: null })
  })

  it('with the warning still fails for a running year with a value, and for no years', () => {
    expect(checkRunningYear(years(2026, 12.1), MAY, true).problem).toContain('not null')
    expect(checkRunningYear([], MAY, true).problem).toContain('no years')
  })

  const on = (date: string) => new Date(`${date}T12:00:00Z`)

  it.each([
    ['2026-12-26', false],
    ['2026-12-27', true],
    ['2026-12-31', true],
  ])('on %s lets the running year have a value: %s', (date, allowed) => {
    for (const mirror of [false, true]) {
      expect(checkRunningYear(years(2026, 12.1), on(date), mirror).problem === null).toBe(allowed)
      expect(checkRunningYear(years(2026), on(date), mirror).problem).toBeNull()
    }
    expect(checkRunningYear(years(2025), on(date), false).problem).toContain('not the running 2026')
  })

  it.each([
    ['2027-01-01', true],
    ['2027-01-02', true],
    ['2027-01-10', true],
    ['2027-01-11', false],
  ])('on %s accepts the year just over as the last one: %s', (date, allowed) => {
    for (const row of [years(2026), years(2026, 12.1)])
      expect(checkRunningYear(row, on(date), false).problem === null).toBe(allowed)
    // a running year that has begun has no value, and the year before the one just over is too old
    expect(checkRunningYear(years(2027), on(date), false).problem).toBeNull()
    expect(checkRunningYear(years(2027, 1.5), on(date), false).problem).toContain('not null')
    expect(checkRunningYear(years(2025), on(date), false).problem).toContain('not the running 2027')
  })
})
