import type { CompareMeasure, MeasureId } from './compare-measures'
import type { MeasureRollup, Overlap, PeriodYears } from './compare-rollup'
import { basisKey, COMPARE_MEASURES } from './compare-measures'
import { MIN_SHARED_YEARS } from './compare-rollup'
import { formatNumber, formatSigned, withData } from './format'
import { distanceKm, formatDistance } from './map-tool'
import { valuesToCsv } from './values-export'

// What the comparison says, as sentences and cells (GH-4826): the honesty block that stands above the result and in the file, the rows of the summary
// table, the rows of a measure's months, and the CSV. Pure functions of the roll-up and of what is known of the two sides, with the page's translator and
// language handed in, so that the same text is in the page and in the file and a test reads it without a browser.

type Translate = (key: string, params?: Record<string, unknown>) => string

/** What is known of one side: its letter, its station, and the place it stands for where the reader chose a place */
export interface SideFacts {
  letter: 'A' | 'B'
  id: string
  name: string
  elevation: number | null
  latitude: number | null
  longitude: number | null
  /** The place the station stands for, and how far the station is from it, in kilometres */
  place: { name: string, distanceKm: number } | null
}

export interface ReportContext {
  sides: readonly [SideFacts, SideFacts]
  period: PeriodYears
  rollups: readonly MeasureRollup[]
  overlap: Overlap
  /** The unit of each measure, as the answer writes it */
  units: Partial<Record<MeasureId, string>>
  /** Whether the answer says a file or a station was not delivered (an outage, which is no gap in the record) */
  outage: boolean
  /** The language of the numbers and the names of the months (a tag the browser has data for) */
  language: string
  t: Translate
}

/** The air cools by about 0.65 K for every 100 m of height on average (the standard atmosphere's lapse rate, 6.5 K per km): a rule of thumb, said as one */
export const LAPSE_RATE_K_PER_100M = 0.65

/** The years a line names before it says how many more there are */
const YEARS_LISTED = 8

// ---------------------------------------------------------------------------------------------------- the honesty block

export type HonestyGroup = 'what' | 'over' | 'left' | 'differs'

export interface HonestyLine {
  group: HonestyGroup
  text: string
}

const heightOf = (side: SideFacts, t: Translate, language: string) => side.elevation === null ? t('compare.honesty.heightUnknown') : t('compare.honesty.height', { height: formatNumber(side.elevation, language, 0) })

/** A list of years, the first ones and how many more there are */
function yearList(years: readonly number[], t: Translate): string {
  const listed = years.slice(0, YEARS_LISTED).join(', ')
  return years.length > YEARS_LISTED ? `${listed} ${t('compare.honesty.andMore', { count: years.length - YEARS_LISTED })}` : listed
}

/** The distance between the two stations, in kilometres, where both have a position */
export function distanceBetween(a: SideFacts, b: SideFacts): number | null {
  if (a.latitude === null || a.longitude === null || b.latitude === null || b.longitude === null)
    return null
  return distanceKm({ latitude: a.latitude, longitude: a.longitude }, { latitude: b.latitude, longitude: b.longitude })
}

/**
 * The block of four things a reader needs to read a difference rightly: what is compared (the stations, and for a place the station that stands for
 * it), over what (the years both have), what was left out, and what differs besides the weather. Always shown, and in the file.
 */
