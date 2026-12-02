import type { CoastalWater } from './coastal-waters'
import type { ProviderCredit } from './provider-credit'
import type { Warning, WarningKind, WarningLevel } from './warnings'
import { coastalWatersAt } from './coastal-waters'
import { GERMAN_ZONES, zoneOfPosition } from './station-zone'
import { escapeSvgText, tidyText } from './svg-text'
import { timestampDate } from './timestamp'
import { inWarningBox, LEVEL_STYLES, parseWarnings, phaseOf, sortWarnings, textFor } from './warnings'

/**
 * DWD's warnings for a place as a badge (GH-4582): what the app's server answers at `/warnings.svg`, for a place that can show an image and not
 * a page or a script (a README, a wiki, a status page, an e-mail). Plain text, made on the server and in a test alike. It is the app's own
 * reading of the answer of `GET /api/alerts` (`parseWarnings`: which messages count, the level of a CAP `severity`, which warning is preliminary
 * information) and DWD's colours of the levels (`LEVEL_STYLES`, see `LEVEL_FILLS`), not a second one.
 *
 * The badge is a statement of DWD's, as the Ask the weather answer is: it counts the warnings the backend names for the place and gives the
 * highest level in DWD's colour and in a word, and rates, shortens and rewords nothing. A place with no warning is green only where the place is
 * a point inside the box of DWD's network (`placeInCoverage`; the backend is always asked there), in Germany's zone, in DWD's outline of a coastal water (`coastalAreasOf`; the
 * warnings issued for that area are read by their warn cell and counted, `withCoastalWaters`) or on the open sea (`pointZone`), and, for a point on the open sea, the backend names
 * no warning that has no polygon, which a point cannot be matched to (`BadgeFacts.unmatched`); a name matches the areas of the warnings in force and none other, so a name that matches
 * nothing is a place without a warning and a name that is misspelt alike, and says that it found none, in blue, which is no all-clear.
 */

/** The height of the badge in px: the height of a badge of shields.io, so that the two stand side by side */
export const BADGE_HEIGHT = 20
/** The left part: what the badge is of, with the place. The longest label and value, in characters */
export const MAX_BADGE_LABEL = 32
export const MAX_BADGE_VALUE = 48
const FONT_SIZE = 11
const PADDING = 6
/** The type of a shields.io badge, which a reader knows beside it; the width of the text is set (`textLength`), so that a font that is not there cannot make it overflow */
const FONT_FAMILY = 'Verdana, Geneva, DejaVu Sans, sans-serif'
const LABEL_FILL = '#444d56'
const INK_LIGHT = '#ffffff'
const INK_DARK = '#1f2328'

/** The colours of the states that are no level: no warning, a place or a name that is none of DWD's, and a badge that could not be made */
export const BADGE_FILLS = { clear: '#1a7f37', info: '#0969da', failure: '#6e7781' } as const

/**
 * The fill of each level: DWD's colours of the profile as the map draws them (`LEVEL_STYLES`), except level 3's red, which is a shade darker
 * (`#d32f2f` for `#e53935`): white on DWD's own red is 4.2:1, and the badge's text holds 4.5:1 (WCAG 1.4.3)
 */
export const LEVEL_FILLS: Record<WarningLevel | 'preliminary' | 'unknown', string> = {
  1: LEVEL_STYLES[1].fill,
  2: LEVEL_STYLES[2].fill,
  3: '#d32f2f',
  4: LEVEL_STYLES[4].fill,
  preliminary: LEVEL_STYLES.preliminary.fill,
  unknown: LEVEL_STYLES.unknown.fill,
}

/** The colour of each level in a word, which is the second cue where the colour is not seen (WCAG 1.4.1) */
const LEVEL_COLOUR: Record<WarningLevel, string> = { 1: 'yellow', 2: 'orange', 3: 'red', 4: 'dark red' }

/** One warning, reduced to what the badge needs of it; the outline of a warning, which is most of its size, is not kept */
export interface BadgeWarning {
  /** DWD's identifier of the message (`alert_id`): two reads of the backend that name one warning are one */
  id: string
  /** Whether the answer gave the warning an `alert_id`: where it did not, `id` is a stand-in that is the same for the first warning of every answer, and the warning is never taken for another's */
  identified: boolean
  /** Whether the warning has a polygon: a point is matched to those, and a coastal water is matched by its warn cell to those that have none */
  polygon: boolean
  level: WarningLevel | null
  kind: WarningKind
  onset: string | null
  expires: string | null
  /** DWD's name of the event, in the language asked for (`textFor`) */
  event: string | null
}

