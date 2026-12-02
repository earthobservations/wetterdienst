import type { ChartTheme } from './chart-theme'
import type { YrSymbol } from './weather-symbols'
import { clampSize, escapeSvgText, fitSvgText, stripNonXmlChars, tidyText } from './svg-text'

/**
 * The forecast chart as an SVG document the app's server answers at `/meteogram.svg` (GH-4583), for a place that can show an image and not a page
 * or a frame (a README, a wiki, an e-mail, a chat). The chart itself is ECharts' own drawing of the page's option (`utils/meteogram-chart.ts`,
 * rendered on the server by `renderToSVGString`); this file is what goes around it and what is made of it:
 *
 * - a heading with the station, a footer with the credits (the provider's and Yr's, which the licences ask to go with the data and the symbols
 *   where they are shown, and the model run the image is of);
 * - the weather symbols, which the option names by an address (`symbolPlaceholder`) and which are drawn as inline SVG, each of the few that
 *   a forecast uses defined once (`<symbol>`) and placed with `<use>`, so that the image loads nothing and is a few kilobytes, not 48 copies of a symbol;
 * - the paper the chart is on (the theme's), as an image has no page behind it that is known to be light or dark;
 * - the image that stands where the forecast could not be made.
 *
 * Plain text, no browser and no canvas. Every text that comes from outside (the station's name, the provider's credit line) goes through
 * `escapeSvgText`, which also leaves out what XML does not allow, so the document is always well-formed.
 */

/** The width of the image in px when none is asked for, and what a width may be: the chart is as wide as the forecast needs up to it */
export const DEFAULT_WIDTH = 800
export const MIN_WIDTH = 320
export const MAX_WIDTH = 2400
/** The hours of the forecast the image shows when none are asked for, and what the hours may be (a run is 247 hours long; the chart's own least span is 6) */
export const DEFAULT_HOURS = 48
export const MIN_HOURS = 6
export const MAX_HOURS = 264

/** The type of everything the image says: a face every system has, since an image carries no font */
export const IMAGE_FONT_FAMILY = 'Helvetica, Arial, sans-serif'

/** The height of the heading above the chart and of the footer under it, in px */
export const HEADING_HEIGHT = 34
export const FOOTER_HEIGHT = 40
/** The longest name and credit line the image holds: the longest station name of MOSMIX is some 20 characters, a credit line some 40 */
export const MAX_NAME_LENGTH = 60
export const MAX_CREDIT_LENGTH = 160

/** What the option's symbols are given as their address, and which the document turns into inline symbols */
export const SYMBOL_PLACEHOLDER = 'wetterdienst-symbol:'

/** The address the option is given for a symbol: no file, and nothing to load */
export function symbolPlaceholder(symbol: YrSymbol): string {
  return `${SYMBOL_PLACEHOLDER}${symbol}`
}

/** The id of the `<symbol>` of a weather symbol in the document */
const symbolId = (symbol: string) => `wds-${symbol}`

/**
 * A symbol of Yr's set, as a `<symbol>` that can be placed with `<use>`: the file's own drawing (its paths, gradients and clip paths, as the set
 * has them, unchanged) with the ids it defines made its own, so that two symbols in one document, which both call a gradient `b`, do not take
 * each other's. Undefined where the file is not a symbol of this shape (a root `svg` with a `viewBox`).
 */