export function honestyLines(context: ReportContext): HonestyLine[] {
  const { sides, overlap, t, language } = context
  const [a, b] = sides
  const lines: HonestyLine[] = []
  const add = (group: HonestyGroup, text: string) => lines.push({ group, text })

  for (const side of sides) {
    add('what', side.place
      ? t('compare.honesty.place', { letter: side.letter, place: side.place.name, name: side.name, id: side.id, distance: formatDistance(side.place.distanceKm, language), height: heightOf(side, t, language) })
      : t('compare.honesty.station', { letter: side.letter, name: side.name, id: side.id, height: heightOf(side, t, language) }))
  }
  const apart = distanceBetween(a, b)
  if (apart !== null)
    add('what', t('compare.honesty.apart', { distance: formatDistance(apart, language) }))
  const rise = a.elevation !== null && b.elevation !== null ? Math.round(b.elevation - a.elevation) : null
  if (rise !== null && rise !== 0) {
    const [higher, lower] = rise > 0 ? [b, a] : [a, b]
    add('differs', t('compare.honesty.higher', { higher: higher.letter, lower: lower.letter, meters: formatNumber(Math.abs(rise), language, 0) }))
    // said where the stations differ enough in height for it to matter, and as the rough rule it is
    if (Math.abs(rise) >= 50)
      add('differs', t('compare.honesty.lapse', { rate: formatNumber(LAPSE_RATE_K_PER_100M, language, 2), kelvin: formatNumber(Math.abs(rise) / 100 * LAPSE_RATE_K_PER_100M, language, 1) }))
  }
  else if (rise === null) {
    add('differs', t('compare.honesty.heightMissing'))
  }

  add('over', overlap.shared > 0
    ? t('compare.honesty.overYears', { from: overlap.window.from, to: overlap.window.to, shared: overlap.shared, years: overlap.years })
    : t('compare.honesty.overNone', { from: overlap.window.from, to: overlap.window.to }))
  for (const [side, lacked] of [[a, overlap.lackedA], [b, overlap.lackedB]] as const) {
    if (lacked.length)
      add('left', t('compare.honesty.lacked', { letter: side.letter, years: yearList(lacked, t) }))
  }
  add('over', t('compare.honesty.rule', { min: MIN_SHARED_YEARS }))
  // a measure that has fewer years than the heading says is told in its own row; the ones with no figure are told here as well, since a reader may read only this block
  const few = context.rollups.filter(rollup => !rollup.usable)
  if (few.length)
    add('left', t('compare.honesty.noFigure', { measures: few.map(rollup => t(measureOf(rollup.measure).label)).join(', '), min: MIN_SHARED_YEARS }))
  if (context.outage)
    add('left', t('compare.honesty.outage'))
  add('differs', t('compare.honesty.differsText'))
  add('differs', t('compare.honesty.rounding'))
  return lines
}

function measureOf(id: MeasureId): CompareMeasure {
  return COMPARE_MEASURES.find(measure => measure.id === id)!
}

/**
 * The short line above the table, which says over how many years the two have all twelve months, of which period, and how much higher one stands: the rest of the
 * honesty block is behind "Details" (and whole in the file). A reader who sees this line and the table has what the numbers rest on.
 */
export function briefLine(context: ReportContext): string {
  const { overlap, sides, t, language } = context
  const years = overlap.shared > 0
    ? t('compare.brief.years', { from: overlap.window.from, to: overlap.window.to, shared: overlap.shared, years: overlap.years })
    : t('compare.honesty.overNone', { from: overlap.window.from, to: overlap.window.to })
  const [a, b] = sides
  const rise = a.elevation !== null && b.elevation !== null ? Math.round(b.elevation - a.elevation) : null
  if (rise === null || rise === 0)
    return years
  const [higher, lower] = rise > 0 ? [b, a] : [a, b]
  return `${years} ${t('compare.honesty.higher', { higher: higher.letter, lower: lower.letter, meters: formatNumber(Math.abs(rise), language, 0) })}`
}

// ---------------------------------------------------------------------------------------------------- the summary table

/** What a measure is called where its figure is of the year (the table) or of the month (a chart of the months): its name and what the figure is of */
export function measureLabel(measure: CompareMeasure, t: Translate, scope: 'year' | 'month'): string {
  return `${t(measure.label)}, ${t(basisKey(measure, scope))}`
}