/** What is kept of an answer of the backend: the warnings it names for the place, when DWD last issued one, and the credit the answer carries */
export interface BadgeFacts {
  warnings: BadgeWarning[]
  /** The newest `sent` of the snapshot: when DWD last said anything, which is the same until it does */
  issuedAt: string | null
  credit: ProviderCredit | null
  /** Whether the answer is the whole of it: one that carries a warning of the backend's other than "no warning is for the place" is not, and is not drawn or kept */
  complete: boolean
  /**
   * How many warnings in force the backend says have no polygon (the sea, a coast), which a point is never matched to: it counts them in its
   * `no-alerts-for-place` message where no warning is for a point. Where this is more than 0, a point on the open sea (`pointZone` `sea`: the zone `Etc/GMT`, outside every outline) with no warning is no
   * all-clear; a point on land ignores them: the warnings of the communities all have a polygon. Observed in the real snapshots of 36 hours (10 snapshots,
   * 361 warnings): every one of the 41 without a polygon has only warn cells of type 5 (`Ostfriesische Küste`, `Nordfriesische Küste`, `Helgoland`,
   * `Elbe-/Wesermündung`, `Flensburg bis Fehmarn`, `Östlich Rügen`, the sea areas), and every one of the 320 with cells of type 7 or 8 (the communes) has one.
   * The zone of the lookup does not tell the coastal waters (`Europe/Berlin` holds most of them, `Europe/Copenhagen` the waters east of Fehmarn): DWD's own outlines of them do
   * (`coastalAreasOf`). Beyond the outlines only the water whose zone is `Etc/GMT` is the open sea that `unmatched` is read for; water outside them whose zone is
   * `Europe/Berlin` (54.002, 7.498 and 54.4, 7.898 are such) is on the land rule, and green where nothing matched.
   */
  unmatched: number
  /**
   * The warn cells of the coastal-water areas the point is in, whose warnings these facts hold (`withCoastalWaters`): the warnings that have no
   * polygon and are issued for them, matched by their warn cell. A point in a coastal water (`coastalAreasOf`) is green only where the facts
   * hold every one of its areas', and is never told by `unmatched`: the warnings that have no polygon are the ones read for it.
   */
  coastal: string[]
}

/** The code of the warning the backend gives where no warning of the snapshot is for the place: an answer, as the empty list is */
export const NO_ALERTS_FOR_PLACE = 'no-alerts-for-place'

/**
 * What the message of `no-alerts-for-place` says of the warnings with no polygon, in the backend's words (`_none_for_place` of `dwd/alerts/api.py`:
 * "3 of them have no polygon (the sea), which a point cannot find"); `tests/unit/warnings-badge.test.ts` holds the phrase to the backend's source,
 * so that a change of its wording is a failing test here and not a green badge
 */
const WITHOUT_POLYGON = /\b(\d+) of them have no polygon\b/

/** The number of warnings without a polygon the backend's answer reports, 0 for none or no such message */
function unmatchedOf(codes: unknown): number {
  if (!Array.isArray(codes))
    return 0
  for (const entry of codes as Array<{ code?: unknown, message?: unknown } | null>) {
    if (entry?.code === NO_ALERTS_FOR_PLACE && typeof entry.message === 'string') {
      const found = WITHOUT_POLYGON.exec(entry.message)
      if (found)
        return Number(found[1])
    }
  }
  return 0
}

/**
 * The facts of an answer of `GET /api/alerts`.
 *
 * @param answer - The answer, as the backend gives it
 * @param language - The language of the product asked for (`de`, `en`, `es`, `fr` or `mul`), whose texts name the events
 * @throws {TypeError} An answer with no list of warnings
 */
