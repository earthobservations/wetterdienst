// A timestamp's text, as the REST API and a query's timestamps and dates write it: a calendar date,
// its year of four digits or six signed; then, or not, a time of day after a 'T' or a space, to the
// minute, the second or a fraction of it; then, after a time, a 'Z' or an offset of hours, and of
// minutes and seconds or not, as DuckDB writes a TIMESTAMPTZ cast to text, `2020-01-01 00:00:00+00`,
// or one in a zone's local mean time, `1880-01-01 00:00:00+00:53:28`; its parts all after a colon,
// or none
const ISO_TIMESTAMP = /^(?<year>\d{4}|[+-]\d{6})-(?<month>\d{2})-(?<day>\d{2})(?:[T ](?<hour>\d{2}):(?<minute>\d{2})(?::(?<second>\d{2})(?:\.(?<fraction>\d+))?)?(?:Z|(?<sign>[+-])(?<offsetHour>\d{2})(?:(?<colon>:?)(?<offsetMinute>\d{2})(?:\k<colon>(?<offsetSecond>\d{2}))?)?)?)?$/

/**
 * The moment a timestamp's text names, read as UTC where it gives no offset, or null for text that
 * is no such timestamp or names a date or time that does not exist, as `2020-02-30` or `24:00`.
 *
 * Read here rather than by `new Date(text)`, which reads a time without an offset as the browser's
 * local time, while a date alone and the rows the app fetches are UTC; which reads a space before the
 * time, or an offset of hours alone, as each browser will; and which rolls a day past the month's
 * end over into the next month.
 */
export function timestampDate(text: string): Date | null {
  const parts = ISO_TIMESTAMP.exec(text)?.groups
  if (!parts)
    return null
  // a part as a number, 0 where it is not given
  const part = (name: string) => Number(parts[name] ?? 0)
  const [year, month, day, hour, minute, second] = [part('year'), part('month'), part('day'), part('hour'), part('minute'), part('second')]
  const [offsetHour, offsetMinute, offsetSecond] = [part('offsetHour'), part('offsetMinute'), part('offsetSecond')]
  if (hour > 23 || minute > 59 || second > 59 || offsetHour > 23 || offsetMinute > 59 || offsetSecond > 59)
    return null
  const date = new Date(0)
  date.setUTCFullYear(year, month - 1, day)
  // a month or day out of range rolls the date over, onto another day than the text names
  if (date.getUTCFullYear() !== year || date.getUTCMonth() !== month - 1 || date.getUTCDate() !== day)
    return null
  const offset = (parts.sign === '-' ? -1 : 1) * (offsetHour * 3600 + offsetMinute * 60 + offsetSecond)
  date.setUTCHours(hour, minute, second - offset, Number((parts.fraction ?? '').slice(0, 3).padEnd(3, '0')))
  return Number.isNaN(date.getTime()) ? null : date
}

/** The part of a date or timestamp text that is out of range, with what is needed to say why */
export type TimestampFault
  = | { part: 'month', month: number }
    | { part: 'day', year: number, month: number, day: number, days: number }
    | { part: 'hour', hour: number }
    | { part: 'minute', minute: number }
    | { part: 'second', second: number }

// The shapes DuckDB reads a date or a timestamp in, held to the engine by `tests/unit/query-engine.test.ts`: white space in front, a
// year of four digits and a month and day of one or two (`2002-8-9`); then, or not, a time of one or two digits to the minute or the
// second, a fraction and an offset (which the engine does not check: it reads `10:00:00+25:00`); white space after
const WRITTEN_AS_MOMENT = /^[ \t\n\v\f\r]*(?<year>\d{4})-(?<month>\d{1,2})-(?<day>\d{1,2})(?:[T ](?<hour>\d{1,2}):(?<minute>\d{1,2})(?::(?<second>\d{1,2})(?:\.(?<fraction>\d+))?)?(?:Z|[+-]\d{2}(?::?\d{2}(?::?\d{2})?)?)?)?(?<after>[ \t\n\v\f\r]*)$/

/** The days of a month of a year in the proleptic Gregorian calendar, as DuckDB counts them (year 0 is a leap year, 1900 is not) */
export function daysInMonth(year: number, month: number): number {
  if (month === 2)
    return year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0) ? 29 : 28
  return [4, 6, 9, 11].includes(month) ? 30 : 31
}

/**
 * What is wrong with a text that is written as a date or a timestamp (`2002-08-32`, `2023-02-29`, `2002-13-01`,
 * `2002-08-09 25:00:00`) and names none, or null where it is a moment, or is not written that way at all (a text of another shape is
 * DuckDB's to read). The words DuckDB refuses on: a month of 1 to 12, a day the month has, an hour of 0 to 23 (24:00:00 is read, as
 * the end of the day), a minute and a second of 0 to 59; an offset is not looked at, as the engine does not. The first fault is
 * the one told, the date's before the time's (`tests/unit/query-engine.test.ts` holds each to the engine). A shape is looked at only
 * where the engine reads its valid counterpart: white space after a date with no time is read by a cast to DATE alone, and after a
 * time only a space is (a tab or a newline is not), so those are left to the engine.
 *
 * @param text - The literal as the query wrote it
 * @param dateOnly - The text is cast to a DATE, which reads the date and no more of it (`CAST('2002-08-09 25:00:00' AS DATE)` is read)
 */
export function timestampFault(text: string, dateOnly = false): TimestampFault | null {
  const parts = WRITTEN_AS_MOMENT.exec(text)?.groups
  if (!parts)
    return null
  // the engine reads white space after a time of day only as spaces, and after a date with no time only in a cast to DATE
  if (!dateOnly && parts.after && (parts.hour === undefined || /[^ ]/.test(parts.after)))
    return null
  const [year, month, day] = [Number(parts.year), Number(parts.month), Number(parts.day)]
  if (month < 1 || month > 12)
    return { part: 'month', month }
  const days = daysInMonth(year, month)
  if (day < 1 || day > days)
    return { part: 'day', year, month, day, days }
  if (dateOnly || parts.hour === undefined)
    return null
  const [hour, minute, second] = [Number(parts.hour), Number(parts.minute), Number(parts.second ?? 0)]
  // 24:00:00 is the end of the day, and nothing after it (the engine keeps six digits of a fraction: 24:00:00.0000001 is the next midnight)
  const endOfDay = hour === 24 && minute === 0 && second === 0 && /^0*$/.test((parts.fraction ?? '').slice(0, 6))
  if (hour > 23 && !endOfDay)
    return { part: 'hour', hour }
  if (minute > 59)
    return { part: 'minute', minute }
  if (second > 59)
    return { part: 'second', second }
  return null
}