/** The unit a measure's values are written with: the answer's, and days for a count (the answer has none) */
export function unitOf(measure: CompareMeasure, units: Partial<Record<MeasureId, string>>, t: Translate): string {
  const unit = units[measure.id]
  if (unit && unit !== '-')
    return unit
  // the answer names none where it holds no series of the measure (neither side measured it): the unit is the measure's own, and a count of days has none
  return measure.defaultUnit || t('compare.unit.days')
}

/** The unit of a difference: kelvin for a temperature (a difference of degrees Celsius is a number of kelvin), else the unit of the values */
export function differenceUnit(measure: CompareMeasure, unit: string): string {
  return measure.temperature && unit === '°C' ? 'K' : unit
}

export interface SummaryRow {
  measure: MeasureId
  label: string
  unit: string
  differenceUnit: string
  /** The figures as they are written, or null where there is none (fewer than the shared years a figure needs) */
  a: string | null
  b: string | null
  difference: string | null
  /** What a reader who does not see the sign is told of the difference: "A is 0.4 K lower than B" */
  differenceSpeech: string | null
  /** The shared years of this measure, and whether it has fewer than the heading's: then its row says so */
  years: number
  fewerThanHeading: boolean
  /** Why there is no figure, or what its row has to say of its years */
  note: string | null
}

function figureText(measure: CompareMeasure, value: number, language: string): string {
  return formatNumber(value, language, measure.digits)
}

/** The decimals a difference is written with: those of the measure, and one more where it would round to nothing (4.6 and 4.4 days are not "equal") */
function differenceDigits(measure: CompareMeasure, value: number): number {
  return value !== 0 && Number(Math.abs(value).toFixed(measure.digits)) === 0 ? measure.digits + 1 : measure.digits
}

/** The difference as it is written: its sign for a rise, the language's own minus for a fall */
function differenceText(measure: CompareMeasure, value: number, language: string): string {
  return formatSigned(value, language, differenceDigits(measure, value))
}

/** The row of each measure of the summary: the figures of A and B and A - B written for the table, with what is to be said of its years */
export function summaryRows(context: ReportContext): SummaryRow[] {
  const { rollups, overlap, units, language, t } = context
  const [a, b] = context.sides
  return rollups.map((rollup) => {
    const measure = measureOf(rollup.measure)
    const unit = unitOf(measure, units, t)
    const delta = differenceUnit(measure, unit)
    const years = rollup.sharedYears.length
    const fewer = years < overlap.shared
    const row: SummaryRow = {
      measure: measure.id,
      label: measureLabel(measure, t, 'year'),
      unit,
      differenceUnit: delta,
      a: null,
      b: null,
      difference: null,
      differenceSpeech: null,
      years,
      fewerThanHeading: fewer,
      note: null,
    }
    if (!rollup.usable) {
      row.note = t('compare.row.tooFew', { years, min: MIN_SHARED_YEARS })
      return row
    }
    row.a = figureText(measure, rollup.year.a!, language)
    row.b = figureText(measure, rollup.year.b!, language)
    row.difference = differenceText(measure, rollup.year.difference!, language)
    const digits = differenceDigits(measure, rollup.year.difference!)
    const size = `${formatNumber(Math.abs(rollup.year.difference!), language, digits)} ${delta}`
    // a difference that is nothing at the digits it is written with is said to be none, whichever way it falls
    const none = Number(Math.abs(rollup.year.difference!).toFixed(digits)) === 0
    row.differenceSpeech = none
      ? t('compare.row.equal', { a: a.letter, b: b.letter })
      : t(rollup.year.difference! > 0 ? 'compare.row.higher' : 'compare.row.lower', { a: a.letter, b: b.letter, size })
    if (fewer)
      row.note = t('compare.row.years', { years })
    return row
  })
}

// ---------------------------------------------------------------------------------------------------- the months

