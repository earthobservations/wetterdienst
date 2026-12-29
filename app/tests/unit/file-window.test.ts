import type { FilesInput } from '../../app/utils/file-window'
import { describe, expect, it } from 'vitest'
import { startWithinFiles } from '../../app/utils/file-window'

const fmi: FilesInput = { provider: 'fmi', network: 'observation', resolution: 'hourly', records: [], stationCount: 1, parameterCount: 1, maxFiles: 1000, startDate: '1959-01-01', endDate: '2020-01-01' }

describe('startWithinFiles', () => {
  it('moves the start of a range whose files would pass the limit', () => {
    // 999 weeks before the end: the 1000th file is the one a window that begins within a week takes
    expect(startWithinFiles(fmi)).toBe('2000-11-09')
  })

  it('shares the files among the stations', () => {
    expect(startWithinFiles({ ...fmi, stationCount: 4 })).toBe('2015-03-26')
  })

  it('counts each station over its own record', () => {
    const closed = { start: '1930-01-01', end: '1960-12-31' }
    const metoffice: FilesInput = { ...fmi, provider: 'metoffice', resolution: 'daily', records: Array.from<typeof closed>({ length: 20 }).fill(closed), stationCount: 20, startDate: '1930-01-01', endDate: '1960-12-31' }
    // 20 stations of 31 years are some 660 files
    expect(startWithinFiles(metoffice)).toBe('1930-01-01')
  })

  it('counts the files of each parameter where a provider keeps them apart, from the first file on', () => {
    const chmi: FilesInput = { ...fmi, provider: 'chmi', stationCount: 3, parameterCount: 4, startDate: '1960-01-01', endDate: '2026-12-29' }
    const start = startWithinFiles(chmi)
    expect(start > '2019-01-01' && start < '2021-01-01').toBe(true)
    expect(startWithinFiles({ ...chmi, parameterCount: 1 })).toBe('1960-01-01')
  })

  it.each([
    ['a range that fits', { ...fmi, startDate: '2019-01-01' }],
    ['no limit', { ...fmi, maxFiles: 0 }],
    ['a provider that is not read file by file', { ...fmi, provider: 'dwd' }],
  ])('leaves %s', (_, input) => {
    expect(startWithinFiles(input)).toBe(input.startDate)
  })
})
