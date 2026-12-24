import { describe, expect, it } from 'vitest'
import { lastDaysRange } from '../../app/utils/row-window'

const now = Date.parse('2026-03-10T15:00:00Z')
const of = (input: Partial<Parameters<typeof lastDaysRange>[0]>) => lastDaysRange({ resolution: 'daily', stationCount: 1, parameterCount: 1, future: false, now, ...input })

describe('the last days a required range starts with (GH-4868)', () => {
  it.each([
    ['1_minute', '2026-03-07'],
    ['15_minutes', '2026-03-07'],
    ['hourly', '2026-02-08'],
    ['daily', '2026-02-08'],
    ['monthly', '2025-03-10'],
    ['annual', '2016-03-10'],
  ] as const)('starts %s data at %s', (resolution, startDate) => {
    expect(of({ resolution })).toEqual({ startDate, endDate: '2026-03-10' })
  })

  it('keeps to what the date form takes of a high resolution', () => {
    // 100,000 values: one day of 1,440 readings of 50 parameters is 72,000, two are too many
    expect(of({ resolution: '1_minute', parameterCount: 50 })).toEqual({ startDate: '2026-03-09', endDate: '2026-03-10' })
    expect(of({ resolution: '1_minute', parameterCount: 100 })).toEqual({ startDate: '2026-03-10', endDate: '2026-03-10' })
  })

  it('keeps to the rows the server sends at once', () => {
    // hourly, 100 stations of 20 parameters: 48,000 rows a day, so 10 days of a limit of 500,000
    expect(of({ resolution: 'hourly', stationCount: 100, parameterCount: 20, maxRows: 500_000 })).toEqual({ startDate: '2026-02-28', endDate: '2026-03-10' })
    expect(of({ resolution: 'hourly', stationCount: 100, parameterCount: 20, maxRows: 0 })).toEqual({ startDate: '2026-02-08', endDate: '2026-03-10' })
  })

  it('starts a forecast today', () => {
    expect(of({ future: true })).toEqual({ startDate: '2026-03-10', endDate: '2026-03-20' })
  })
})
