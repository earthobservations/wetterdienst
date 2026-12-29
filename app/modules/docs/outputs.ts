// The recorded outputs of the `{code-cell}` blocks (GH-3419). The pages do not run their cells (the app has no Python and no
// network to the providers): `tests/test_docs_samples.py` records what each cell prints into one JSON document
// (`WD_DOCS_RECORD`), which the release of the app does before it builds the image (`docker-publish-app.yml`, GH-5178), and the
// conversion puts the text after the code of the cell where the cell's code is still the code that printed it. A cell that was
// edited since shows its code alone until the next recording; a cell that failed when it was recorded shows no output.
//
// The file is data that another job wrote: it is read within a size limit, a cell that is not of the shape is left out, and the
// text stands in a code block, cut to `MAX_OUTPUT_LINES` and `MAX_OUTPUT_CHARS`.

import { existsSync, readFileSync, statSync } from 'node:fs'

/** A recording of every cell is a few hundred kB; a larger file is not one */
export const MAX_FILE_BYTES = 2_000_000
/** What a page shows of one output */
export const MAX_OUTPUT_LINES = 60
export const MAX_OUTPUT_CHARS = 8_000

export interface RecordedCell {
  /** The place of the cell on its page: the number of the `{code-cell}` block, counted from 0 */
  index: number
  line: number
  /** `cell_hash` of the code that was run */
  hash: string
  output: string
  error: string | null
  /** The charts the cell wrote, as SVG files */
  images?: RecordedImage[]
}

export interface RecordedImage {
  name: string
  svg: string
}

/** A chart of a year of daily values is some 150 kB */
export const MAX_IMAGE_CHARS = 500_000

export interface OutputsDocument {
  version: 1
  pages: Record<string, RecordedCell[]>
}

/** The document at a path, or undefined where there is none or it is not one this build reads (said in `problem`) */
export function readOutputs(path: string): { document?: OutputsDocument, problem?: string } {
  if (!existsSync(path))
    return {}
  try {
    if (statSync(path).size > MAX_FILE_BYTES)
      return { problem: `${path} is larger than ${MAX_FILE_BYTES} bytes` }
    const document = JSON.parse(readFileSync(path, 'utf8')) as Partial<OutputsDocument> | null
    if (document?.version !== 1 || typeof document.pages !== 'object' || document.pages === null)
      return { problem: `${path} is no document of version 1 of the outputs` }
    const pages = Object.fromEntries(Object.entries(document.pages).map(([page, cells]) =>
      [page, Array.isArray(cells) ? cells.filter(isCell) : []]))
    return { document: { version: 1, pages } }
  }
  catch (error) {
    return { problem: `${path} cannot be read: ${(error as Error).message}` }
  }
}

function isCell(cell: unknown): cell is RecordedCell {
  const { index, hash, output, error } = (cell ?? {}) as Partial<RecordedCell>
  return Number.isInteger(index) && typeof hash === 'string' && typeof output === 'string'
    && (error === null || error === undefined || typeof error === 'string')
}

