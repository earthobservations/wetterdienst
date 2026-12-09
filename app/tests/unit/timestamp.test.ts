import { afterAll, beforeAll, describe, expect, it } from 'vitest'
import { daysInMonth, timestampDate, timestampFault } from '../../app/utils/timestamp'

describe('timestampDate', () => {
  // a browser an hour east of UTC, where `new Date(text)` reads a time without an offset an hour early
  let zone: string | undefined
  beforeAll(() => {
    zone = process.env.TZ
    process.env.TZ = 'Europe/Berlin'
    // the zone taken up, else the tests pass in UTC against `new Date(text)` as well
    expect(new Date(2020, 0, 1).getTimezoneOffset()).toBe(-60)
  })
  afterAll(() => {
    if (zone === undefined)
      delete process.env.TZ
    else
      process.env.TZ = zone
  })

  it.each([
    // `strftime(timestamp::TIMESTAMP, '%Y-%m-%d %H:%M')`
    ['2020-01-01 00:00', '2020-01-01T00:00:00.000Z'],
    ['2020-01-01T00:00', '2020-01-01T00:00:00.000Z'],
    ['2020-01-01 00:00:00', '2020-01-01T00:00:00.000Z'],
    ['2020-01-01', '2020-01-01T00:00:00.000Z'],
    // the REST API's, and a query's TIMESTAMP as plainRows writes it, to the microsecond
    ['2020-01-01T00:00:00.123456+00:00', '2020-01-01T00:00:00.123Z'],
    ['2020-01-01 00:00:00.5', '2020-01-01T00:00:00.500Z'],
    ['2020-01-01T00:00:00Z', '2020-01-01T00:00:00.000Z'],
    // `CAST(timestamp::TIMESTAMPTZ AS VARCHAR)`: an offset of hours alone, or with seconds
    ['2020-01-01 00:00:00+00', '2020-01-01T00:00:00.000Z'],
    ['2020-01-01 01:00:00+01', '2020-01-01T00:00:00.000Z'],
    ['2019-12-31T18:30:00-05:30', '2020-01-01T00:00:00.000Z'],
    ['2019-12-31T18:30:00-0530', '2020-01-01T00:00:00.000Z'],
    ['1880-01-01 00:53:28+00:53:28', '1880-01-01T00:00:00.000Z'],
    ['1880-01-01 00:53:28+005328', '1880-01-01T00:00:00.000Z'],
    // a year of six digits, as toISOString writes one past 9999 or before 0, and one before 100
    ['+010000-01-01T00:00:00.000Z', '+010000-01-01T00:00:00.000Z'],
    ['-000001-01-01', '-000001-01-01T00:00:00.000Z'],
    ['0050-01-01', '0050-01-01T00:00:00.000Z'],
    ['2020-02-29', '2020-02-29T00:00:00.000Z'],
  ])('reads %s as %s', (text, iso) => {
    expect(timestampDate(text)?.toISOString()).toBe(iso)
  })

  it.each([
    // read by a Date as 2020-03-01, a day past the month's end rolled over
    '2020-02-30',
    '2019-02-29',
    '2020-13-01',
    '2020-00-01',
    '2020-01-00',
    '2020-01-01 24:00',
    '2020-01-01 00:60',
    '2020-01-01 00:00:60',
    '2020-01-01T00:00:00+24:00',
    '2020-01-01T00:00:00+00:60',
    // an offset's parts after a colon, or none, not some of them
    '2020-01-01T00:00+0530:28',
    '2020-01-01T00:00+05:3028',
    // text before or after the timestamp, an offset without a time, and no timestamp at all
    '2020-01-01 00:00:00 UTC',
    ' 2020-01-01',
    '2020-01-01Z',
    '2020-01-01T',
    '01:00:00.000000',
    '1',
    'n/a',
    '',
    // past the years a Date holds
    '+999999-01-01',
  ])('reads %j as no timestamp', (text) => {
    expect(timestampDate(text)).toBeNull()
  })
})

