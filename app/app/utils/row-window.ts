import type { Resolution } from '#shared/types/api'
import { timestampDate } from './timestamp'

// The rows a request for values comes to, and the window of dates that makes it fit what the server
// sends as one answer (GH-3457). The server refuses a request over its limit before it downloads
// anything (`wetterdienst/ui/limits.py`); the explorer asks the same question first, with the same
// rule, so that it can start from a range that is not refused, and falls back on the server's own
// number (`requested` of the refusal) where it is refused anyway.
//
// All dates are UTC days, as the REST API reads a date (`2026-01-31` names the whole day), written
// `YYYY-MM-DD`.

const DAY = 86_400_000
const MINUTE = 60_000

/** The share of a limit a window is fitted to: an estimate is an upper bound, but not an exact one. */
export const ROW_MARGIN = 0.9

/**
 * What the explorer holds a high resolution (1, 5 and 10 minutes) to, whatever the server's limit is:
 * the date range selector refuses a range of more values than this (`DateRangeSelector.vue`), so a
 * window above it would be a default the page itself calls invalid.
 */
export const HIGH_RESOLUTION_MAX_VALUES = 100_000

const HIGH_RESOLUTIONS: readonly Resolution[] = ['1_minute', '5_minutes', '10_minutes']

/** The server's limits as `GET /api/version` reports them, 0 meaning none. */
export interface RowLimits {
  max_rows: number
  max_stations: number
  max_stream_rows: number
  /** the files one request may ask a data provider for */
  max_files: number
}

/** The limits of a server that sets none of its own (`RESTAPI_MAX_*` of `wetterdienst.settings`). */
export const DEFAULT_ROW_LIMITS: Readonly<RowLimits> = { max_rows: 500_000, max_stations: 100, max_stream_rows: 10_000_000, max_files: 1000 }

/**
 * How long before now the end in a station list may lie and the station still be counted as
 * reporting, as the server counts it (`LIST_END_LAG` of `model/station_order.py`): a list's end lags the data.
 */
const LIST_END_LAG = 7 * DAY
const LIST_END_LAGS: Partial<Record<Resolution, number>> = { monthly: 62 * DAY, annual: 732 * DAY }

/** The minutes between two readings of a resolution: none for `subdaily`, which names no interval. */
const STEP_MINUTES: Partial<Record<Resolution, number>> = {
  '1_minute': 1,
  '5_minutes': 5,
  '6_minutes': 6,
  '10_minutes': 10,
  '15_minutes': 15,
  'hourly': 60,
  '6_hours': 360,
  'daily': 1440,
}

/** Whether a resolution names an interval between its readings, the way the server counts them. */
function hasInterval(resolution: Resolution): boolean {
  return STEP_MINUTES[resolution] !== undefined || resolution === 'monthly' || resolution === 'annual'
}

/** The span a window is counted in, and the smallest one a resolution has a use for. */
export type WindowUnit = 'days' | 'months' | 'years'

/** The units a window of a resolution is written in, the largest first: a month of annual data is no window. */
function unitsOf(resolution: Resolution): WindowUnit[] {
  if (resolution === 'annual')
    return ['years']
  if (resolution === 'monthly')
    return ['years', 'months']
  return ['years', 'months', 'days']
}

/** The limit a resolution's window is held to: the server's, and for a high resolution also the page's own. */
export function effectiveMaximum(resolution: Resolution | undefined, maximum: number): number {
  const high = resolution !== undefined && HIGH_RESOLUTIONS.includes(resolution)
  if (!high)
    return maximum
  return maximum > 0 ? Math.min(maximum, HIGH_RESOLUTION_MAX_VALUES) : HIGH_RESOLUTION_MAX_VALUES
}

/**
 * The readings a resolution can hold between two instants, both ends included, as the server counts
 * them (`count_readings`): a fixed step from the step alone, a month or a year by the first days of
 * them the window contains. 0 for a resolution that has no interval (`subdaily`).
 */