export function symbolDefinition(symbol: string, source: string): string | undefined {
  const match = /^\s*(?:<\?xml[^>]*\?>\s*)?<svg\b([^>]*)>([\s\S]*)<\/svg>\s*$/.exec(source)
  const viewBox = match && /\sviewBox="([\d.\s-]+)"/.exec(match[1]!)
  if (!match || !viewBox)
    return undefined
  const fill = /\sfill="([^"]*)"/.exec(match[1]!)
  const scoped = (id: string) => `${symbolId(symbol)}-${id}`
  const inner = match[2]!
    // the file's own line breaks and indentation are no part of the drawing
    .replace(/>\s+</g, '><')
    .trim()
    .replace(/\bid="([\w-]+)"/g, (_, id: string) => `id="${scoped(id)}"`)
    .replace(/url\(#([\w-]+)\)/g, (_, id: string) => `url(#${scoped(id)})`)
    .replace(/\b((?:xlink:)?href)="#([\w-]+)"/g, (_, name: string, id: string) => `${name}="#${scoped(id)}"`)
  return `<symbol id="${symbolId(symbol)}" viewBox="${viewBox[1]}"${fill ? ` fill="${fill[1]}"` : ''}>${inner}</symbol>`
}

/** An attribute of a tag, or undefined */
function attributeOf(tag: string, name: string): string | undefined {
  return new RegExp(`\\s${name}="([^"]*)"`).exec(tag)?.[1]
}

/**
 * ECharts' drawing with its symbols placed. Each `<image>` that has a `symbolPlaceholder` for its address becomes a `<use>` of the symbol at the same
 * place and size; the symbols that were used are returned with it, to be defined. An image whose symbol `has` no file is left out, never left as an
 * address that would load nothing.
 */
export function placeSymbols(chart: string, has: (symbol: string) => boolean): { svg: string, used: string[] } {
  const used = new Set<string>()
  const pattern = new RegExp(`<image\\b[^>]*\\shref="${SYMBOL_PLACEHOLDER}([\\w-]+)"[^>]*?(?:/>|></image>)`, 'g')
  const svg = chart
    .replace(pattern, (tag, symbol: string) => {
      if (!has(symbol))
        return ''
      used.add(symbol)
      const place = (['x', 'y', 'width', 'height'] as const).map(name => ` ${name}="${attributeOf(tag, name) ?? 0}"`).join('')
      const reference = `#${symbolId(symbol)}`
      return `<use href="${reference}" xlink:href="${reference}"${place}/>`
    })
  return { svg, used: [...used] }
}

/**
 * ECharts' drawing as a document of its own can hold it: the numbers of its ids (`zr0-c3`, which count the charts the process has made, so the same chart
 * would be another text the next time, and with it another `ETag`) are one for all, and its style rule and classes (a hover rule that sets `pointer-events`, for a
 * page's interaction) and its `ecmeta_*` attributes are left out, which an image has no use for.
 */
export function tidyChart(chart: string): string {
  // the style rules are taken out until none is left, so that one left behind by taking out another (`<sty<style></style>le>`) goes too
  let unstyled = chart
  for (let before = ''; before !== unstyled;) {
    before = unstyled
    unstyled = unstyled.replace(/<style\b[^>]*>[\s\S]*?<\/style>/g, '')
  }
  return unstyled
    .replace(/\bzr\d+-/g, 'chart-')
    .replace(/<[^<>]*>/g, tag => tag.replace(/\s(?:ecmeta_\w+|class)="[^"]*"/g, ''))
}

/** The inside of an `<svg>` element: what it holds, whatever it is called and sized */
function innerSvg(svg: string): string {
  const open = svg.indexOf('>', svg.indexOf('<svg'))
  const close = svg.lastIndexOf('</svg>')
  if (open < 0 || close < open)
    throw new TypeError('The chart is not an SVG document.')
  return svg.slice(open + 1, close)
}

export interface MeteogramSvgInput {
  /** ECharts' SVG of the option (`renderToSVGString`), whose symbols are `symbolPlaceholder`s */
  chart: string
  /** the size of the chart in px */
  width: number
  height: number
  theme: ChartTheme
  /** the station's name and id, the heading */
  name: string
  stationId: string
  /** the accessible name and description of the image */
  title: string
  description: string
  /** the lines of the footer: the credits and the model run, from the top */
  footer: readonly string[]
  /** the source of a symbol's file, in the mode of the theme; undefined where there is none */
  symbolSource: (symbol: string) => string | undefined
}

/** The height of the whole image for a chart `chartHeight` px high with `footerLines` lines of credit */
export function imageHeight(chartHeight: number, footerLines: number): number {
  return HEADING_HEIGHT + chartHeight + (footerLines > 0 ? FOOTER_HEIGHT : 8)
}

/**
 * The image: the paper, the heading, the chart with its symbols, and the credits. As wide as the chart.
 *
 * @param input - The chart ECharts drew, the station, the theme and the words
 * @returns The SVG document
 */
export function meteogramSvg(input: MeteogramSvgInput): string {
  const { chart, width, height, theme, name, stationId, title, description, footer, symbolSource } = input
  const sources = new Map<string, string | undefined>()
  const definition = (symbol: string) => {
    if (!sources.has(symbol)) {
      const source = symbolSource(symbol)
      sources.set(symbol, source === undefined ? undefined : symbolDefinition(symbol, source))
    }
    return sources.get(symbol)
  }
  const { svg, used } = placeSymbols(innerSvg(tidyChart(chart)), symbol => definition(symbol) !== undefined)
  const total = imageHeight(height, footer.length)
  const font = `font-family="${IMAGE_FONT_FAMILY}"`
  const heading = `<text x="10" y="22" ${font} font-size="15" font-weight="bold" fill="${theme.textStrong}">${escapeSvgText(fitSvgText(name, width - 20 - 70, 15))}`
    + `<tspan font-weight="normal" font-size="12" fill="${theme.textMuted}"> ${escapeSvgText(`(${stationId})`)}</tspan></text>`
  const lines = footer.map((line, index) => `<text x="10" y="${HEADING_HEIGHT + height + 15 + index * 14}" ${font} font-size="11" fill="${theme.textMuted}">${escapeSvgText(fitSvgText(line, width - 20, 11))}</text>`)
  // the whole document, not only the texts escaped above: ECharts writes the units and labels it is given (a backend's `°C\u0001`) as they are
  return stripNonXmlChars(`<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="${width}" height="${total}" viewBox="0 0 ${width} ${total}" role="img" aria-labelledby="title desc">`
    + `<title id="title">${escapeSvgText(title)}</title><desc id="desc">${escapeSvgText(description)}</desc>`
    + `<defs>${used.map(definition).join('')}</defs>`
    + `<rect width="${width}" height="${total}" fill="${theme.paper}"/>${
      heading
    }<g transform="translate(0 ${HEADING_HEIGHT})">${svg}</g>${
      lines.join('')
    }</svg>`)
}

/** The colours of the image that tells a failure, in each theme: a paper, its border, the heading and the second line */
const MESSAGE = {
  light: { paper: '#f6f8fa', border: '#d0d7de', text: '#1f2328', muted: '#57606a' },
  dark: { paper: '#161b22', border: '#3d444d', text: '#e6edf3', muted: '#9198a1' },
} as const

export interface MeteogramErrorInput {
  /** The width of the place the image would have stood in; its height is a part of it */
  width?: number
  theme?: 'light' | 'dark'
  /** What is wrong, in a few words: the second line */
  detail: string
}

/**
 * The image that stands where the forecast could not be made: a small paper with what went wrong in two lines, in the theme asked for. The message
 * names no value of the request, so that nothing the caller wrote is echoed into the document.
 *
 * @param input - The width of the place it stands in, the theme and the reason
 * @returns The SVG document
 */
export function meteogramErrorSvg(input: MeteogramErrorInput): string {
  const { width: asked = DEFAULT_WIDTH, theme = 'light', detail } = input
  const width = clampSize(asked, MIN_WIDTH, MAX_WIDTH)
  const height = clampSize(width * 0.28, 100, 240)
  const colours = MESSAGE[theme]
  const head = 'Forecast unavailable'
  const size = clampSize(width / 28, 14, 24)
  const small = Math.max(11, Math.round(size * 0.7))
  const lineGap = Math.round(size * 0.4)
  const blockTop = (height - (size + lineGap + small)) / 2
  const font = `font-family="${IMAGE_FONT_FAMILY}"`
  const shown = escapeSvgText(fitSvgText(detail, width - 24, small))
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" role="img" aria-labelledby="title">`
    + `<title id="title">${escapeSvgText(`${head}: ${tidyText(detail, MAX_CREDIT_LENGTH)}`)}</title>`
    + `<rect x="0.5" y="0.5" width="${width - 1}" height="${height - 1}" fill="${colours.paper}" stroke="${colours.border}"/>`
    + `<text x="${width / 2}" y="${Math.round(blockTop + size * 0.85)}" ${font} font-size="${size}" font-weight="bold" text-anchor="middle" fill="${colours.text}">${head}</text>`
    + `<text x="${width / 2}" y="${Math.round(blockTop + size + lineGap + small * 0.85)}" ${font} font-size="${small}" text-anchor="middle" fill="${colours.muted}">${shown}</text>`
    + '</svg>'
}