/** The names of the twelve months, January first, in the language of the page (`narrow` for a chart's axis, `long` for a table) */
export function monthNames(language: string, style: 'narrow' | 'short' | 'long'): string[] {
  const format = new Intl.DateTimeFormat(withData(language, Intl.DateTimeFormat.supportedLocalesOf), { month: style, timeZone: 'UTC' })
  return Array.from({ length: 12 }, (_, index) => format.format(Date.UTC(2001, index, 1)))
}

/** The rows of the table of a measure's months: the month and A, B and A - B, written as the summary writes them; `-` where the measure has no figure */
export function monthRows(rollup: MeasureRollup, language: string, dash: string): string[][] {
  const names = monthNames(language, 'long')
  return names.map((name, index) => {
    const [a, b, difference] = [rollup.months.a[index], rollup.months.b[index], rollup.months.difference[index]]
    return [
      name,
      a == null ? dash : formatNumber(a, language, 1),
      b == null ? dash : formatNumber(b, language, 1),
      difference == null ? dash : formatSigned(difference, language, 1),
    ]
  })
}

// ---------------------------------------------------------------------------------------------------- the file

const BYTE_ORDER_MARK = '﻿'

/** A number as a file writes it: three decimals at most, a point, no trailing zeros, no sign for a zero that rounds to none; nothing for a missing one */
function plain(value: number | null): string {
  if (value === null)
    return ''
  const rounded = Number(value.toFixed(3))
  return String(Object.is(rounded, -0) ? 0 : rounded)
}

/**
 * The CSV of the comparison: the lines of `comments` first, each after a `#` (the sides, the overlap, what was left out, the credit and the licence, so
 * that the file carries them away from the page), then one table: for each measure the year and the twelve months with A, B and A - B and the shared years the
 * figures rest on. The numbers are plain (a point, no unit: it is a column), whatever the page's language. It starts with a UTF-8 byte order mark, as the stripes'
 * file does. An empty string where no measure has a row.
 */
export function compareCsv(context: ReportContext, comments: readonly string[]): string {
  const { t, language } = context
  const [a, b] = context.sides
  const columns = [t('compare.csv.measure'), t('compare.csv.unit'), t('compare.csv.scope'), a.letter, b.letter, `${a.letter} - ${b.letter}`, t('compare.csv.years')]
  const months = monthNames(language, 'long')
  const rows: Record<string, string | number>[] = []
  for (const rollup of context.rollups) {
    const measure = measureOf(rollup.measure)
    const unit = unitOf(measure, context.units, t)
    // the unit of a difference of temperatures is another one (kelvin): said in the cell, since the file has one unit column
    const unitCell = differenceUnit(measure, unit) === unit ? unit : `${unit} (${a.letter} - ${b.letter}: ${differenceUnit(measure, unit)})`
    const base = { [columns[0]!]: t(measure.label), [columns[1]!]: unitCell, [columns[6]!]: rollup.sharedYears.length }
    rows.push({ ...base, [columns[2]!]: t('compare.csv.year'), [columns[3]!]: plain(rollup.year.a), [columns[4]!]: plain(rollup.year.b), [columns[5]!]: plain(rollup.year.difference) })
    months.forEach((month, index) => {
      rows.push({ ...base, [columns[2]!]: month, [columns[3]!]: plain(rollup.months.a[index] ?? null), [columns[4]!]: plain(rollup.months.b[index] ?? null), [columns[5]!]: plain(rollup.months.difference[index] ?? null) })
    })
  }
  const body = valuesToCsv(rows, columns)
  if (!body)
    return ''
  const header = comments.map(comment => comment.replace(/\s+/g, ' ').trim()).filter(Boolean).map(comment => `# ${comment}`)
  return `${BYTE_ORDER_MARK}${[...header, body].join('\n')}\n`
}

/** The name of the file: the stations of the sides and the years */
export function compareFilename(sides: readonly SideFacts[], period: PeriodYears, extension: string): string {
  return `compare_${sides.map(side => side.id).join('_')}_${period.from}-${period.to}.${extension}`
}