export function countReadings(resolution: Resolution, start: number, end: number): number {
  if (end < start)
    return 0
  const minutes = STEP_MINUTES[resolution]
  if (minutes !== undefined)
    return Math.floor((end - start) / (minutes * MINUTE)) + 1
  if (!hasInterval(resolution))
    return 0
  const from = new Date(start)
  const to = new Date(end)
  // the first anchor, a first of the month or of January, on or after the start
  const anchor = new Date(Date.UTC(from.getUTCFullYear(), resolution === 'annual' ? 0 : from.getUTCMonth(), 1))
  if (anchor.getTime() < start) {
    if (resolution === 'annual')
      anchor.setUTCFullYear(anchor.getUTCFullYear() + 1)
    else
      anchor.setUTCMonth(anchor.getUTCMonth() + 1)
  }
  if (anchor.getTime() > end)
    return 0
  if (resolution === 'annual')
    return to.getUTCFullYear() - anchor.getUTCFullYear() + 1
  return (to.getUTCFullYear() - anchor.getUTCFullYear()) * 12 + to.getUTCMonth() - anchor.getUTCMonth() + 1
}

/**
 * The networks whose station list writes the ends of hourly data as dates of the station's standard time, which arrive as the instant
 * that day begins in UTC (`_local_date_ends` of the providers, GH-5231)
 */
const LOCAL_DATE_LISTS: ReadonlySet<string> = new Set(['eccc/observation', 'nrcs/snotel'])

/**
 * Whether an instant can be the midnight a day of those lists begins at: they are of Canada and the United States, whose standard
 * times put it between 03:30 UTC (Newfoundland) and 10:00 UTC, on a whole or half hour. The list does not name a station's zone,
 * so a time of day in those hours is taken for a date too, which counts up to a day more than the server does: the estimate is
 * an upper bound.
 */
function mayBeLocalMidnight(instant: number): boolean {
  // the remainder of an instant before 1970 is negative
  const time = ((instant % DAY) + DAY) % DAY
  return time % (30 * MINUTE) === 0 && time >= 210 * MINUTE && time <= 600 * MINUTE
}

/**
 * The instant up to which the rows of a station are counted, from the end its list states, as the
 * server counts it (`counted_end`): a date (an end at midnight UTC, or for hourly data of a list of
 * local dates one that can be the local midnight) to the end of its day, and one no more than the lag
 * of the resolution before now to now, or to the end of its day where that is later.
 */
function countedEnd(end: number, resolution: Resolution, now: number, localDates: boolean): number {
  let last = end % DAY === 0 ? end + DAY - 1 : end
  // the day of a local date ends on the next one in UTC: not past today, or a window would end tomorrow (GH-3740)
  if (localDates && resolution === 'hourly' && end % DAY !== 0 && mayBeLocalMidnight(end))
    last = Math.max(end, Math.min(end + DAY - 1, dayOf(new Date(now)) + DAY - 1))
  return last + (LIST_END_LAGS[resolution] ?? LIST_END_LAG) >= now ? Math.max(last, now) : last
}

/** A station's record as the station list has it: where its readings begin and end, null where it publishes none. */
export interface SelectionRecord {
  start_timestamp?: string | null
  end_timestamp?: string | null
  /** the end is of a list that writes local dates (`listRecords`) */
  local_date_ends?: boolean
}

/** The records of stations of a network's list, as the estimate reads them */
export function listRecords(stations: readonly SelectionRecord[], provider: string | undefined, network: string | undefined): SelectionRecord[] {
  const local = LOCAL_DATE_LISTS.has(`${provider}/${network}`)
  return stations.map(({ start_timestamp, end_timestamp }) => ({ start_timestamp, end_timestamp, ...(local ? { local_date_ends: true } : {}) }))
}

/** The dates the user gave, as the date fields hold them. */
export interface DateWindow {
  startDate?: string
  endDate?: string
}

/** The days a selection reaches, both ends included. */
export interface Span {
  start: number
  end: number
}

export interface RowEstimateInput {
  resolution: Resolution
  /** the selected stations' records */
  records: readonly SelectionRecord[]
  parameterCount: number
  /** the wide shape holds a row for every timestamp rather than for every value */
  tidy?: boolean
  /** the window the user gave: only one with both dates counts (a start alone is read by the server as that one day) */
  range?: DateWindow
  /** where a record that is still going on ends */
  now?: number
  /**
   * Count as the date range form does for a high resolution (`DateRangeSelector`): every selected
   * station over the whole window, whatever its record, and every parameter, whatever the shape.
   * What the form accepts is the page's own rule, which the server's count (never more) does not replace.
   */
  asForm?: boolean
}

export interface RowEstimate {
  /** null where nothing can be said: a resolution with no interval, or no station with a record to count */
  rows: number | null
  /** the days the stations' records reach within the window, null where there are none */
  span: Span | null
  /** the stations whose record begins nowhere and whom no window bounds, which add nothing to the rows */
  unknown: number
}