export function badgeFactsOf(answer: unknown, language: string): BadgeFacts {
  const snapshot = parseWarnings(answer)
  const named = new Set((Array.isArray((answer as { alerts?: unknown }).alerts) ? (answer as { alerts: unknown[] }).alerts : [])
    .map(entry => (entry as { alert_id?: unknown } | null)?.alert_id)
    .filter((id): id is string => typeof id === 'string' && id.trim() !== '')
    .map(id => id.trim()))
  const codes = (answer as { metadata?: { warnings?: unknown } }).metadata?.warnings
  return {
    warnings: snapshot.warnings.map((warning: Warning) => ({
      id: warning.id,
      identified: named.has(warning.id),
      polygon: warning.outline.length > 0,
      level: warning.level,
      kind: warning.kind,
      onset: warning.onset,
      expires: warning.expires,
      // `mul` writes the first block in German, and the page of the other languages has no wording of its own
      event: textFor(warning, language === 'mul' ? 'de' : language).text.event,
    })),
    issuedAt: snapshot.latestIssue,
    credit: snapshot.credit,
    complete: !Array.isArray(codes) || codes.every(code => (code as { code?: unknown } | null)?.code === NO_ALERTS_FOR_PLACE),
    unmatched: unmatchedOf(codes),
    coastal: [],
  }
}

/**
 * The facts of a point in coastal waters (GH-4589): the facts of the read for the point (the warnings whose polygon holds it) with the warnings
 * that have no polygon and are issued for each of its coastal areas, as the backend finds them by warn cell (`name=<id>`). A warning of an area
 * that has a polygon is the point's read's to say (the polygon may not hold the point), so only the polygon-less ones are taken; a warning two
 * reads name is counted once. A read that is not whole makes the whole not whole.
 *
 * @param point - The facts of the read for the point
 * @param areas - The facts of the read for each area, by the area's warn cell id
 */
export function withCoastalWaters(point: BadgeFacts, areas: ReadonlyArray<{ id: string, facts: BadgeFacts }>): BadgeFacts {
  const known = new Set(point.warnings.map(warning => warning.id))
  const warnings = [...point.warnings]
  for (const area of areas) {
    for (const warning of area.facts.warnings) {
      // a warning with no `alert_id` of its own is nobody's twin: its stand-in id is `alert-0` in every answer, and merging by it would drop a different warning.
      // The point's own read holds no warning without a polygon, so `known` only guards against a backend that answered one (or two areas' reads that name one message)
      if (warning.polygon || (warning.identified && known.has(warning.id)))
        continue
      known.add(warning.id)
      warnings.push(warning)
    }
  }
  return {
    ...point,
    warnings,
    complete: point.complete && areas.every(area => area.facts.complete),
    coastal: areas.map(area => area.id),
  }
}

/** The place the badge is of, as the request names it */
export interface BadgePlace {
  latitude?: number
  longitude?: number
  name?: string
  /** The left part of the badge, where the request gives one */
  label?: string
}

const hasPoint = (place: BadgePlace): place is BadgePlace & { latitude: number, longitude: number } => place.latitude !== undefined && place.longitude !== undefined

/** A coordinate as the shortest text of the number it is (53.5500 is 53.55) */
const degrees = (value: number): string => String(value)

/** The place in words, as the backend's own messages say it: the point, the name, or both */
export function placeText(place: BadgePlace): string {
  const point = hasPoint(place) ? `the point ${degrees(place.latitude)}, ${degrees(place.longitude)}` : ''
  const name = place.name ? `an area named '${place.name}'` : ''
  return point && name ? `${point} and ${name}` : point || name
}

/** The left part of the badge: the label the request gives, else DWD and the name (or the point) */
export function badgeLabel(place: BadgePlace): string {
  const given = tidyText(place.label ?? '', MAX_BADGE_LABEL)
  if (given)
    return given
  const where = place.name || (hasPoint(place) ? `${degrees(place.latitude)}, ${degrees(place.longitude)}` : '')
  return tidyText(where ? `DWD · ${where}` : 'DWD warnings', MAX_BADGE_LABEL)
}

/** A badge before it is drawn: the two parts, the colour of the right one, and the sentences a reader who does not see it is given */
export interface Badge {
  label: string
  value: string
  fill: string
  /** `<desc>`, whose first sentence says what the badge shows */
  desc: string
}

/** The moment as DWD's times are told here: UTC, to the minute */
function utcMinute(iso: string | null): string {
  const at = iso ? timestampDate(iso) : null
  // ISO 8601 to the minute, which is the same in every language: the badge's words are English, and a date in them is a standard's
  return at ? `${at.toISOString().slice(0, 16).replace('T', ' ')} UTC` : ''
}

