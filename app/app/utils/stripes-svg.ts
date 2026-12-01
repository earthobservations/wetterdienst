import type { StripesKind, StripesValuesResponse } from '#shared/types/api'
import { stripeColour, STRIPES_FONT_FAMILY } from './stripes-look'
import { buildStripesModel, runEdges } from './stripes-model'
import { CENTRE_PERIOD } from './stripes-scale'

/**
 * The climate stripes as an SVG document (GH-4581): what the app's server answers at `/stripes.svg`, for a place that can show an
 * image and not a page (a README). Plain text: no chart library, no browser and no canvas, so it is made on the server and in a
 * test alike. It is the stripes page's own stripes, not a second drawing of them: the years and their classes are those of
 * `buildStripesModel` (which `stripes-source.ts` made from the record, against its whole reference), the colours those of
 * `stripeColour`, and the edges of a stripe those of the chart (`runEdges`, whole pixels, two stripes that meet share an edge).
 * A year without a value is a gap, as on the page.
 */

/** The size of the image when none is asked for: that of the committed image the README showed before (1600 by 200) */
export const DEFAULT_WIDTH = 1600
export const DEFAULT_HEIGHT = 200
/** What a size may be: a stripe of a record of 250 years needs a few px, and a size beyond these is no image of a README */
export const MIN_WIDTH = 100
export const MAX_WIDTH = 4000
export const MIN_HEIGHT = 20
export const MAX_HEIGHT = 2000
/** The longest label line, in characters */
export const MAX_LABEL_LENGTH = 120

/** The colour of the label and of the message of a failure: GitHub's text colours, for a light and a dark page (the media query of the SVG follows the viewer's setting) */
const TEXT_LIGHT = '#1f2328'
const TEXT_DARK = '#e6edf3'
/** What a message of a failure is drawn on and in: a light paper with dark text, which reads on a light page and on a dark one alike */
const MESSAGE_PAPER = '#f6f8fa'
const MESSAGE_BORDER = '#d0d7de'
const MESSAGE_TEXT = '#1f2328'
const MESSAGE_MUTED = '#57606a'

const CLASS_MEANING: Record<StripesKind, string> = {
  temperature: 'blue stripes are years colder than the reference mean, red ones warmer',
  precipitation: 'brown stripes are years drier than the reference mean, teal ones wetter',
}
const KIND_NAME: Record<StripesKind, string> = { temperature: 'mean air temperature', precipitation: 'precipitation' }

export interface StripesSvgOptions {
  kind: StripesKind
  /** The size of the image in px; the stripes fill it, less the label's band */
  width?: number
  height?: number
  /** A line of text under the stripes, left out where empty */
  label?: string
}

/** Whether a code point is one XML 1.0 allows in a document (`Char`), the C1 controls (U+007F to U+009F) left out as well, which it allows but discourages */
function isXmlChar(code: number): boolean {
  return code === 0x9 || code === 0xA || code === 0xD
    || (code >= 0x20 && code < 0x7F)
    || (code >= 0xA0 && code <= 0xD7FF)
    || (code >= 0xE000 && code <= 0xFFFD)
    || (code >= 0x10000 && code <= 0x10FFFF)
}

/**
 * Text as it may stand in XML: the characters XML does not allow at all (the C0 and C1 controls but tab, line feed and carriage
 * return, a lone surrogate, U+FFFE and U+FFFF) are left out, which would make the document not well-formed (an image that does not
 * show), and the five characters it reserves are written as entities. Backend text (a station's name, a credit line) comes through here.
 */
function escapeXml(text: string): string {
  return Array.from(text).filter(character => isXmlChar(character.codePointAt(0)!)).join('').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;').replaceAll('\'', '&apos;')
}

/** The number of px of `value` kept inside `[min, max]`, whole */
export function clampSize(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, Math.round(value)))
}

/** Text with no control character, cut to `max` characters with an ellipsis where it is longer */
export function tidyText(text: string, max: number): string {
  // a line: no newline, tab or other control character, however it came
  const plain = Array.from(text, (character) => {
    const code = character.codePointAt(0)!
    return code < 32 || (code >= 127 && code <= 159) ? ' ' : character
  }).join('').replace(/ {2,}/g, ' ').trim()
  const characters = [...plain]
  return characters.length > max ? `${characters.slice(0, max - 1).join('').trimEnd()}…` : plain
}

/** Text that fits `width` px at `size` px type (Arial's average character is about half an em), cut with an ellipsis where it would not */
function fitted(text: string, width: number, size: number): string {
  return tidyText(text, Math.max(4, Math.floor(width / (size * 0.55))))
}

/** The sentence the image is described by (`<title>`): what it shows and where, with the station's name where the answer has it */
export function stripesTitle(data: Pick<StripesValuesResponse, 'series'>, first: number, last: number, kind: StripesKind): string {
  const station = data.series.station
  const name = station.name && station.name !== station.station_id ? `${station.name} (${station.station_id})` : station.station_id
  return `Climate stripes of ${name}: ${KIND_NAME[kind]} of each year, ${first} to ${last}`
}

/**
 * What the colours are relative to, as the answer's reference says (the mean of 1971 to 2000, or the whole record of a station that has too few
 * years in them), and the provider's credit line and licence where the answer carries them: a picture that is shown away from the page
 * keeps who the data is from with it.
 */