function dayOf(date: Date): number {
  return Math.floor(date.getTime() / DAY) * DAY
}

/** The first and the last instant of the days a window names, or null for no usable window. */
function rangeBounds(range: DateWindow | undefined): { start: number, end: number } | null {
  if (!range?.startDate || !range.endDate)
    return null
  const start = timestampDate(range.startDate)
  const end = timestampDate(range.endDate)
  if (!start || !end)
    return null
  const bounds = { start: dayOf(start), end: dayOf(end) + DAY - 1 }
  return bounds.end >= bounds.start ? bounds : null
}

/**
 * The rows `values` returns for a selection, estimated as the server does: for each station the
 * readings its resolution can hold between the start and the end of its record within the window of
 * the request, times the parameters (once for each timestamp in the wide shape). An upper bound: a
 * station that has less data than its record makes the answer smaller.
 *
 * The end a list states is counted as `countedEnd` says, as it lags the data.
 *
 * A station without a start of its record is counted within the window where there is one, and
 * otherwise adds nothing and is counted as `unknown`: the server assumes a start from the periods of
 * the dataset, which the page does not know. Nor does one without an end know where it ends: it
 * ends today.
 */
export function estimateRows(input: RowEstimateInput): RowEstimate {
  const now = input.now ?? Date.now()
  const bounds = rangeBounds(input.range)
  const factor = input.tidy === false && !input.asForm ? 1 : Math.max(input.parameterCount, 0)
  let rows = 0
  let counted = false
  let unknown = 0
  let first = Infinity
  let last = -Infinity
  for (const record of input.records) {
    const recordStart = record.start_timestamp ? timestampDate(record.start_timestamp)?.getTime() : undefined
    const listEnd = record.end_timestamp ? timestampDate(record.end_timestamp)?.getTime() : undefined
    const recordEnd = listEnd === undefined ? undefined : countedEnd(listEnd, input.resolution, now, record.local_date_ends === true)
    let start = recordStart ?? bounds?.start
    if (start === undefined) {
      unknown++
      continue
    }
    let end = recordEnd ?? now
    if (bounds) {
      start = Math.max(start, bounds.start)
      end = recordEnd === undefined ? bounds.end : Math.min(end, bounds.end)
    }
    if (end < start)
      continue
    counted = true
    first = Math.min(first, start)
    last = Math.max(last, end)
    rows += countReadings(input.resolution, start, end) * factor
  }
  if (!counted)
    return { rows: null, span: null, unknown }
  const span = { start: dayOf(new Date(first)), end: dayOf(new Date(last)) }
  if (input.asForm)
    rows = input.records.length * factor * countReadings(input.resolution, bounds?.start ?? dayOf(new Date(first)), bounds?.end ?? dayOf(new Date(last)) + DAY - 1)
  return { rows: hasInterval(input.resolution) ? rows : null, span, unknown }
}

/** A window of the newest part of a record, as the date fields take it. */
export interface FittingWindow {
  unit: WindowUnit
  /** how many of the unit the window spans */
  count: number
  startDate: string
  endDate: string
  /** the rows the window comes to, as far as it can be told */
  rows: number
}

export interface FittingWindowInput {
  /** the rows of the whole span, the server's own number or an estimate */
  requested: number
  /** the most rows one answer holds */
  maximum: number
  resolution: Resolution
  /** the days the request reaches: the selected stations' records within the window given */
  span: Span | null
  /**
   * How many rows a window of the span holds, where the page knows more than that they are spread
   * evenly (stations whose records end before the span does). The window's share of `requested` is
   * taken from it. Left out, the rows are spread evenly over the days.
   */
  rowsWithin?: (start: number, end: number) => number | null
  margin?: number
}

function isoDay(ms: number): string {
  return new Date(ms).toISOString().slice(0, 10)
}

/** The day `count` units before `end`, the end itself being the window's last day, so that the window holds `count` units. */
function windowStart(end: number, count: number, unit: WindowUnit): number {
  const last = new Date(end)
  if (unit === 'days')
    return end - (count - 1) * DAY
  const months = unit === 'years' ? count * 12 : count
  const target = new Date(Date.UTC(last.getUTCFullYear(), last.getUTCMonth() - months, 1))
  // a day the month does not have (31 March less a month) is its last: 28 February
  const lastDayOfTarget = new Date(Date.UTC(target.getUTCFullYear(), target.getUTCMonth() + 1, 0)).getUTCDate()
  target.setUTCDate(Math.min(last.getUTCDate(), lastDayOfTarget))
  return target.getTime() + DAY
}