/** The elements a chart of Vega is made of, and the few it may add */
const SVG_ELEMENTS = new Set(['svg', 'g', 'path', 'line', 'rect', 'text', 'tspan', 'circle', 'polygon', 'polyline', 'title', 'desc', 'defs', 'clipPath', 'linearGradient', 'stop'])
/** A tag as a serialiser writes it: a name, attributes in double quotes, and the end */
const SVG_TAG = /<\/?([^\s/<>"'=]+)((?:\s+[^\s/<>"'=]+="[^"<]*")*)\s*\/?>/g

/**
 * A picture the site may serve as a file of its own (the recording is data another job wrote): an SVG with a plain name, of a
 * size a chart has, made of the elements a chart is made of, with no handler, no link out of the file and no character
 * reference that could spell one. What the list does not name is refused, so that another spelling of a script is too
 */
function isImage(image: unknown): image is RecordedImage {
  const { name, svg } = (image ?? {}) as Partial<RecordedImage>
  if (typeof name !== 'string' || !/^[\w-]+\.svg$/.test(name) || typeof svg !== 'string' || svg.length > MAX_IMAGE_CHARS || !svg.startsWith('<svg'))
    return false
  // the five references of XML itself
  if (/&(?!(?:amp|lt|gt|quot|apos);)/.test(svg))
    return false
  for (const [, element, attributes] of svg.matchAll(SVG_TAG)) {
    if (!SVG_ELEMENTS.has(element!))
      return false
    for (const [, attribute, value] of attributes!.matchAll(/([^\s=]+)="([^"]*)"/g)) {
      // a browser reads a presentation attribute as CSS: `mask`, `filter` and `cursor` load what they name, a backslash
      // spells `url` another way, and `image-set` needs no `url` at all
      if (/^on|^(?:style|mask|filter|cursor)$|(?:^|:)(?:href|src)$/i.test(attribute!) || /\\|url\((?!#)|(?:image|image-set|src)\(/i.test(value!))
        return false
    }
  }
  // every `<` began a tag that was looked at
  return !svg.replace(SVG_TAG, '').includes('<')
}

/**
 * The text a page shows of an output: the control characters a terminal writes are taken out (a carriage return would end a
 * line for the Markdown parser), and what is longer than a reader wants is cut at the end of a line (a line longer than all of
 * it, in its middle), with a line that says so
 */
export function shownOutput(output: string): string {
  // (a terminal's colour codes as a whole, not their escape character alone)
  // oxlint-disable-next-line no-control-regex -- the control characters are what is taken out
  const all = output.replace(/\u001B\[[0-9;]*m/g, '').replace(/\r\n?/g, '\n').replace(/[\u0000-\u0008\u000B-\u001F\u007F]/g, '').split('\n')
  const text = all.slice(0, MAX_OUTPUT_LINES).join('\n')
  if (text.length > MAX_OUTPUT_CHARS) {
    const end = text.lastIndexOf('\n', MAX_OUTPUT_CHARS)
    // (not between the two halves of a character outside the basic plane)
    return `${text.slice(0, end > 0 ? end : MAX_OUTPUT_CHARS).replace(/[\uD800-\uDBFF]$/, '')}\n… (output cut)`
  }
  return all.length > MAX_OUTPUT_LINES ? `${text}\n… (${all.length - MAX_OUTPUT_LINES} more lines)` : text
}

export interface OutputLookup {
  /** The output to put after the cell, or undefined: none recorded, recorded for other code, or recorded as failed */
  (file: string, index: number, hash: string): string | undefined
  /** The charts to put after the cell, under the same conditions */
  images: (file: string, index: number, hash: string) => RecordedImage[]
  /** What the lookups found, for the report of the build */
  stats: { shown: number, stale: number, failed: number }
}

export function outputLookup(document: OutputsDocument | undefined): OutputLookup {
  const stats = { shown: 0, stale: 0, failed: 0 }
  const recorded = (file: string, index: number) =>
    (document && Object.hasOwn(document.pages, file) ? document.pages[file] : undefined)?.find(cell => cell.index === index)
  const lookup = ((file: string, index: number, hash: string) => {
    const cell = recorded(file, index)
    if (!cell)
      return undefined
    if (cell.hash !== hash) {
      stats.stale++
      return undefined
    }
    if (cell.error) {
      stats.failed++
      return undefined
    }
    if (!cell.output.trim())
      return undefined
    stats.shown++
    return shownOutput(cell.output)
  }) as OutputLookup
  lookup.images = (file, index, hash) => {
    const cell = recorded(file, index)
    if (!cell || cell.hash !== hash || cell.error || !Array.isArray(cell.images))
      return []
    return cell.images.filter(isImage)
  }
  lookup.stats = stats
  return lookup
}