export function stripesDescription(data: Pick<StripesValuesResponse, 'reference' | 'metadata'>, kind: StripesKind): string {
  const { centre } = data.reference
  const relative = centre.fallback ? `the mean of the whole record, ${centre.first_year} to ${centre.last_year}` : `the mean of ${CENTRE_PERIOD[0]} to ${CENTRE_PERIOD[1]}`
  const provider = data.metadata?.provider
  const credit = provider?.attribution ? ` ${provider.attribution}${provider.license?.name ? ` (${provider.license.name})` : ''}.` : ''
  return `One stripe for each year; ${CLASS_MEANING[kind]}, relative to ${relative}. A year with no value is left blank.${credit}`
}

/**
 * The stripes of an answer as an SVG document: one rectangle for each year with a value, in the colour of its class.
 *
 * @param data - The stripes of a station, as `fetchStripes` returns them
 * @param options - The kind (which palette), the size and a label line
 * @returns The document, or null where the answer has no year with a value to draw
 */
export function stripesSvg(data: Pick<StripesValuesResponse, 'series' | 'values' | 'reference' | 'metadata'>, options: StripesSvgOptions): string | null {
  const model = buildStripesModel(data.values)
  if (!model)
    return null
  const width = clampSize(options.width ?? DEFAULT_WIDTH, MIN_WIDTH, MAX_WIDTH)
  const height = clampSize(options.height ?? DEFAULT_HEIGHT, MIN_HEIGHT, MAX_HEIGHT)
  const label = tidyText(options.label ?? '', MAX_LABEL_LENGTH)
  // the label has a band of its own under the stripes: a fifth of the image, 16 to 48 px
  const band = label ? clampSize(height * 0.2, 16, 48) : 0
  const stripesHeight = height - band
  const years = model.maxYear - model.minYear + 1
  // the chart's own edges: the left edge of a year is where the span of the years puts it, in whole pixels
  const coordOf = (at: number) => ((at - (model.minYear - 0.5)) / years) * width

  const rects = model.years.map((year, index) => {
    const [x0, x1] = runEdges({ first: year, last: year }, coordOf)
    return `<rect x="${x0}" y="0" width="${x1 - x0}" height="${stripesHeight}" fill="${stripeColour(options.kind, model.classes[index]!)}"/>`
  })

  const size = Math.round(band * 0.6)
  const text = label
    ? `<style>text{fill:${TEXT_LIGHT}}@media (prefers-color-scheme:dark){text{fill:${TEXT_DARK}}}</style>`
    + `<text x="${width / 2}" y="${stripesHeight + Math.round(band * 0.72)}" font-family="${STRIPES_FONT_FAMILY}" font-size="${size}" text-anchor="middle">${escapeXml(fitted(label, width, size))}</text>`
    : ''
  const title = stripesTitle(data, model.minYear, model.maxYear, options.kind)
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" role="img" aria-labelledby="title desc">`
    + `<title id="title">${escapeXml(title)}</title><desc id="desc">${escapeXml(stripesDescription(data, options.kind))}</desc>`
    + `<g shape-rendering="crispEdges">${rects.join('')}</g>${text}</svg>`
}

export interface ErrorSvgOptions {
  /** The size the image would have had, so that the message takes its place in a page */
  width?: number
  height?: number
  /** What is wrong, in a few words: the second line */
  detail: string
}

/**
 * The image that stands where the stripes could not be made: a light paper with what went wrong in two lines. Small to read
 * and to send; the message names no value of the request, so that nothing the caller wrote is echoed into the document.
 *
 * @param options - The size of the place it stands in, and the reason
 * @returns The document
 */
export function stripesErrorSvg(options: ErrorSvgOptions): string {
  const width = clampSize(options.width ?? DEFAULT_WIDTH, MIN_WIDTH, MAX_WIDTH)
  const height = clampSize(options.height ?? DEFAULT_HEIGHT, MIN_HEIGHT, MAX_HEIGHT)
  const head = 'Climate stripes unavailable'
  // the type size follows the smaller side, and the two lines are centred as a block
  const size = clampSize(Math.min(height * 0.3, width / 28), 8, 32)
  const small = Math.max(7, Math.round(size * 0.75))
  const lineGap = Math.round(size * 0.35)
  const blockTop = (height - (size + lineGap + small)) / 2
  const font = `font-family="${STRIPES_FONT_FAMILY}"`
  const detail = escapeXml(fitted(options.detail, width - 16, small))
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" role="img" aria-labelledby="title">`
    + `<title id="title">${escapeXml(`${head}: ${tidyText(options.detail, MAX_LABEL_LENGTH)}`)}</title>`
    + `<rect x="0.5" y="0.5" width="${width - 1}" height="${height - 1}" fill="${MESSAGE_PAPER}" stroke="${MESSAGE_BORDER}"/>`
    + `<text x="${width / 2}" y="${Math.round(blockTop + size * 0.85)}" ${font} font-size="${size}" font-weight="bold" text-anchor="middle" fill="${MESSAGE_TEXT}">${head}</text>`
    + `<text x="${width / 2}" y="${Math.round(blockTop + size + lineGap + small * 0.85)}" ${font} font-size="${small}" text-anchor="middle" fill="${MESSAGE_MUTED}">${detail}</text>`
    + `</svg>`
}
