import type { SideLetter } from './compare-link'
import type { CompareMeasure, MeasureId } from './compare-measures'
import type { MeasureRollup, Overlap, PeriodYears } from './compare-rollup'
import { ESTIMATE_RADIUS_KM, warnsOfHeights } from './compare-estimate'
import { basisKey, COMPARE_MEASURES } from './compare-measures'
import { differenceOf, differencePairs, ghcnYearsNeeded, MIN_SHARED_YEARS } from './compare-rollup'
import { formatNumber, formatSigned, withData } from './format'
import { distanceKm, formatDistance } from './map-tool'
import { valuesToCsv } from './values-export'

// What the comparison says, as sentences and cells (GH-4826): the honesty block that stands above the result and in the file, the rows of the summary
// table, the rows of a measure's months, and the CSV. Pure functions of the roll-up and of what is known of the two sides, with the page's translator and
// language handed in, so that the same text is in the page and in the file and a test reads it without a browser.

type Translate = (key: string, params?: Record<string, unknown>) => string

/** What is known of one side: its letter, its station, and the place it stands for where the reader chose a place */
export interface SideFacts {
  letter: SideLetter
  id: string
  name: string
  elevation: number | null
  latitude: number | null
  longitude: number | null
  /** The place the station stands for, and how far the station is from it, in kilometres */
  place: { name: string, distanceKm: number } | null
  /** Set where the side is an estimate for a place and no station (GH-5424) */
  estimate?: { place: string, stations: number, heights: [number, number] | null, nearby: { name: string, distanceKm: number } | null, leftOut?: boolean }
}