/** The credit of the answer in a sentence: the line the provider asks for, and the licence it states */
function creditLine(credit: ProviderCredit | null): string {
  if (!credit?.attribution)
    return ''
  return `${credit.attribution.replace(/\.$/, '')}${credit.license?.name ? ` (${credit.license.name})` : ''}.`
}

const ABOUT_DWD = 'DWD\'s warnings cover Germany and the sea round its coast.'
/** The caveat of a point: the warnings that name the sea or a coast by area only have no polygon, and a point is not matched to them */
const NAMED_ONLY = 'Warnings that name only an area (the sea, a coast) are not matched to a point.'

/** The caveat of a point in DWD's outline of a coastal water: the warnings of that area are matched by its warn cell, those of the other areas are not */
function coastalNote(areas: readonly CoastalWater[]): string {
  return `The point lies in DWD's outline of ${areas.length === 1 ? 'the coastal water' : 'the coastal waters'} ${areas.map(area => area.name).join(' and ')}, so the warnings that name only ${areas.length === 1 ? 'it' : 'them'} (no polygon) are counted.`
}

/** A level in a word: its colour, or that DWD gives none */
const colourOf = (level: WarningLevel | null): string => level ? LEVEL_COLOUR[level] : 'level not given'

/** The same for the value of the badge, where a long word would be cut: `level n/a` for a level DWD gives none */
const valueColour = (level: WarningLevel | null): string => level ? LEVEL_COLOUR[level] : 'level n/a'

/** A sentence of a warning's level: "The highest level in force is 2 of 4 (orange)." */
function levelSentence(lead: string, warning: { level: WarningLevel | null }): string {
  return warning.level ? `${lead} ${warning.level} of 4 (${colourOf(warning.level)}).` : `${lead.replace(/ is$/, '')}: the level is not given.`
}

const plural = (count: number, one: string, many: string): string => `${count} ${count === 1 ? one : many}`

/**
 * The badge for the warnings of a place at `now`: green with "no warnings", or the count and the highest level in DWD's colour and in a word.
 *
 * What counts is what the app counts (`notOver`: in force or announced). The highest is the highest level of the warnings; DWD's preliminary
 * information on severe weather is no level and is counted apart (a badge of it alone says so, in its own colour). A place given by a name
 * that has no warning is blue, "none found", and says in its description why that is not "no warnings".
 *
 * @param facts - The warnings the backend named for the place
 * @param place - The place
 * @param now - The time the badge is made for, in ms; a warning that has ended by then is not counted
 */