/** Two significant digits, for a number that is said as "about": 476,321 is about 480,000. */
export function aboutRows(rows: number): number {
  if (rows < 100)
    return Math.round(rows)
  const magnitude = 10 ** (Math.floor(Math.log10(rows)) - 1)
  return Math.round(rows / magnitude) * magnitude
}

/**
 * The newest part of a span that fits into one answer: the largest window ending where the span
 * ends, in whole days, months or years of the unit the resolution is read in (not days for monthly
 * data, nor months for annual), whose rows are at most `margin` (90 %) of `maximum`.
 *
 * The share of the rows a window holds is its days' share of the span's, or what `rowsWithin` says.
 * The largest unit that has a window comes first: 2 years rather than 24 months, and rounded
 * down, never up. Null where the rows already fit, where there is no limit or no span, and where not
 * even one unit of the smallest does fit (one day of 1-minute data of a hundred stations is
 * 144,000 values).
 */
export function fittingWindow(input: FittingWindowInput): FittingWindow | null {
  const { requested, maximum, resolution, span } = input
  const target = Math.floor(maximum * (input.margin ?? ROW_MARGIN))
  if (!span || maximum <= 0 || !(requested > target) || target < 1)
    return null
  const spanDays = (span.end - span.start) / DAY + 1
  const total = input.rowsWithin?.(span.start, span.end + DAY - 1)
  const rowsOf = (start: number, end: number): number => {
    // a window that reaches back past the span is the span
    const from = Math.max(start, span.start)
    const within = input.rowsWithin?.(from, end + DAY - 1)
    if (within !== null && within !== undefined && total)
      return requested * within / total
    return requested * ((end - from) / DAY + 1) / spanDays
  }
  const dayLength: Record<WindowUnit, number> = { days: 1, months: 28, years: 365 }
  for (const unit of unitsOf(resolution)) {
    // the most units that could be in the span, from the shortest a unit can be
    let low = 0
    let high = Math.ceil(spanDays / dayLength[unit]) + 1
    // the largest count whose rows are within the target: rows grow with the count
    while (low < high) {
      const middle = Math.ceil((low + high) / 2)
      if (rowsOf(windowStart(span.end, middle, unit), span.end) <= target)
        low = middle
      else
        high = middle - 1
    }
    if (low >= 1) {
      const start = windowStart(span.end, low, unit)
      return { unit, count: low, startDate: isoDay(start), endDate: isoDay(span.end), rows: aboutRows(rowsOf(start, span.end)) }
    }
  }
  return null
}

/** The window with the rows it holds as the server counts them, where it was sized by the form's count (a high resolution). */
function labelledAsServed(window: FittingWindow | null, input: RowEstimateInput): FittingWindow | null {
  if (!window || !input.asForm)
    return window
  const served = estimateRows({ ...input, asForm: false, range: { startDate: window.startDate, endDate: window.endDate } }).rows
  return served === null ? window : { ...window, rows: aboutRows(served) }
}

export interface RefusalWindowInput extends Omit<RowEstimateInput, 'range'> {
  /** the rows the server counted, and the limit it holds them to */
  requested: number
  maximum: number
  range?: DateWindow
  /** the network's data lie ahead of today (a forecast): its range is not ended at today */
  future?: boolean
}

/**
 * The window of dates with its end at today (UTC) at the latest: a station that is still going on has
 * readings up to today and none beyond (GH-3740). The window itself where it reaches no further, or is
 * not one with both dates (which `estimateRows` ignores); `null` where all of it lies after today, so
 * that nothing in it can be read.
 */
export function untilToday(range: DateWindow | undefined, now: number = Date.now()): DateWindow | null | undefined {
  const bounds = rangeBounds(range)
  if (!range || !bounds)
    return range
  const today = dayOf(new Date(now))
  if (bounds.end < today + DAY)
    return range
  if (bounds.start > today + DAY - 1)
    return null
  return { ...range, endDate: isoDay(today) }
}

/** The range the readings of a network are in: up to today, except for a forecast, whose readings lie ahead of it. */
function readableRange(range: DateWindow | undefined, future: boolean | undefined, now: number | undefined): DateWindow | null | undefined {
  return future ? range : untilToday(range, now)
}