export interface ReportContext {
  /** Two to four, in the order of their letters */
  sides: readonly SideFacts[]
  /** The index of the side the differences are taken from */
  reference: number
  /** The years the first two sides have in common, then the first three, and so on: what each added side costs (GH-4871) */
  sharedByCount: readonly number[]
  /** Where the numbers come from: DWD where none is said */
  source?: 'dwd' | 'ghcn'
  /** Measures whose request failed: their rows say that, and not that the records hold none */
  failed?: readonly MeasureId[]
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
  /** Set on the line that lists the measures with no figure, which the page leaves out where it says so itself */
  id?: 'noFigure'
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

/** How much higher or lower each side stands than the one it is compared with, as `[minuend, subtrahend, metres]`: only where both have a height that differs */
function rises(context: ReportContext): [SideFacts, SideFacts, number][] {
  return differencePairs(context.sides.length, context.reference).flatMap(([first, second]) => {
    const [other, base] = [context.sides[first]!, context.sides[second]!]
    if (other.elevation === null || base.elevation === null)
      return []
    const rise = Math.round(other.elevation - base.elevation)
    return rise === 0 ? [] : [[other, base, rise] as [SideFacts, SideFacts, number]]
  })
}

function higherText([other, base, rise]: [SideFacts, SideFacts, number], t: Translate, language: string) {
  const [higher, lower] = rise > 0 ? [other, base] : [base, other]
  return t('compare.honesty.higher', { higher: higher.letter, lower: lower.letter, meters: formatNumber(Math.abs(rise), language, 0) })
}

/**
 * The block of four things a reader needs to read a difference rightly: what is compared (the stations, and for a place the station that stands for
 * it), over what (the years all have), what was left out, and what differs besides the weather. Always shown, and in the file.
 */
export function honestyLines(context: ReportContext): HonestyLine[] {
  const { sides, overlap, t, language } = context
  const many = sides.length > 2
  const lines: HonestyLine[] = []
  const add = (group: HonestyGroup, text: string) => lines.push({ group, text })

  for (const side of sides) {
    if (side.estimate) {
      add('what', t('compare.estimate.what', { letter: side.letter, place: side.estimate.place, count: side.estimate.stations, reach: ESTIMATE_RADIUS_KM }))
      continue
    }
    add('what', side.place
      ? t('compare.honesty.place', { letter: side.letter, place: side.place.name, name: side.name, id: side.id, distance: formatDistance(side.place.distanceKm, language), height: heightOf(side, t, language) })
      : t('compare.honesty.station', { letter: side.letter, name: side.name, id: side.id, height: heightOf(side, t, language) }))
  }
  for (const [first, second] of differencePairs(sides.length, context.reference)) {
    const [other, base] = [sides[first]!, sides[second]!]
    const apart = distanceBetween(base, other)
    if (apart === null)
      continue
    // (an estimate is no station: the pair is named by its letters, not as "the two stations")
    add('what', many || base.estimate || other.estimate
      ? t('compare.honesty.apartPair', { a: base.letter, b: other.letter, distance: formatDistance(apart, language) })
      : t('compare.honesty.apart', { distance: formatDistance(apart, language) }))
  }
  const higher = rises(context)
  for (const rise of higher)
    add('differs', higherText(rise, t, language))
  if (context.source === 'ghcn') {
    add('over', t('compare.ghcn.over', { from: overlap.window.from, to: overlap.window.to, needed: ghcnYearsNeeded(overlap.window), years: overlap.years }))
    if (context.outage)
      add('left', t('compare.ghcn.outage'))
    add('differs', t('compare.ghcn.differsText'))
    add('differs', t('compare.honesty.rounding'))
    return lines
  }
  // said where the stations differ enough in height for it to matter, and as the rough rule it is
  const steep = higher.filter(([,, rise]) => Math.abs(rise) >= 50)
  if (steep.length) {
    const rate = formatNumber(LAPSE_RATE_K_PER_100M, language, 2)
    const kelvin = (rise: number) => formatNumber(Math.abs(rise) / 100 * LAPSE_RATE_K_PER_100M, language, 1)
    add('differs', many
      ? t('compare.honesty.lapseMany', { rate, list: steep.map(([other, base, rise]) => `${other.letter}/${base.letter} ${kelvin(rise)} K`).join(', ') })
      : t('compare.honesty.lapse', { rate, kelvin: kelvin(steep[0]![2]) }))
  }
  for (const side of sides) {
    const estimate = side.estimate
    if (!estimate)
      continue
    if (estimate.heights)
      // a warning is not behind the control
      add(warnsOfHeights(estimate.heights) ? 'left' : 'differs', t(warnsOfHeights(estimate.heights) ? 'compare.estimate.heightsWarning' : 'compare.estimate.heights', { letter: side.letter, place: estimate.place, low: formatNumber(estimate.heights[0], language, 0), high: formatNumber(estimate.heights[1], language, 0) }))
    if (estimate.leftOut)
      add('left', t('compare.estimate.leftOut', { place: estimate.place }))
    if (estimate.nearby)
      add('what', t('compare.estimate.nearby', { letter: side.letter, station: estimate.nearby.name, distance: formatDistance(estimate.nearby.distanceKm, language) }))
  }
  if (sides.some(side => side.estimate))
    add('left', t('compare.estimate.noDayCounts'))
  const unknown = sides.filter(side => side.elevation === null && !side.estimate).map(side => side.letter)
  if (unknown.length)
    add('differs', many ? t('compare.honesty.heightMissingMany', { list: unknown.join(', ') }) : t('compare.honesty.heightMissing'))

  add('over', overlap.shared > 0
    ? t(many ? 'compare.honesty.overYearsMany' : 'compare.honesty.overYears', { from: overlap.window.from, to: overlap.window.to, shared: overlap.shared, years: overlap.years })
    : t(many ? 'compare.honesty.overNoneMany' : 'compare.honesty.overNone', { from: overlap.window.from, to: overlap.window.to }))
  // what each side that was added costs, so that nobody loses figures without noticing
  const [pair] = context.sharedByCount
  if (many && pair !== undefined && overlap.shared < pair) {
    add('left', [
      t('compare.honesty.costPair', { a: sides[0]!.letter, b: sides[1]!.letter, count: pair }),
      ...sides.slice(2).map((side, index) => t('compare.honesty.costWith', { letter: side.letter, station: side.name, count: context.sharedByCount[index + 1]! })),
    ].join(' '))
  }
  sides.forEach((side, index) => {
    const lacked = overlap.lacked[index]
    if (lacked?.length)
      add('left', t('compare.honesty.lacked', { letter: side.letter, years: yearList(lacked, t) }))
  })
  add('over', t(many ? 'compare.honesty.ruleMany' : 'compare.honesty.rule', { min: MIN_SHARED_YEARS }))
  // a measure that has fewer years than the heading says is told in its own row; the ones with no figure are told here as well, since a reader may read only this block
  // (a measure that only estimates are compared in has no figure for that reason, which the line above says)
  const few = context.rollups.filter(rollup => !rollup.usable && !rollup.notEstimated?.every(Boolean))
  if (few.length)
    lines.push({ group: 'left', id: 'noFigure', text: t('compare.honesty.noFigure', { measures: few.map(rollup => t(measureOf(rollup.measure).label)).join(', '), min: MIN_SHARED_YEARS }) })
  if (context.outage)
    add('left', t('compare.honesty.outage'))
  add('differs', t(sides.some(side => side.estimate) ? 'compare.estimate.differsText' : 'compare.honesty.differsText'))
  add('differs', t('compare.honesty.rounding'))
  return lines
}

function measureOf(id: MeasureId): CompareMeasure {
  return COMPARE_MEASURES.find(measure => measure.id === id)!
}

/**
 * The short line above the table, which says over how many years all have all twelve months, of which period, and how much higher one stands (for more than
 * two, how high each stands): the rest of the honesty block is behind "Details" (and whole in the file). A reader who sees this line and the table has what
 * the numbers rest on.
 */
export function briefLine(context: ReportContext): string {
  const { overlap, sides, t, language } = context
  const many = sides.length > 2
  if (context.source === 'ghcn') {
    const text = t('compare.ghcn.brief', { from: overlap.window.from, to: overlap.window.to, needed: ghcnYearsNeeded(overlap.window), years: overlap.years })
    const [higher] = many ? [] : rises(context)
    return higher ? `${text} ${higherText(higher, t, language)}` : text
  }
  const years = overlap.shared > 0
    ? t('compare.brief.years', { from: overlap.window.from, to: overlap.window.to, shared: overlap.shared, years: overlap.years })
    : t(many ? 'compare.honesty.overNoneMany' : 'compare.honesty.overNone', { from: overlap.window.from, to: overlap.window.to })
  if (many) {
    const list = sides.filter(side => side.elevation !== null).map(side => `${side.letter} ${formatNumber(side.elevation!, language, 0)} m`).join(', ')
    return list ? `${years} ${t('compare.brief.heights', { list })}` : years
  }
  const [rise] = rises(context)
  return rise ? `${years} ${higherText(rise, t, language)}` : years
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

/** One difference of a row: between the sides at `minuend` and `subtrahend` */
export interface DifferenceCell {
  minuend: number
  subtrahend: number
  text: string
  /** What a reader who does not see the sign is told of the difference: "A is 0.4 K lower than B" */
  speech: string
}

export interface SummaryRow {
  measure: MeasureId
  label: string
  unit: string
  differenceUnit: string
  /** The figure of each side as it is written, or null where there is none (fewer than the shared years a figure needs) */
  values: string[] | null
  /** The differences (`differencePairs`), empty where there is no figure */
  differences: DifferenceCell[]
  /** The shared years of this measure, and whether it has fewer than the heading's: then its row says so */
  years: number
  fewerThanHeading: boolean
  /** Why there is no figure, or what its row has to say of its years */
  note: string | null
  /** By side, whether the cell says that there is no estimate: set only where a side is an estimate and the measure cannot be (GH-5424) */
  noEstimate?: boolean[]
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

/** The row of each measure of the summary: the figure of each side and the differences written for the table, with what is to be said of its years */
export function summaryRows(context: ReportContext): SummaryRow[] {
  const { rollups, overlap, units, language, t, sides } = context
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
      values: null,
      differences: [],
      years,
      fewerThanHeading: fewer,
      note: null,
    }
    if (context.failed?.includes(measure.id)) {
      row.fewerThanHeading = false
      row.note = t('compare.ghcn.rowFailed')
      return row
    }
    if (rollup.commonMonthYears) {
      const counts = rollup.commonMonthYears
      const least = Math.min(...counts)
      row.fewerThanHeading = false
      const most = Math.max(...counts)
      // the sides that have no valid month of the measure at all: said as that, which no count of years would
      const without = sides.filter((_, at) => rollup.sideMonthYears![at]!.every(count => count === 0)).map(side => side.letter)
      row.note = !rollup.usable && without.length
        ? t('compare.ghcn.rowNone', { list: without.join(', ') })
        : rollup.usable
          ? least === most ? t('compare.ghcn.rowYearsAll', { years: least }) : t('compare.ghcn.rowYears', { min: least, max: most })
          : t('compare.ghcn.rowTooFew', { month: monthNames(language, 'long')[counts.indexOf(least)]!, years: least, needed: rollup.needed! })
      if (!rollup.usable)
        return row
    }
    if (rollup.notEstimated) {
      row.noEstimate = rollup.notEstimated
      // no station is compared: the cells say why, and no count of years would
      if (rollup.notEstimated.every(Boolean)) {
        row.fewerThanHeading = false
        return row
      }
    }
    if (!rollup.usable) {
      // an estimate that has every month in too few years, where every station has enough, is what takes the figure away: said as that
      const few = (at: number) => rollup.sides[at]!.completeYears.length < MIN_SHARED_YEARS
      const partial = rollup.notEstimated || sides.some((side, at) => !side.estimate && few(at))
        ? -1
        : sides.findIndex((side, at) => side.estimate && few(at))
      row.note = partial >= 0
        ? t('compare.estimate.rowTooFew', { letter: sides[partial]!.letter, years: rollup.sides[partial]!.completeYears.length, min: MIN_SHARED_YEARS })
        : t('compare.row.tooFew', { years, min: MIN_SHARED_YEARS })
      return row
    }
    row.values = rollup.year.map(value => value === null ? '' : figureText(measure, value, language))
    row.differences = differencePairs(sides.length, context.reference).filter(pair => differenceOf(rollup.year, pair) !== null).map((pair) => {
      const [minuend, subtrahend] = pair
      const difference = differenceOf(rollup.year, pair)!
      const [a, b] = [sides[minuend]!.letter, sides[subtrahend]!.letter]
      const digits = differenceDigits(measure, difference)
      const size = `${formatNumber(Math.abs(difference), language, digits)} ${delta}`
      // a difference that is nothing at the digits it is written with is said to be none, whichever way it falls
      const none = Number(Math.abs(difference).toFixed(digits)) === 0
      return {
        minuend,
        subtrahend,
        text: differenceText(measure, difference, language),
        speech: none ? t('compare.row.equal', { a, b }) : t(difference > 0 ? 'compare.row.higher' : 'compare.row.lower', { a, b, size }),
      }
    })
    // (GHCN's rows say their years month by month, above)
    // a count beside an estimate rests on the stations' own years, which can also be more than the heading's (GH-5424)
    if ((fewer || (rollup.notEstimated && years !== overlap.shared)) && !rollup.commonMonthYears)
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

/** The rows of the table of a measure's months: the month, each side and each difference, written as the summary writes them; `-` where the measure has no figure */
export function monthRows(rollup: MeasureRollup, language: string, dash: string, reference = 0): string[][] {
  const names = monthNames(language, 'long')
  const pairs = differencePairs(rollup.months.length, reference)
  return names.map((name, index) => {
    const values = rollup.months.map(side => side[index] ?? null)
    return [
      name,
      ...values.map(value => value === null ? dash : formatNumber(value, language, 1)),
      ...pairs.map((pair) => {
        const difference = differenceOf(values, pair)
        return difference === null ? dash : formatSigned(difference, language, 1)
      }),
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
 * that the file carries them away from the page), then one table: for each measure the year and the twelve months with each side, the differences and the shared years the
 * figures rest on. The numbers are plain (a point, no unit: it is a column), whatever the page's language. It starts with a UTF-8 byte order mark, as the stripes'
 * file does. An empty string where no measure has a row.
 */
export function compareCsv(context: ReportContext, comments: readonly string[]): string {
  const { t, language, sides } = context
  const pairs = differencePairs(sides.length, context.reference)
  const differences = pairs.map(([a, b]) => `${sides[a]!.letter} - ${sides[b]!.letter}`)
  const [measureColumn, unitColumn, scopeColumn, yearsColumn] = [t('compare.csv.measure'), t('compare.csv.unit'), t('compare.csv.scope'), t('compare.csv.years')]
  const columns = [measureColumn, unitColumn, scopeColumn, ...sides.map(side => side.letter), ...differences, yearsColumn]
  const months = monthNames(language, 'long')
  const rows: Record<string, string | number>[] = []
  // a measure whose request failed is not written as one with no years: a comment line says that something is missing
  for (const rollup of context.rollups.filter(rollup => !context.failed?.includes(rollup.measure))) {
    const measure = measureOf(rollup.measure)
    const unit = unitOf(measure, context.units, t)
    // the unit of a difference of temperatures is another one (kelvin): said in the cell, since the file has one unit column
    const unitCell = differenceUnit(measure, unit) === unit ? unit : `${unit} (${differences.join(', ')}: ${differenceUnit(measure, unit)})`
    const row = (scope: string, values: (number | null)[], years = rollup.commonMonthYears ? Math.min(...rollup.commonMonthYears) : rollup.sharedYears.length) => rows.push({
      [measureColumn]: t(measure.label),
      [unitColumn]: unitCell,
      [scopeColumn]: scope,
      ...Object.fromEntries(sides.map((side, index) => [side.letter, plain(values[index] ?? null)])),
      ...Object.fromEntries(pairs.map((pair, index) => [differences[index]!, plain(differenceOf(values, pair))])),
      [yearsColumn]: years,
    })
    row(t('compare.csv.year'), rollup.year)
    months.forEach((month, index) => row(month, rollup.months.map(side => side[index] ?? null), rollup.commonMonthYears?.[index]))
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