export function warningsBadge(facts: BadgeFacts, place: BadgePlace, now: number): Badge {
  const label = badgeLabel(place)
  const asked = placeText(place)
  const credit = creditLine(facts.credit)
  const issued = facts.issuedAt ? `DWD last issued a warning at ${utcMinute(facts.issuedAt)}.` : ''
  // what the app counts: not over, in force or announced, the most severe first
  const current = sortWarnings(facts.warnings.filter(warning => phaseOf(warning, now) !== 'over'), now)
  const warnings = current.filter(warning => warning.kind === 'warning')
  const preliminary = current.filter(warning => warning.kind === 'preliminary')

  const coast = coastalAreasOf(place)
  // the note a point in coastal waters carries where the warnings of its areas are held, instead of the caveat that a point is not matched to a warning with no polygon
  const covered = coast.length > 0 && coast.every(area => facts.coastal.includes(area.id))
  const caveat = covered ? coastalNote(coast) : NAMED_ONLY

  if (warnings.length === 0 && preliminary.length === 0) {
    // the zone of a point only decides the colour of a point that nothing matched, never whether the backend is asked or what it found: the lookup's border is simplified
    const zone = hasPoint(place) && !place.name ? pointZone(place) : null
    if (zone === 'germany' || (zone === 'sea' && facts.unmatched === 0) || (zone === 'coast' && covered)) {
      return { label, value: 'no warnings', fill: BADGE_FILLS.clear, desc: [`No warning of DWD has an area that contains ${asked}.`, ABOUT_DWD, zone === 'coast' ? caveat : NAMED_ONLY, issued, credit].filter(Boolean).join(' ') }
    }
    if (zone === 'coast') {
      // in DWD's outline of a coastal water, and the warnings issued for that area were not read: they have no polygon, so a point finds none of them, and this is no all-clear
      return {
        label,
        value: 'none found',
        fill: BADGE_FILLS.info,
        desc: [
          `No warning of DWD has an area that contains ${asked}.`,
          `The point lies in DWD's outline of the coastal water ${coast.map(area => area.name).join(' and ')}, whose warnings name only the area (no polygon) and were not read for it: this is no all-clear for the sea or the coast.`,
          issued,
          credit,
        ].filter(Boolean).join(' '),
      }
    }
    if (zone === 'other') {
      // the zone of the position is not Germany's (a neighbour's, or the border's fuzz: Heringsdorf reads as Warsaw), so the point may lie outside DWD's area, where a place without a warning is no calm
      return {
        label,
        value: 'none found',
        fill: BADGE_FILLS.info,
        desc: [
          `No warning of DWD has an area that contains ${asked}.`,
          'The point may lie outside DWD\'s area (Germany and the sea round its coast; the border the position is placed by is simplified, and a place within a kilometre or two of it may be on either side), where there is no warning to find: this is no all-clear.',
          issued,
          credit,
        ].filter(Boolean).join(' '),
      }
    }
    if (zone === 'sea') {
      // a point at sea, and the backend counts warnings in force that have no polygon (the sea areas): a point finds nothing in them, so this is no all-clear
      return {
        label,
        value: 'none found',
        fill: BADGE_FILLS.info,
        desc: [
          `No warning of DWD has an area that contains ${asked}.`,
          `${plural(facts.unmatched, 'warning', 'warnings')} in force name${facts.unmatched === 1 ? 's' : ''} only an area (the sea, a coast) and ${facts.unmatched === 1 ? 'has' : 'have'} no polygon, which a point is never matched to: this is no all-clear for the sea or the coast.`,
          'Look them up by name (name=, DWD\'s German names).',
          issued,
          credit,
        ].filter(Boolean).join(' '),
      }
    }
    return {
      label,
      value: 'none found',
      fill: BADGE_FILLS.info,
      desc: [
        `No warning of DWD lists ${asked}.`,
        'A name is matched with the areas of the warnings in force and with no other, so a place with no warning and a name that is not DWD\'s own (\'München\', not \'Munich\') look alike: this is no all-clear. Ask by point (lat and lon) to be sure.',
        issued,
        credit,
      ].filter(Boolean).join(' '),
    }
  }

  // the phases are the warnings' own: preliminary information has no level to count, and is told apart
  const inForce = warnings.filter(warning => phaseOf(warning, now) === 'active')
  const announced = warnings.filter(warning => phaseOf(warning, now) === 'upcoming')
  const events = current.filter(warning => warning.event).map(warning => `${warning.event}${warning.level ? ` (level ${warning.level})` : ''}`)
  const shown = events.slice(0, 6).join(', ')
  const eventLine = events.length ? `${shown}${events.length > 6 ? ` and ${events.length - 6} more` : ''}.` : ''
  const phase = `${inForce.length} in force, ${announced.length} announced.`

  if (warnings.length === 0) {
    return {
      label,
      value: `preliminary info${preliminary.length > 1 ? ` ×${preliminary.length}` : ''}`,
      fill: LEVEL_FILLS.preliminary,
      desc: [`DWD has preliminary information on severe weather for ${asked}: ${plural(preliminary.length, 'message', 'messages')}, no warning yet.`, eventLine, issued, credit].filter(Boolean).join(' '),
    }
  }

  // in force first: the count and the highest colour of what is in force, and a higher level that is announced after it; where nothing is in force yet the announced ones
  const top = inForce[0] ?? announced[0]!
  const next = announced[0]
  const fill = LEVEL_FILLS[top.level ?? 'unknown']
  const noun = plural(warnings.length, 'warning', 'warnings')
  let value: string
  if (inForce.length === 0) {
    value = `${announced.length} announced, ${valueColour(top.level)}`
  }
  else {
    value = `${plural(inForce.length, 'warning', 'warnings')}, ${valueColour(top.level)}`
    // a level that is announced and higher than any in force is told, in a few words: the reader should not find it only in the description
    if (next && (next.level ?? 0) > (top.level ?? 0))
      value += ` · ${valueColour(next.level)} announced`
  }
  return {
    label,
    value,
    fill,
    desc: [
      `DWD has ${noun} for ${asked}: ${phase}`,
      inForce.length ? levelSentence(`The highest level in force is`, top) : '',
      next && (inForce.length === 0 || (next.level ?? 0) > (top.level ?? 0)) ? levelSentence(inForce.length ? 'A higher level is announced:' : 'The highest level announced is', next) : '',
      preliminary.length ? `Also ${plural(preliminary.length, 'message', 'messages')} of preliminary information on severe weather.` : '',
      eventLine,
      hasPoint(place) && !place.name ? caveat : '',
      issued,
      credit,
    ].filter(Boolean).join(' '),
  }
}