/**
 * Whether the range the user gave has no readings up to today, where it reaches past it: it lies wholly
 * after today, or the part up to today holds no reading of the resolution (a monthly one that begins on
 * the 2nd). Said only where the page can count: not for a forecast, and not for a selection it cannot
 * (no station with a record, no interval).
 */
export function hasNoReadingsYet(input: Omit<RefusalWindowInput, 'requested' | 'maximum'>): boolean {
  const { range, future, ...rest } = input
  const clamped = readableRange(range, future, input.now)
  if (clamped === range)
    return false
  if (clamped === null)
    return true
  return estimateRows({ ...rest, range: clamped }).rows === 0
}

/**
 * The window that fits what the server refused (`limit-exceeded`, `rows`): the stations' records
 * within the window the user gave, the newest part of it that comes to 90 % of the limit by the
 * server's own count. The shape of the rows over time is the page's estimate, scaled to the server's
 * total, as the server counts what the page does not know (the periods a dataset reads).
 *
 * The window ends at today at the latest, where the range reaches past it: a station that is going on
 * has no readings after today, so a window there would come back empty (GH-3740). The server's count
 * is scaled to the part up to today, as the page estimates it, so that the rows named are not those of
 * the future part, but not below the page's own count of it, as the server may read less of a long
 * range (the periods of a dataset, counted back from its end) than the page's share says. Where that
 * part fits the limit by itself, it is the window. A forecast (`future`) is not ended at today.
 */
export function windowForRefusal(input: RefusalWindowInput): FittingWindow | null {
  const { range: given, future, ...base } = input
  // a high resolution is held to the form's count, which is never below the server's: what fits it fits the server
  const asForm = HIGH_RESOLUTIONS.includes(input.resolution)
  const { requested: counted, ...rest } = { ...base, asForm }
  const range = readableRange(given, future, input.now)
  if (range === null)
    return null
  const whole = estimateRows({ ...rest, range })
  const maximum = effectiveMaximum(input.resolution, input.maximum)
  const rowsWithin = (start: number, end: number): number | null => estimateRows({ ...rest, range: { startDate: isoDay(start), endDate: isoDay(end) } }).rows
  let requested = counted
  if (asForm && whole.span) {
    // the form's count over the span the window is fitted to, so that the share of a window is exact
    requested = estimateRows({ ...rest, range: { startDate: isoDay(whole.span.start), endDate: isoDay(whole.span.end) } }).rows ?? counted
  }
  else if (range !== given) {
    // the server counted up to the end the user gave: the part up to today is that share of it, and
    // not less than the page counts of it
    const unclamped = estimateRows({ ...rest, range: given }).rows
    if (unclamped && whole.rows !== null)
      requested = Math.max(counted * whole.rows / unclamped, Math.min(counted, whole.rows))
  }
  const window = fittingWindow({ requested, maximum, resolution: input.resolution, span: whole.span, rowsWithin })
  // the part up to today fits by itself: that is what to ask for instead of the range that reaches past it
  if (!window && range !== given && whole.span && maximum > 0 && requested > 0 && requested <= Math.floor(maximum * ROW_MARGIN))
    return labelledAsServed(wholeSpanWindow(whole.span, input.resolution, requested), { ...rest, range })
  return labelledAsServed(window, { ...rest, range })
}

/** The range from one day to another as the note under the date fields says it: in whole units, never more than it holds */
export function spanWindow(startDate: string, endDate: string, resolution: Resolution): Pick<FittingWindow, 'unit' | 'count'> {
  const day = (text: string) => dayOf(new Date(`${text}T00:00:00Z`))
  const { unit, count } = wholeSpanWindow({ start: day(startDate), end: day(endDate) }, resolution, 0)
  return { unit, count }
}

/**
 * The window that holds the whole span, from its first day to its last. Its label is the unit that
 * reaches back exactly to the span's start (the largest first; days always do, so they are not tried
 * for this: 2,491 days are no better said than as 6 years), else the largest unit's count rounded down, which says slightly less than the window
 * holds and never more (a year or less of annual data is "1 year", the smallest it names).
 */
