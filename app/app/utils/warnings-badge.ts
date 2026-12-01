import type { ProviderCredit } from './provider-credit'
import type { Warning, WarningKind, WarningLevel } from './warnings'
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
 * a point, which the warnings' polygons answer for; a name matches the areas of the warnings in force and none other, so a name that matches
 * nothing is a place without a warning and a name that is misspelt alike, and says that it found none, in blue, which is no all-clear.
 */

/** The height of the badge in px: the height of a badge of shields.io, so that the two stand side by side */
export const BADGE_HEIGHT = 20
/** The left part: what the badge is of, with the place. The longest label and value, in characters */
export const MAX_BADGE_LABEL = 32
export const MAX_BADGE_VALUE = 40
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
  /** Whether the answer is the whole of it: one that carries a warning of the backend's other than "no warning is for the place" is not, and is not kept */
  complete: boolean
}

/** The code of the warning the backend gives where no warning of the snapshot is for the place: an answer, as the empty list is */
const NO_ALERTS_FOR_PLACE = 'no-alerts-for-place'

/**
 * The facts of an answer of `GET /api/alerts`.
 *
 * @param answer - The answer, as the backend gives it
 * @param language - The language of the product asked for (`de`, `en`, `es`, `fr` or `mul`), whose texts name the events
 * @throws {TypeError} An answer with no list of warnings
 */
export function badgeFactsOf(answer: unknown, language: string): BadgeFacts {
  const snapshot = parseWarnings(answer)
  const codes = (answer as { metadata?: { warnings?: unknown } }).metadata?.warnings
  return {
    warnings: snapshot.warnings.map((warning: Warning) => ({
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
  const current = sortWarnings(facts.warnings.map(withId).filter(warning => phaseOf(warning, now) !== 'over'), now)
  const warnings = current.filter(warning => warning.kind === 'warning')
  const preliminary = current.filter(warning => warning.kind === 'preliminary')

  if (warnings.length === 0 && preliminary.length === 0) {
    if (hasPoint(place) && !place.name) {
      return { label, value: 'no warnings', fill: BADGE_FILLS.clear, desc: [`No warning of DWD has an area that contains ${asked}.`, ABOUT_DWD, NAMED_ONLY, issued, credit].filter(Boolean).join(' ') }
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

  const inForce = current.filter(warning => phaseOf(warning, now) === 'active')
  const events = current.filter(warning => warning.event).map(warning => `${warning.event}${warning.level ? ` (level ${warning.level})` : ''}`)
  const shown = events.slice(0, 6).join(', ')
  const eventLine = events.length ? `${shown}${events.length > 6 ? ` and ${events.length - 6} more` : ''}.` : ''
  const phase = `${inForce.length} in force, ${current.length - inForce.length} announced.`

  if (warnings.length === 0) {
    return {
      label,
      value: `preliminary info${preliminary.length > 1 ? ` ×${preliminary.length}` : ''}`,
      fill: LEVEL_FILLS.preliminary,
      desc: [`DWD has preliminary information on severe weather for ${asked}: ${plural(preliminary.length, 'message', 'messages')}, no warning yet.`, eventLine, issued, credit].filter(Boolean).join(' '),
    }
  }

  const top = warnings[0]!
  const colour = top.level ? LEVEL_COLOUR[top.level] : 'level not given'
  const fill = LEVEL_FILLS[top.level ?? 'unknown']
  const announcedOnly = inForce.length === 0
  const noun = plural(warnings.length, 'warning', 'warnings')
  const value = `${announcedOnly ? `${warnings.length} announced` : noun}, ${colour}`
  const highest = top.level ? `The highest level is ${top.level} of 4 (${colour}).` : 'The level of the highest is not given.'
  return {
    label,
    value,
    fill,
    desc: [
      `DWD has ${noun} for ${asked}: ${phase}`,
      highest,
      preliminary.length ? `Also ${plural(preliminary.length, 'message', 'messages')} of preliminary information on severe weather.` : '',
      eventLine,
      issued,
      credit,
    ].filter(Boolean).join(' '),
  }
}

/** The warnings of `facts` with the identifier the app's lists order by: the badge has none of its own, and a message's position is as good a tie-break as any */
function withId(warning: BadgeWarning, index: number): BadgeWarning & { id: string } {
  return { ...warning, id: String(index).padStart(6, '0') }
}

/** The badge of a place outside DWD's warnings (`inWarningBox`): no source of warnings covers it, and the backend is not asked */
export function outsideBadge(place: BadgePlace): Badge {
  return { label: badgeLabel(place), value: 'Germany only', fill: BADGE_FILLS.info, desc: `DWD's warnings cover Germany only. No warnings source covers ${placeText(place)}.` }
}

/** Whether DWD warns for the point of the place at all; a place with no point is asked about (a name has none) */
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