/** The badge of a place outside DWD's warnings (`placeInCoverage`): no source of warnings covers it, and the backend is not asked */
export function outsideBadge(place: BadgePlace): Badge {
  return { label: badgeLabel(place), value: 'Germany only', fill: BADGE_FILLS.info, desc: `DWD's warnings cover Germany only. No warnings source covers ${placeText(place)}.` }
}

/**
 * Where a point lies: in DWD's outline of a coastal water (`coast`, whichever zone the lookup gives the place: `Europe/Berlin` in the Ostfriesische Küste,
 * `Europe/Copenhagen` east of Fehmarn), else by the zone of its position: Germany's (`Europe/Berlin`, `Europe/Busingen`), the open sea (`Etc/GMT`), or
 * any other, a neighbour's or the border's fuzz
 */
export type PointZone = 'germany' | 'coast' | 'sea' | 'other'

/**
 * The zone of a point, for the colour of a point that nothing matched (`warningsBadge`): null for a place with no point. It is the time zone of
 * the position that `tz-lookup` finds (`zoneOfPosition`), the lookup the Forecast's Today and the UV and pollen panel's `inGermany` use. Its border
 * is simplified: 13 of 59 towns at the border read as another country's (Usedom, Heringsdorf, Bansin and Ahlbeck as Warsaw; Hiddensee and Süderlügum as
 * Copenhagen; Füssen as Vienna; Reichenau as Zurich; Furth im Wald and Philippsreut as Prague; the Pomeranian Bay and the Kiel Bight too), and Kleinwalsertal
 * and Jungholz, Austrian places that are reached from Germany only, read as Germany's. So it is never used to refuse a place or to skip the backend,
 * which a warning of a place read as a neighbour's would be hidden by.
 */
export function pointZone(place: BadgePlace): PointZone | null {
  if (!hasPoint(place))
    return null
  if (coastalAreasOf(place).length > 0)
    return 'coast'
  const zone = zoneOfPosition(place.latitude, place.longitude)
  if (GERMAN_ZONES.includes(zone))
    return 'germany'
  return zone.startsWith('Etc/GMT') ? 'sea' : 'other'
}

/**
 * The coastal-water areas DWD's outlines hold the place's point in (`coastalWatersAt`): none for a place with no point, and none for one given by a name as well, which
 * the backend matches by name and polygon both, so that a coastal water's warning with no polygon is never for it
 */
export function coastalAreasOf(place: BadgePlace): CoastalWater[] {
  return hasPoint(place) && !place.name ? coastalWatersAt(place.latitude, place.longitude) : []
}

/**
 * Whether DWD's warnings can cover the place: a name has no point to refuse, and a point has to be in the box of the network (`inWarningBox`, 3 to 16 E
 * and 47 to 56 N), outside which no source of warnings covers it. Inside the box the backend is always asked: the box holds Amsterdam, Zürich and Prague
 * too, which have no warning of DWD's to find, and a point at the border that the zone reads as a neighbour's (`pointZone`) may have one.
 */
export function placeInCoverage(place: BadgePlace): boolean {
  return !hasPoint(place) || inWarningBox({ latitude: place.latitude, longitude: place.longitude })
}

/** The badge of one that could not be made: grey, in a word, and the reason in the description (the route's own words, never the request's) */
export function failureBadge(value: string, detail: string): Badge {
  return { label: 'DWD warnings', value: tidyText(value, MAX_BADGE_VALUE), fill: BADGE_FILLS.failure, desc: detail }
}