function wholeSpanWindow(span: Span, resolution: Resolution, rows: number): FittingWindow {
  const units = unitsOf(resolution)
  // the most whole units that begin on or after the span's start
  const countIn = (unit: WindowUnit): number => {
    let count = 0
    while (windowStart(span.end, count + 1, unit) >= span.start)
      count++
    return count
  }
  const counts = units.map(unit => ({ unit, count: countIn(unit) }))
  const label = counts.find(({ unit, count }) => count >= 1 && unit !== 'days' && windowStart(span.end, count, unit) === span.start)
    ?? counts.find(({ count }) => count >= 1)
    ?? { unit: units[units.length - 1]!, count: 1 }
  return { ...label, startDate: isoDay(span.start), endDate: isoDay(span.end), rows: aboutRows(rows) }
}

/**
 * The dates a required range starts with where no station says when its record begins (GH-4868: a network with no station records, or a point): the last days up to today, as long as the
 * resolution reads well, and no longer than the date range form takes of a high resolution. A forecast's readings lie ahead, so it starts at today.
 */
export function lastDaysRange(input: { resolution: Resolution | undefined, stationCount: number, parameterCount: number, future: boolean, tidy?: boolean, maxRows?: number, now?: number }): { startDate: string, endDate: string } {
  const { resolution, future } = input
  const today = dayOf(new Date(input.now ?? Date.now()))
  const step = resolution ? STEP_MINUTES[resolution] : undefined
  let days = 30
  if (future)
    days = 10
  else if (step !== undefined && step < 60)
    days = 3
  else if (resolution === 'monthly')
    days = 365
  else if (resolution === 'annual')
    days = 3652
  const perDay = step ? 1440 / step : 1
  const stations = Math.max(1, input.stationCount)
  const parameters = Math.max(1, input.parameterCount)
  // the date range form counts every parameter's values, whatever the shape
  if (resolution && HIGH_RESOLUTIONS.includes(resolution))
    days = Math.min(days, Math.floor(HIGH_RESOLUTION_MAX_VALUES / (perDay * stations * parameters)))
  // and no more rows than the server sends at once (0 for no limit), so that Show is not refused over dates the page chose
  // (the wide shape has one row per station and time; the server reads the end date as its whole day, so the range holds one day more than `days`)
  if (input.maxRows && step) {
    const rowsPerDay = perDay * stations * (input.tidy === false ? 1 : parameters)
    days = Math.min(days, Math.max(0, Math.floor(input.maxRows / rowsPerDay) - 1))
  }
  return future
    ? { startDate: isoDay(today), endDate: isoDay(today + days * DAY) }
    : { startDate: isoDay(today - days * DAY), endDate: isoDay(today) }
}

/** What the explorer starts the date range with, once a selection is made. */
export type DefaultRange
  = | { kind: 'none' }
    | { kind: 'window', window: FittingWindow }
    | { kind: 'whole', startDate: string, endDate: string }

export interface DefaultRangeInput extends Omit<RowEstimateInput, 'range'> {
  /** the server's `max_rows`, 0 for none */
  maxRows: number
  /** a date range is asked for whatever it comes to (a high resolution), so one that fits is the whole span */
  required: boolean
}

/**
 * The range the date fields start with for a selection: none (the fields stay empty, and the request
 * is unbounded) where the whole span of the stations' records fits under 90 % of the limit, or where
 * the page cannot tell; otherwise the newest window that fits. A range that is required is the whole
 * span where that fits, and the window where it does not.
 */
export function defaultRange(input: DefaultRangeInput): DefaultRange {
  const { maxRows, required, ...base } = input
  const rest = { ...base, asForm: HIGH_RESOLUTIONS.includes(input.resolution) }
  const whole = estimateRows(rest)
  const wholeRange = (): DefaultRange => whole.span
    ? { kind: 'whole', startDate: isoDay(whole.span.start), endDate: isoDay(whole.span.end) }
    : { kind: 'none' }
  const maximum = effectiveMaximum(input.resolution, maxRows)
  if (whole.rows === null || !whole.span || maximum <= 0 || whole.rows <= Math.floor(maximum * ROW_MARGIN))
    return required ? wholeRange() : { kind: 'none' }
  const window = labelledAsServed(fittingWindow({
    requested: whole.rows,
    maximum,
    resolution: input.resolution,
    span: whole.span,
    rowsWithin: (start, end) => estimateRows({ ...rest, range: { startDate: isoDay(start), endDate: isoDay(end) } }).rows,
  }), rest)
  if (window)
    return { kind: 'window', window }
  return required ? wholeRange() : { kind: 'none' }
}
