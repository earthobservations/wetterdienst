import type { FilesInput } from '../../app/utils/file-window'
import { describe, expect, it } from 'vitest'
import { filesByParameter, filesOfRecords, filesOfWindow, recordsWithinFiles, startWithinFiles } from '../../app/utils/file-window'
import counts from '../fixtures/file-counts.json'

const fmi: FilesInput = { provider: 'fmi', network: 'observation', resolution: 'hourly', records: [], stationCount: 1, parameterCount: 1, maxFiles: 1000, startDate: '1959-01-01', endDate: '2020-01-01' }

describe('startWithinFiles', () => {
  it('moves the start of a range whose files would pass the limit', () => {
    // 1000 weeks, both days included
    expect(startWithinFiles(fmi)).toBe('2000-11-02')
  })

  it('shares the files among the stations', () => {
    expect(startWithinFiles({ ...fmi, stationCount: 4 })).toBe('2015-03-19')
  })

  it('counts every station over the whole range, one that has closed as well', () => {
    const active = { start: '1900-01-01' }
    const closed = { start: '1950-01-01', end: '1970-12-31' }
    const eccc: FilesInput = { ...fmi, provider: 'eccc', resolution: 'daily', records: [active, ...Array.from<typeof closed>({ length: 14 }).fill(closed)], stationCount: 15, startDate: '1900-01-01', endDate: '2026-12-29' }
    // the closed ones are read from 1940 on, ten years before their list says
    expect(startWithinFiles(eccc)).toBe('1961-01-01')
    // without dates each is read over its own record: 127 years and 14 times 21
    expect(recordsWithinFiles(eccc)).toBe(true)
    expect(recordsWithinFiles({ ...eccc, maxFiles: 400 })).toBe(false)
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

// the server's own counts (`TimeseriesValues._count_files`), which `tests/ui/test_files_limit.py` holds these cases to
describe('the files of a request, as the server counts them', () => {
  it.each(counts)('$name', (counted) => {
    const input: FilesInput = {
      ...counted,
      records: counted.stations,
      stationCount: counted.stations.length,
      parameterCount: counted.parameters.length,
      maxFiles: 1000,
      startDate: counted.startDate ?? '',
      endDate: counted.endDate ?? '',
    }
    expect(counted.startDate ? filesOfWindow(input) : filesOfRecords(input)).toBe(counted.files)
  })

  it('names the providers whose parameters have files of their own', () => {
    expect(['chmi', 'geosphere', 'fmi', 'eccc'].filter(filesByParameter)).toEqual(['chmi', 'geosphere'])
  })
})