// ------------------------------------------------------------------------------------------------------------- drawing

/** The advance of a character at 1 em in Verdana, in a few classes: the badge sets the width of its text from this, and an estimate within a few percent is all it needs */
function advance(character: string): number {
  if ('il|!\'.,:;j'.includes(character))
    return 0.3
  if ('ftIr()[]{}/\\- ·'.includes(character))
    return 0.4
  if ('mwMW'.includes(character))
    return 0.95
  if (character >= '0' && character <= '9')
    return 0.64
  if ('sczkvxy'.includes(character))
    return 0.57
  if (character.codePointAt(0)! > 0x2E7F)
    return 1
  return character === character.toLowerCase() ? 0.62 : 0.7
}

/** The width of `text` in px at the badge's type size, whole */
export function badgeTextWidth(text: string): number {
  return Math.ceil(Array.from(text).reduce((sum, character) => sum + advance(character), 0) * FONT_SIZE)
}

/** The relative luminance of a `#rrggbb` colour (WCAG 2.x) */
function luminance(hex: string): number {
  const [red, green, blue] = [1, 3, 5].map((at) => {
    const channel = Number.parseInt(hex.slice(at, at + 2), 16) / 255
    return channel <= 0.03928 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4
  })
  return 0.2126 * red! + 0.7152 * green! + 0.0722 * blue!
}

/** The contrast of two `#rrggbb` colours (WCAG 2.x), 1 to 21 */
export function contrastRatio(a: string, b: string): number {
  const [light, dark] = [luminance(a), luminance(b)].sort((x, y) => y - x)
  return (light! + 0.05) / (dark! + 0.05)
}

/** The colour of the text on a fill: white or near black, whichever reads better; DWD's yellow, orange and pink need the dark one */
export function inkOn(fill: string): string {
  return contrastRatio(INK_LIGHT, fill) >= contrastRatio(INK_DARK, fill) ? INK_LIGHT : INK_DARK
}

/**
 * The badge as an SVG document, flat as shields.io draws one: the label on dark grey, the value on its colour, rounded corners, 20 px high.
 * Both parts carry their own colours, so it reads on a light page and on a dark one alike (it takes nothing from the page, and no
 * `prefers-color-scheme`); the text of the right part is white or near black as the fill needs (4.5:1 at least). The text is also the
 * `<title>` (the label and the value, as the accessible name has to hold the words that are seen) and the `<desc>`.
 *
 * @param badge - The two parts, the fill and the description
 * @returns The document
 */
export function badgeSvg(badge: Badge): string {
  const label = tidyText(badge.label, MAX_BADGE_LABEL)
  const value = tidyText(badge.value, MAX_BADGE_VALUE)
  const labelText = badgeTextWidth(label)
  const valueText = badgeTextWidth(value)
  const labelWidth = labelText + 2 * PADDING
  const valueWidth = valueText + 2 * PADDING
  const width = labelWidth + valueWidth
  const ink = inkOn(badge.fill)
  const text = (content: string, x: number, length: number, fill: string) =>
    `<text x="${x}" y="14" fill="${fill}" textLength="${length}" lengthAdjust="spacingAndGlyphs">${escapeSvgText(content)}</text>`
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${BADGE_HEIGHT}" viewBox="0 0 ${width} ${BADGE_HEIGHT}" role="img" aria-labelledby="title desc">`
    + `<title id="title">${escapeSvgText(`${label}: ${value}`)}</title><desc id="desc">${escapeSvgText(badge.desc)}</desc>`
    + `<clipPath id="round"><rect width="${width}" height="${BADGE_HEIGHT}" rx="3"/></clipPath>`
    + `<g clip-path="url(#round)"><rect width="${labelWidth}" height="${BADGE_HEIGHT}" fill="${LABEL_FILL}"/><rect x="${labelWidth}" width="${valueWidth}" height="${BADGE_HEIGHT}" fill="${badge.fill}"/></g>`
    + `<g font-family="${FONT_FAMILY}" font-size="${FONT_SIZE}" text-anchor="middle">`
    + `${text(label, labelWidth / 2, labelText, INK_LIGHT)}${text(value, labelWidth + valueWidth / 2, valueText, ink)}</g></svg>`
}