// What is wrong with a text that is written as a date or a timestamp and is none (GH-4677). `tests/unit/query-engine.test.ts` holds each
// verdict to the engine's.
describe('timestampFault', () => {
  it.each([
    ['2002-08-32', { part: 'day', year: 2002, month: 8, day: 32, days: 31 }],
    ['2002-08-00', { part: 'day', year: 2002, month: 8, day: 0, days: 31 }],
    ['2002-04-31', { part: 'day', year: 2002, month: 4, day: 31, days: 30 }],
    ['2023-02-29', { part: 'day', year: 2023, month: 2, day: 29, days: 28 }],
    ['1900-02-29', { part: 'day', year: 1900, month: 2, day: 29, days: 28 }],
    ['2100-02-29', { part: 'day', year: 2100, month: 2, day: 29, days: 28 }],
    ['2024-02-30', { part: 'day', year: 2024, month: 2, day: 30, days: 29 }],
    ['2002-13-01', { part: 'month', month: 13 }],
    ['2002-00-01', { part: 'month', month: 0 }],
    ['2002-99-99', { part: 'month', month: 99 }],
    ['2002-08-09 25:00:00', { part: 'hour', hour: 25 }],
    ['2002-08-09 24:00:01', { part: 'hour', hour: 24 }],
    ['2002-08-09 24:01', { part: 'hour', hour: 24 }],
    ['2002-08-09 24:00:00.001', { part: 'hour', hour: 24 }],
    // the engine keeps six digits of a fraction: the seventh is not looked at
    ['2002-08-09 24:00:00.0000010', { part: 'hour', hour: 24 }],
    ['2002-08-09 24:00:00.9999999', { part: 'hour', hour: 24 }],
    // a month and a day of one digit, as the engine reads them, and white space in front of the text
    ['2002-8-32', { part: 'day', year: 2002, month: 8, day: 32, days: 31 }],
    ['2002-08-0', { part: 'day', year: 2002, month: 8, day: 0, days: 31 }],
    ['2002-13-1', { part: 'month', month: 13 }],
    ['2023-2-29', { part: 'day', year: 2023, month: 2, day: 29, days: 28 }],
    [' 2002-08-32', { part: 'day', year: 2002, month: 8, day: 32, days: 31 }],
    ['\n2002-08-32', { part: 'day', year: 2002, month: 8, day: 32, days: 31 }],
    ['\t2002-13-01 10:00:00', { part: 'month', month: 13 }],
    // a time of one digit for the hour, the minute and the second, and a space after a time
    ['2002-8-9 25:2:3', { part: 'hour', hour: 25 }],
    ['2002-8-9 1:61:3', { part: 'minute', minute: 61 }],
    ['2002-8-9 1:2:61', { part: 'second', second: 61 }],
    [' 2002-8-32 10:00:00 ', { part: 'day', year: 2002, month: 8, day: 32, days: 31 }],
    ['2002-08-09 25:00:00 ', { part: 'hour', hour: 25 }],
    ['2002-08-09T99:99:99', { part: 'hour', hour: 99 }],
    ['2002-08-09 23:60', { part: 'minute', minute: 60 }],
    ['2002-08-09 23:61:00', { part: 'minute', minute: 61 }],
    ['2002-08-09 23:59:60', { part: 'second', second: 60 }],
    ['2002-08-09 23:59:61.5', { part: 'second', second: 61 }],
    // the date's fault before the time's, and a time with an offset is read as a time
    ['2002-08-32 25:61:61', { part: 'day', year: 2002, month: 8, day: 32, days: 31 }],
    ['2002-08-09 25:00:00+01:00', { part: 'hour', hour: 25 }],
    ['2002-08-09 23:61:00Z', { part: 'minute', minute: 61 }],
  ])('finds %s: %j', (text, fault) => {
    expect(timestampFault(text)).toEqual(fault)
  })

  it.each([
    '2002-08-31',
    '2024-02-29',
    '2000-02-29',
    '0000-02-29',
    '1900-02-28',
    '2002-08-09 00:00',
    '2002-08-09 23:59:59.999999',
    '2002-08-09T23:59',
    // the end of the day, which DuckDB reads
    '2002-08-09 24:00',
    '2002-08-09 24:00:00',
    '2002-08-09 24:00:00.000',
    // six digits of a fraction are kept and the seventh is not: this is the next midnight, which the engine reads
    '2002-08-09 24:00:00.0000001',
    '2002-08-09 24:00:00.0000009',
    '2002-08-09 24:00:00.000000',
    '2002-8-9 24:0:0',
    // the shapes of item 4 that are valid: one digit for the month and the day, white space in front, a space after a time
    '2002-8-9',
    '2002-08-9',
    '2002-8-09',
    '2024-2-29',
    '2002-8-9 1:2:3',
    '2002-08-09 1:02',
    '2002-08-09 1:2:3.5',
    ' 2002-08-09',
    '  2002-08-09',
    '\t2002-08-09',
    '\n2002-08-09',
    ' 2002-8-9 10:00:00 ',
    '2002-08-09 10:00:00 ',
    '2002-08-09 10:00:00+01:00 ',
    // the engine reads the valid counterpart of these in a cast to DATE alone (white space after a date) or not at all (a tab or a
    // newline after a time, a no-break space in front), so a fault in them is left to it
    '2002-08-32 ',
    '2002-08-09 ',
    ' 2002-08-32 ',
    '2002-08-32\t',
    '2002-08-32 10:00:00\t',
    '2002-08-32 10:00:00\n',
    '\u00A02002-08-32',
    // the offset is not looked at, as the engine does not
    '2002-08-09 10:00:00+25:00',
    '2002-08-09 10:00:00+05:61',
    '2002-08-09 10:00:00Z',
    // not written as a date or a timestamp: DuckDB's to read
    '2002-8-9',
    '02-08-09',
    '2002/08/09',
    '20020809',
    '2002-08',
    '2002-08-09Z',
    ' 2002-08-09',
    '+002002-08-09',
    'banana',
    '',
  ])('finds nothing wrong with %j', (text) => {
    expect(timestampFault(text)).toBeNull()
  })

  it('looks at white space after a date with no time in a cast to DATE, which reads it', () => {
    expect(timestampFault('2002-08-32 ', true)).toEqual({ part: 'day', year: 2002, month: 8, day: 32, days: 31 })
    expect(timestampFault(' 2002-08-32\t', true)).toEqual({ part: 'day', year: 2002, month: 8, day: 32, days: 31 })
    expect(timestampFault('2002-08-32 10:00:00\n', true)).toEqual({ part: 'day', year: 2002, month: 8, day: 32, days: 31 })
    expect(timestampFault('2002-08-09 ', true)).toBeNull()
  })

  it('reads a DATE as the date alone, which DuckDB does: a time after it is not its to refuse', () => {
    expect(timestampFault('2002-08-09 25:61:61', true)).toBeNull()
    expect(timestampFault('2002-08-32 10:00:00', true)).toEqual({ part: 'day', year: 2002, month: 8, day: 32, days: 31 })
  })

  it('counts the days of a month of the proleptic Gregorian calendar, year 0 a leap year', () => {
    expect([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12].map(month => daysInMonth(2023, month))).toEqual([31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31])
    expect([daysInMonth(2024, 2), daysInMonth(2000, 2), daysInMonth(1900, 2), daysInMonth(2100, 2), daysInMonth(0, 2)]).toEqual([29, 29, 28, 28, 29])
  })
})
