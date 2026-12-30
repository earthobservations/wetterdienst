// MyST to the Markdown the app renders (GH-3419). The pages under `docs/` stay as they are (MyST, which GitHub shows as it is); this
// turns what only MyST reads into what Nuxt Content (MDC) and a plain reader of the `.md` understand. Pure: what it reads from elsewhere
// (the generated pages, the files an `{include}` names, the recorded outputs of the cells, the labels and anchors of the whole tree) is handed to it, so that a test can hold it.
//
// What it converts, with the counts of the whole of `docs/`:
//   {toctree}            64   removed; its entries are the order of the navigation (`tree.ts`)
//   {term}`name`       2249   a link to the parameter's entry of the glossary page
//   {code-cell}          62   a `python` block, followed by the recorded output of the cell where there is one that still fits
//   {autodoc2-object}    51   the Markdown griffe wrote for the object, its headings below the heading the directive stands under
//   {provider-facts}, {provider-matrix}, {provider-resolution}, {provider-dataset}: the parts of a provider page that the metadata
//                             holds (`docs/_gen/provider_pages.py`)
//   {note}, {warning}    10   a callout (`::note`, `::warning`; a block quote in the `.md`); `> [!NOTE]` of the README the same
//   {include}             3   the file's text (the README from a marker, LICENSE, CHANGELOG)
//   {parameter-glossary}, {aggregation-definitions}, {timestamp-position-definitions}, {mosmix-elements}, {provider-licenses}, {warning-codes}:
//                             the Markdown `docs/_gen/generate.py` wrote under that name
//   <!-- parameters -->, <!-- example -->, <!-- intro -->, <!-- demo -->, <!-- cards -->, <!-- tasks -->, <!-- licences -->
//                             a part of a page that the app sets off or lays out: a `div` of its own in the app, nothing in the `.md`
//   <!-- tabs -->             the variants of one example, each after its label (`**Python**`): tabs in the app, one after the other,
//                             with their labels, in the `.md` (GH-5029)
//   <!-- live-estimate ... --> the live example of interpolation or summary (`DocsLiveEstimate.vue`) in the app; its table, which stands between
//                             the marks, in the `.md` (GH-5175)
//   {ref}                 2   a link to the heading that follows the `(label)=` line
//   [text](page.md#a)   796   a link to the page's route, or to the repository where the file is outside `docs/`; `docs:page.md#a`
//                             (what the generator writes) is the same from the root of `docs/`
//
// Every link, anchor, `{term}`, `{ref}` and generated page that does not resolve is a problem, which `docs.yml`'s converter job holds the
// pages to.

import { createHash } from 'node:crypto'
import { closesFence, fenceOf, headingOf } from './lines'

export type Target = 'mdc' | 'gfm'

export interface ConvertOptions {
  /** The path of the page below `docs/`, `usage/restapi.md` */
  file: string
  /** The Markdown a generated directive stands for (`parameter-glossary`, `autodoc2-object` with its argument), or undefined for one that has none */
  generated?: (name: string, argument: string) => string | undefined
  /** The text of a file an `{include}` names, by its path below `docs/` (`../CHANGELOG.md`, which is outside it) */
  include?: (path: string) => string | undefined
  /** How much of an included file to keep: the first N sections that start with `## ` */
  includeSections?: number
  /** The recorded output of the `index`-th `{code-cell}` of this page, of the code with this hash; undefined where there is none */
  cellOutput?: (file: string, index: number, hash: string) => string | undefined
  /** The recorded charts of that cell, each with its file name and the address the build serves it at */
  cellImages?: (file: string, index: number, hash: string) => { name: string, src: string }[]
  /** The route of a page below `docs/`, or undefined for a page that is not served */
  routeOf: (file: string) => string | undefined
  /** The anchors of the headings of a page below `docs/`, for the link check; undefined where the page is not known */
  anchorsOf?: (file: string) => string[] | undefined
  /** The names the glossary page has an entry for, so that a `{term}` of a name it has not is a problem (as Sphinx's unresolved reference is) */
  terms?: ReadonlySet<string>
  /** The target of a `(label)=` name: the page below `docs/` and the id the page gives the heading that follows (the build reads the ids from the parser the page is rendered by) */
  labels?: ReadonlyMap<string, { file: string, anchor: string }>
  /** What the output is for: MDC for the renderer, GFM for the `.md` of the page, which any reader of Markdown understands */
  target?: Target
}

/**
 * One `{toctree}` block: its `:caption:` (null where it has none), its `:section:` (null where it has none: the heading the sidebar puts over
 * the groups of the consecutive toctrees that name it, `navigation.ts`) and its entries as written (`path` or `Title <path>`), in order
 */
export interface Toctree {
  caption: string | null
  section: string | null
  entries: string[]
}

export interface ConvertResult {
  title: string
  description: string
  body: string
  /** The entries of the `{toctree}` blocks, as written */
  toctree: string[]
  /** The `{toctree}` blocks themselves, each with its caption: the navigation's groups (`navigation.ts`) */
  toctrees: Toctree[]
  /** What could not be converted or does not resolve: an unknown directive, a link to a page or an anchor that is not there */
  problems: string[]
  /** The `(label)=` targets of the page, each with how many headings of the body come before it: the heading that follows is the one it names */
  labels: { name: string, before: number }[]
}

const REPOSITORY = 'https://github.com/earthobservations/wetterdienst/blob/main/'
/** The README's icon, as it names it for GitHub and PyPI: the app has the same file of its own (`public/icon.svg`), which loads from no other host */
export const README_ICON = 'https://raw.githubusercontent.com/earthobservations/wetterdienst/main/assets/icon.svg'
/** The images of the app's own site, which the hosted instance may load (the pages are on it): the examples of `web-app/embedding.md` */
const OWN_IMAGES = 'https://wetterdienst.eobs.org/'

function isForeign(src: string): boolean {
  return !src.startsWith(OWN_IMAGES)
}

/** A comment in a file that is included where the app's text starts, which is after the badges of the README (images of other hosts) */
export const APP_START = '<!-- docs-app-start -->'

const ADMONITIONS: Record<string, string> = { note: 'Note', warning: 'Warning', tip: 'Tip', important: 'Important', caution: 'Caution', attention: 'Warning', hint: 'Tip', danger: 'Warning', seealso: 'See also' }
/** The callout components Nuxt UI has; the others of MyST are one of these */
const CALLOUTS: Record<string, string> = { note: 'note', warning: 'warning', tip: 'tip', caution: 'caution', important: 'note', attention: 'warning', hint: 'tip', danger: 'caution', seealso: 'note' }

const GENERATED = new Set(['parameter-glossary', 'aggregation-definitions', 'timestamp-position-definitions', 'mosmix-elements', 'provider-licenses', 'warning-codes', 'autodoc2-object', 'provider-facts', 'provider-matrix', 'provider-resolution', 'provider-dataset'])

interface Block {
  /** `{name}` of the directive, or '' for a plain fence */
  name: string
  argument: string
  options: string[]
  content: string[]
  /** The lines of the fence as written, for a plain one */
  raw: string[]
}

/**
 * The marks around a part of a page, each a line of its own. They are comments, which GitHub does not show, so a writer needs no HTML and
 * the page reads there as it did. `<!-- tabs -->` holds the variants of an example; the others name a `div` the app's styles know
 * (`main.css`: `.docs-<name>`), and hold no note or warning.
 */
const MARK = /^<!-- (\/)?(parameters|parameter-table|facts|dataset-table|licences|example|intro|demo|cards|tasks|tabs) -->$/

/**
 * The marks around the live example of interpolation or summary (GH-5175): the opening one names which of the two it opens with. What stands
 * between them is the example as text, a table, which the app's example replaces.
 */
const LIVE_MARK = /^<!-- (?:live-estimate (interpolation|summary)|\/live-estimate) -->$/

/** A line that was meant as one of the marks and is none: indented, or without the spaces. It would stay a comment that does nothing */
const NEAR_MARK = /^<!--\/?(?:parameters|parameter-table|facts|dataset-table|licences|example|intro|demo|cards|tasks|tabs|live-estimate)-->$/

/** The labels of the variants of an example and the name each is kept by: the reader's choice goes from page to page by it (GH-5029) */
export const TAB_LABELS: Readonly<Record<string, string>> = { 'Python': 'python', 'Command line': 'cli', 'REST': 'rest', 'MCP': 'mcp' }

/** A line that is one bold word or phrase and nothing else: a label of a variant */
const TAB_LABEL = /^\*\*([^*]+)\*\*$/

/** The start of the line that marks where a `(label)=` stood; not a character a page has */
const LABEL_MARK = '\u0001'

/** How many headings a converted text has before the line at `upto`, the ones in code blocks not counted (a line of colons opens none there: it is a component of the app) */
function headingsBefore(lines: readonly string[], upto: number): number {
  let count = 0
  let open: ReturnType<typeof fenceOf> = null
  for (const line of lines.slice(0, upto)) {
    const mark = fenceOf(line)
    if (open === null && mark && mark.char !== ':') {
      open = mark
      continue
    }
    if (open !== null) {
      if (closesFence(line, open))
        open = null
      continue
    }
    if (headingOf(line))
      count++
  }
  return count
}

/** What one page's conversion carries through the blocks it holds */
interface Context {
  opts: ConvertOptions
  target: Target
  problems: string[]
  toctree: string[]
  toctrees: Toctree[]
  /** How many `{code-cell}` blocks the page has had so far, of any language: the place of a cell is its number */
  cells: number
  /** The name of the open `<!-- ... -->` part, if one is open */
  region: string | null
  /** How many `<!-- tabs -->` blocks the page has had so far: the number of a block is in the ids of its tabs */
  tabBlocks: number
}

/** Resolve `target` from the folder of the page `from`: the path below `docs/`, or one that leaves it (`../README.md`) with its leading `..` */
export function resolvePath(from: string, target: string): string {
  const parts = from.split('/').slice(0, -1)
  for (const part of target.split('/')) {
    if (part === '.' || part === '')
      continue
    if (part !== '..')
      parts.push(part)
    else if (parts.length && parts[parts.length - 1] !== '..')
      parts.pop()
    else parts.push('..')
  }
  return parts.join('/')
}

function leavesDocs(path: string): boolean {
  return path.startsWith('..')
}

/** Read a fenced block that starts at `lines[start]`: the block and the index of the line after its closing fence */
function readBlock(lines: string[], start: number): { block: Block, next: number, indent: string } {
  const open = fenceOf(lines[start]!)!
  let end = start + 1
  while (end < lines.length && !closesFence(lines[end]!, open))
    end++
  const inner = lines.slice(start + 1, end)
  const directive = directiveOf(open.info)
  const block: Block = { name: directive?.name ?? '', argument: directive?.argument ?? '', options: [], content: inner, raw: lines.slice(start, Math.min(end + 1, lines.length)) }
  if (directive) {
    // the options of a directive: a YAML block between two `---` lines, or lines of `:key: value`, then a blank line
    let i = 0
    if (inner[0]?.trim() === '---') {
      const close = inner.indexOf('---', 1)
      if (close > 0) {
        block.options = inner.slice(1, close)
        i = close + 1
      }
    }
    else {
      while (i < inner.length && /^:[\w-]+:/.test(inner[i]!)) {
        block.options.push(inner[i]!)
        i++
      }
    }
    block.content = inner.slice(i)
    if (block.content[0]?.trim() === '')
      block.content = block.content.slice(1)
  }
  return { block, next: Math.min(end + 1, lines.length), indent: open.indent }
}

/** The value of a toctree option (`:caption: Text`, or `caption: Text` in a YAML block), or null where there is none or it is empty */
function toctreeOption(options: readonly string[], name: string): string | null {
  for (const option of options) {
    const match = new RegExp(`^:?${name}:(.*)$`).exec(option.trim())
    if (match)
      return match[1]!.trim().replace(/^(["'])(.*)\1$/, '$2') || null
  }
  return null
}

/** The `:caption:` of a toctree, the name of its group in the sidebar */
export function captionOf(options: readonly string[]): string | null {
  return toctreeOption(options, 'caption')
}

/** The `:section:` of a toctree: the heading the sidebar puts over its group and over the groups of the toctrees after it that name none (an option of this app, not of Sphinx, GH-4672) */
export function sectionOf(options: readonly string[]): string | null {
  return toctreeOption(options, 'section')
}

/** `{name} argument` of the line that opens a directive */
function directiveOf(info: string): { name: string, argument: string } | null {
  if (!info.startsWith('{'))
    return null
  const close = info.indexOf('}')
  const name = info.slice(1, close)
  if (close < 2 || !/^[\w:-]+$/.test(name))
    return null
  return { name, argument: info.slice(close + 1).trim() }
}

/** A role's text, `title <target>`, as its two parts; a text with no `<target>` is the target alone */
function splitNamed(text: string): { title: string | null, target: string } {
  const at = text.lastIndexOf('<')
  if (text.endsWith('>') && at > 0)
    return { title: text.slice(0, at).trim(), target: text.slice(at + 1, -1) }
  return { title: null, target: text }
}

function option(block: Block, key: string): string | undefined {
  const found = block.options.find(line => line.startsWith(`:${key}:`))
  return found?.slice(key.length + 2).trim()
}

function callout(kind: string, text: string, target: Target): string {
  text = text.replace(/\n+$/, '')
  if (target === 'gfm') {
    const quoted = text.split('\n').map(line => (line ? `> ${line}` : '>'))
    return [`> **${ADMONITIONS[kind] ?? 'Note'}**`, '>', ...quoted].join('\n')
  }
  return `::${CALLOUTS[kind] ?? 'note'}\n${text}\n::`
}

/** The kind of a GitHub alert's first line (`> [!WARNING]`), or null for any other line */
function alertOf(line: string): string | null {
  if (!line.startsWith('>'))
    return null
  const rest = line.slice(1).trim()
  if (!rest.startsWith('[!') || !rest.endsWith(']'))
    return null
  const kind = rest.slice(2, -1).toLowerCase()
  return /^[a-z]+$/.test(kind) ? kind : null
}

/** The first `n` sections (`## `) of a Markdown text, with what comes before the first */
function firstSections(text: string, n: number): string {
  let seen = 0
  const out: string[] = []
  let open: ReturnType<typeof fenceOf> = null
  for (const line of text.split('\n')) {
    const mark = fenceOf(line)
    if (open === null && mark)
      open = mark
    else if (open !== null && closesFence(line, open))
      open = null
    if (open === null && line.startsWith('## ')) {
      seen++
      if (seen > n)
        break
    }
    out.push(line)
  }
  return out.join('\n')
}

/** The text of a file from the marker the app starts at (`<!-- docs-app-start -->`), else from the options of the directive: `:start-after:`, `:end-before:`, `:start-line:` (counted from 0, as MyST does), `:relative-docs:` */
function included(text: string, block: Block, file: string, problems: string[]): string {
  const appStart = text.indexOf(APP_START)
  if (appStart >= 0) {
    text = text.slice(appStart + APP_START.length)
  }
  else {
    const after = option(block, 'start-after')
    if (after) {
      const at = text.indexOf(after)
      if (at >= 0)
        text = text.slice(at + after.length)
      else
        problems.push(`${file}: {include} finds no "${after}" for :start-after:`)
    }
  }
  const before = option(block, 'end-before')
  if (before) {
    const at = text.indexOf(before)
    if (at >= 0)
      text = text.slice(0, at)
    else
      problems.push(`${file}: {include} finds no "${before}" for :end-before:`)
  }
  const startLine = option(block, 'start-line')
  if (startLine)
    text = text.split('\n').slice(Number(startLine)).join('\n')
  // `:relative-docs: docs/`: the links of a file of the repository's root, written for it, are read from the folder `docs/` of the page that includes it
  const relative = option(block, 'relative-docs')
  if (relative)
    text = text.replaceAll(`](${relative}`, '](').replaceAll(`href="${relative}`, 'href="')
  return text.replace(/^\n+/, '')
}

/** Inline conversions of one line outside code: roles, links, images. Code spans are left alone. */
function inline(line: string, ctx: Context): string {
  const { opts, problems } = ctx
  // the roles first: `{term}` and its code span are one thing, and a role's text is no code
  let text = line.replace(/(?<!`)\{(term|ref|doc)\}`([^`]+)`/g, (_whole, role: string, body: string) => roleLink(role, body, opts, problems))
  // a name in a table of parameters may break after an underscore and nowhere else: it is no code span then, in which nothing can stand
  if (ctx.target === 'mdc' && ctx.region === 'parameter-table')
    text = text.replace(/^\| \[`([a-z0-9_]+)`\]/gm, (_whole, name: string) => `| [${name.replaceAll('_', '\\_<wbr>')}]`)
  // the code spans are put aside, so that a link whose label is code (`[`name`](page.md)`) is read as a link and a span's text is left alone
  const spans: string[] = []
  text = text.replace(/`+[^`]+`+/g, (span) => {
    spans.push(span)
    return `\u0000${spans.length - 1}\u0000`
  })
  text = text.replaceAll(README_ICON, '/icon.svg')
  // an image of another host is not loaded (the pages' policy allows none, and the reader's address would go to the host): an image
  // that is a link (a badge) is its alt text, and a lone one a link to it
  text = text.replace(/\[!\[([^\]]*)\]\(((?:https?:)?\/\/[^)\s]+)\)\]/g, (whole, alt: string, src: string) => isForeign(src) ? `[${alt}]` : whole)
  text = text.replace(/!\[([^\]]*)\]\(((?:https?:)?\/\/[^)\s]+)\)/g, (whole, alt: string, src: string) => isForeign(src) ? `[${alt}](${src})` : whole)
  text = text.replace(/<img\b[^>]*>/g, (tag) => {
    const src = /\bsrc="((?:https?:)?\/\/[^"]*)"/.exec(tag)?.[1]
    if (!src || !isForeign(src))
      return tag
    return /\balt="([^"]*)"/.exec(tag)?.[1] ?? ''
  })
  text = text.replace(/(!?)\[([^\]]*)\]\(([^)\s]+)((?:\s+"[^"]*")?)\)/g, (_whole, bang: string, label: string, href: string, title: string) => {
    if (bang)
      return `![${label}](${href}${title})`
    return `[${label}](${link(href, opts, problems)}${title})`
  })

  return text.replace(/\0(\d+)\0/g, (_whole, at: string) => spans[Number(at)]!)
}

function roleLink(role: string, text: string, opts: ConvertOptions, problems: string[]): string {
  if (role === 'term') {
    const named = splitNamed(text)
    const name = named.target
    const route = opts.routeOf('data/parameters.md')
    if (opts.terms && !opts.terms.has(name))
      problems.push(`${opts.file}: {term}\`${name}\` is no entry of the glossary`)
    // an entry of the glossary page: its heading is the name, so the anchor is the name's id
    if (!route) {
      problems.push(`${opts.file}: {term}\`${name}\` has no glossary page`)
      return `\`${name}\``
    }
    return `[\`${named.title ?? name}\`](${route}#${name.toLowerCase()})`
  }
  if (role === 'ref') {
    const named = splitNamed(text)
    const label = named.target
    const target = opts.labels?.get(label)
    if (!target) {
      problems.push(`${opts.file}: {ref}\`${text}\` names a label that is not there`)
      return named.title ?? text
    }
    const route = opts.routeOf(target.file)
    const href = route ? `${route}#${target.anchor}` : pageUrl(target.file, target.anchor)
    return `[${named.title ?? label}](${href})`
  }
  problems.push(`${opts.file}: the role {${role}} is not converted`)
  return `\`${text}\``
}

/** Where a page that the app does not serve is: its source in the repository (Read the Docs, which served every page, is retired) */
function pageUrl(file: string, anchor?: string): string {
  return `${REPOSITORY}docs/${file}${anchor ? `#${anchor}` : ''}`
}

/**
 * The page of the app that a Read the Docs address names (`https://wetterdienst.readthedocs.io/en/latest/usage/cli.html#x`, `/en/stable/`,
 * `<dir>/`, `<dir>/index.html`, the root): the app serves the documentation, so a link out there (the README's, which the home page includes)
 * stays in it. Only where the page is one of the app's; any other address, and a page that is not there, is left as written. The anchor is kept:
 * a Sphinx id that the page does not have is followed through the page's `aliases` when it is opened.
 */
function readTheDocsRoute(href: string, opts: ConvertOptions): string | undefined {
  const match = /^https?:\/\/wetterdienst\.readthedocs\.io(?:\/en\/(?:latest|stable))?\/([^?#]*)(?:#([^?]*))?$/.exec(href)
  if (!match)
    return undefined
  const [, path = '', anchor] = match
  const file = path === '' || path.endsWith('/') ? `${path}index.md` : path.endsWith('.html') ? path.replace(/\.html$/, '.md') : undefined
  const route = file ? opts.routeOf(file) : undefined
  return route ? `${route}${anchor ? `#${anchor}` : ''}` : undefined
}

/**
 * The page of the app that an address of the documentation names (`https://wetterdienst.eobs.org/docs/usage/cli#x`, `/docs`; `http://` as well): the README, which
 * the home page includes, links to the documentation by its address, and a link in the app stays in the app. Only where the path is a page of
 * `docs/` (`rest-api/reference` is not); any other address is left as written.
 */
function ownDocsRoute(href: string, opts: ConvertOptions): string | undefined {
  const match = /^https?:\/\/wetterdienst\.eobs\.org\/docs(?:\/([^?#]*))?(?:#([^?]*))?$/.exec(href)
  if (!match)
    return undefined
  const [, path = '', anchor] = match
  const base = path.replace(/\/$/, '')
  const route = (base === '' ? opts.routeOf('index.md') : opts.routeOf(`${base}.md`) ?? opts.routeOf(`${base}/index.md`))
  return route ? `${route}${anchor ? `#${anchor}` : ''}` : undefined
}

function link(href: string, opts: ConvertOptions, problems: string[]): string {
  // a route of the app (what a role has made of its text already) is a link as it is
  if (href.startsWith('/'))
    return href
  const own = readTheDocsRoute(href, opts) ?? ownDocsRoute(href, opts)
  if (own)
    return own
  // `docs:usage/page.md#a`: from the root of `docs/`, which is how the generator names a page (it knows no page it is included in)
  const fromRoot = href.startsWith('docs:')
  // with the angle brackets Markdown allows around a destination
  if (!fromRoot && /^<?(?:[a-z][a-z0-9+.-]*:|\/\/)/i.test(href))
    return href
  const [path = '', anchor] = (fromRoot ? href.slice('docs:'.length) : href).split('#') as [string, string | undefined]
  if (path === '') {
    const own = opts.anchorsOf?.(opts.file)
    if (anchor && own && !own.includes(anchor))
      problems.push(`${opts.file}: #${anchor} is no heading of the page`)
    return href
  }
  const resolved = fromRoot ? path : resolvePath(opts.file, path)
  if (leavesDocs(resolved)) {
    // the repository's files: README.md, CHANGELOG.md, src/, tests/
    const repoPath = resolved.replace(/^(\.\.\/)+/, '')
    return `${REPOSITORY}${repoPath}${anchor ? `#${anchor}` : ''}`
  }
  if (!resolved.endsWith('.md')) {
    // a relative link that is no page leads nowhere in the app: a label of MyST (`[text](label)`), or a `.md` left out
    problems.push(`${opts.file}: ${href} is no page of the documentation`)
    return href
  }
  const known = opts.anchorsOf?.(resolved)
  if (opts.anchorsOf && known === undefined)
    problems.push(`${opts.file}: ${href} names a page that is not there`)
  else if (anchor && known && !known.includes(anchor))
    problems.push(`${opts.file}: ${href} names a heading that is not there`)
  const route = opts.routeOf(resolved)
  return route ? `${route}${anchor ? `#${anchor}` : ''}` : pageUrl(resolved, anchor)
}

/** A backslash escape, or a run of backticks */
const ESCAPE_OR_TICKS = /(\\[\\`*_{}[\]()<>#+\-.!|~"'$%&,/:;=?@^]|`+)/
/** Emphasis of asterisks, and of underscores, which mark it only where they do not stand inside a word */
const ASTERISKS = /(\*{1,3})(?=\S)([\s\S]*?[^\s*])\1/g
const UNDERSCORES = /(?<![\p{L}\p{N}_])(_{1,3})(?=\S)([\s\S]*?[^\s_])\1(?![\p{L}\p{N}_])/gu
/** Stands for a piece that is set aside, around its number: a character of the private use area, which no page has */
const ASIDE = '\uE000'

/** A line of Markdown as the text a reader sees: links as their words, code and emphasis without their marks, every other sign as written */
function plainText(markdown: string): string {
  // what is written literally is set aside: the marks in it are its text (GH-5056)
  const literal: string[] = []
  const aside = (piece: string) => `${ASIDE}${literal.push(piece) - 1}${ASIDE}`
  // text at the even places, an escape or a run of backticks at the odd ones
  const tokens = markdown.split(ESCAPE_OR_TICKS)
  let text = ''
  for (let i = 0; i < tokens.length; i++) {
    const token = tokens[i]!
    if (i % 2 === 0) {
      text += token
    }
    else if (token.startsWith('\\')) {
      text += aside(token.slice(1))
    }
    else {
      // a code span ends at the next run of as many backticks; without one they are text
      const end = tokens.findIndex((other, k) => k > i && k % 2 === 1 && other === token)
      if (end < 0) {
        text += token
      }
      else {
        text += aside(tokens.slice(i + 1, end).join('').trim())
        i = end
      }
    }
  }
  text = text.replace(/\[([^\]]*)\]\([^)]*\)/g, '$1')
  // emphasis inside emphasis takes a second pass
  for (let before = ''; before !== text;) {
    before = text
    text = text.replace(ASTERISKS, '$2').replace(UNDERSCORES, '$2')
  }
  return text.replace(/\uE000(\d+)\uE000/g, (_, index) => literal[Number(index)]!)
}

/** The first paragraph of a page as plain text, for a description */
function describe(lines: string[]): string {
  const paragraph: string[] = []
  let fence = false
  // the open blocks of MDC, innermost last: whether each is one whose text does not describe the page (a callout, an example)
  const open: boolean[] = []
  for (const line of lines) {
    // a callout (`::note` ... `::`) is not the page's first paragraph, nor is a variant of an example; a part that the app lays out
    // (`::div{.docs-intro}`) is. Before the fences: a line of three colons is one too
    if (!fence && line.startsWith('::')) {
      // what follows the colons names the block that opens; a line of colons alone closes one
      const name = line.replace(/^:+/, '')
      if (name)
        open.push(!name.startsWith('div{.docs-intro}'))
      else open.pop()
    }
    else if (fenceOf(line)) {
      fence = !fence
    }
    if (fence || open.includes(true) || line.startsWith('::') || /^\s*(?:[#|><\-*{]|!\[|\d+\.)/.test(line)) {
      if (paragraph.length)
        break
      continue
    }
    if (line.trim() === '') {
      if (paragraph.length)
        break
      continue
    }
    paragraph.push(line.trim())
  }
  const text = plainText(paragraph.join(' '))
  return text.length > 200 ? `${text.slice(0, text.lastIndexOf(' ', 197))}...` : text
}

/**
 * The hash of the code of a cell, which the recording of the outputs makes alike (`cell_hash` of tests/test_docs_samples.py):
 * no space at the end of a line, none around the code, sha256, the first 16 hex digits
 */
export function cellHash(lines: readonly string[]): string {
  const text = lines.join('\n').replace(/^\n+|\n+$/g, '')
  const normal = text.split('\n').map(line => line.trimEnd()).join('\n')
  return createHash('sha256').update(normal).digest('hex').slice(0, 16)
}

/** Move the headings of a Markdown text by `delta` levels (not above 6), the ones in code blocks left alone */
export function shiftHeadings(text: string, delta: number): string {
  if (delta === 0)
    return text
  let open: ReturnType<typeof fenceOf> = null
  return text.split('\n').map((line) => {
    const mark = fenceOf(line)
    if (open === null && mark) {
      open = mark
      return line
    }
    if (open !== null) {
      if (closesFence(line, open))
        open = null
      return line
    }
    const heading = headingOf(line)
    return heading ? `${'#'.repeat(Math.min(6, Math.max(1, heading.level + delta)))} ${heading.text}` : line
  }).join('\n')
}

/** The block that shows the recorded output of a cell: a `text` block titled Output, fenced with more backticks than the output has */
function outputBlock(output: string): string[] {
  const longest = Math.max(2, ...[...output.matchAll(/`+/g)].map(match => match[0].length))
  const fence = '`'.repeat(longest + 1)
  return ['', `${fence}text [Output]`, output, fence]
}

/** The line that closes the `<!-- tabs -->` block which starts at `lines[start]`, or -1; a mark inside a code block is code */
function tabsEnd(lines: readonly string[], start: number): number {
  let open: ReturnType<typeof fenceOf> = null
  for (let i = start + 1; i < lines.length; i++) {
    const line = lines[i]!
    const mark = fenceOf(line)
    if (open === null && mark)
      open = mark
    else if (open !== null && closesFence(line, open))
      open = null
    else if (open === null && line.trim() === '<!-- /tabs -->')
      return i
  }
  return -1
}

interface Variant {
  label: string
  name: string
  lines: string[]
  /** Whether it holds a code block, without which it shows nothing to take */
  code: boolean
}

/**
 * The variants of a `<!-- tabs -->` block: each starts with a line that is its label and holds paragraphs and code blocks (plain or
 * `{code-cell}`), at least one of them. Anything else is a problem, which fails the strict build: a heading would be an anchor that is
 * hidden with its tab, and a note or a list mark inside would not nest.
 */
function variantsOf(lines: readonly string[], ctx: Context): Variant[] {
  const { problems } = ctx
  const where = `${ctx.opts.file}: <!-- tabs -->`
  const variants: Variant[] = []
  let current: Variant | null = null
  for (let i = 0; i < lines.length;) {
    const line = lines[i]!
    const label = TAB_LABEL.exec(line.trimEnd())
    if (label) {
      const name = TAB_LABELS[label[1]!]
      if (!name)
        problems.push(`${where}: **${label[1]}** is no label, which are ${Object.keys(TAB_LABELS).join(', ')}`)
      else if (variants.some(variant => variant.name === name))
        problems.push(`${where}: ${label[1]} stands twice`)
      current = { label: label[1]!, name: name ?? '', lines: [], code: false }
      variants.push(current)
      i++
      continue
    }
    const trimmed = line.trim()
    // a label, or a heading, that a space or a line under it keeps from being read as what it was meant as
    const underlined = /^(?:=+|-+)$/.test(trimmed) && lines[i - 1]?.trim()
    if (TAB_LABEL.test(trimmed) || headingOf(trimmed) || underlined) {
      if (trimmed !== line.trimEnd() || underlined)
        problems.push(`${where}: "${trimmed}" cannot stand in a variant: a label starts its line, and a heading is not allowed`)
    }
    if (line.trim() && !current) {
      problems.push(`${where}: the block starts with a label, not with "${line.trim()}"`)
      current = { label: '', name: '', lines: [], code: false }
    }
    if (fenceOf(line)) {
      const { block, next } = readBlock(lines as string[], i)
      if (block.name && block.name !== 'code-cell')
        problems.push(`${where}: {${block.name}} cannot stand in a variant`)
      if (!block.name && fenceOf(block.raw[0]!)!.char === ':')
        problems.push(`${where}: a note cannot stand in a variant`)
      else if (current)
        current.code = true
      current?.lines.push(...lines.slice(i, next))
      i = next
      continue
    }
    if (headingOf(line) || MARK.test(line) || alertOf(line) !== null || line.startsWith('<'))
      problems.push(`${where}: "${line.trim()}" cannot stand in a variant`)
    current?.lines.push(line)
    i++
  }
  if (variants.length < 2)
    problems.push(`${where}: a block has two variants or more`)
  for (const variant of variants) {
    if (!variant.code)
      problems.push(`${where}: ${variant.label || 'the text before the first label'} has no code block`)
  }
  return variants
}

/** A block of variants: the app's tabs (`DocsTabs.vue`, MDC, which nests by the number of colons), or one after the other for the `.md` */
function tabs(lines: readonly string[], ctx: Context, level: number): string[] {
  const variants = variantsOf(lines, ctx)
  const outer = ctx.region ? ':::' : '::'
  const inner = `${outer}:`
  const out: string[] = []
  if (ctx.target === 'mdc')
    out.push(`${outer}docs-tabs{tabs="${variants.map(variant => variant.name).join(' ')}" block="${++ctx.tabBlocks}"}`)
  variants.forEach((variant, at) => {
    if (at && ctx.target === 'gfm')
      out.push('')
    if (ctx.target === 'mdc')
      out.push(`${inner}docs-tab{name="${variant.name}"}`)
    const body = convertLines(variant.lines.join('\n').replace(/^\n+|\n+$/g, ''), ctx, level)
    out.push(`**${variant.label}**`, '', ...body)
    if (ctx.target === 'mdc')
      out.push(inner)
  })
  if (ctx.target === 'mdc')
    out.push(outer)
  return out
}

/** Convert the lines of a text; `level` is the level of the heading the text stands under, which the headings of what it includes are put below */
function convertLines(text: string, ctx: Context, startLevel: number): string[] {
  const { opts, target, problems } = ctx
  const lines = text.split('\n')
  const out: string[] = []
  let level = startLevel
  // the lines of a paragraph are converted together: the label of a link may run over the end of a line
  let paragraph: string[] = []
  const flush = () => {
    if (paragraph.length)
      out.push(...inline(paragraph.join('\n'), ctx).split('\n'))
    paragraph = []
  }
  for (let i = 0; i < lines.length;) {
    const line = lines[i]!
    const label = /^\(([\w.-]+)\)=\s*$/.exec(line)
    if (label) {
      // kept as a line of its own that `convertMyst` takes out again, so that it is known where in the body it stood
      flush()
      out.push(`${LABEL_MARK}${label[1]}`)
      i++
      continue
    }
    // a part of a page between two comments (GH-5030, GH-5029), which GitHub and the `.md` do not show: in the app the variants of an
    // example are tabs, and any other part is a block of its own, which `main.css` sets off
    const mark = MARK.exec(line.trimEnd())
    if (mark) {
      flush()
      const [, closing, name] = mark as unknown as [string, string | undefined, string]
      if (name === 'tabs') {
        const end = closing ? -1 : tabsEnd(lines, i)
        if (end < 0) {
          problems.push(`${opts.file}: <!-- ${closing ?? ''}tabs --> does not alternate with its other mark`)
          i++
          continue
        }
        out.push(...tabs(lines.slice(i + 1, end), ctx, level))
        i = end + 1
        continue
      }
      // one that is not closed would take the rest of the page into its block, and the search would lose those sections
      if (closing ? ctx.region !== name : ctx.region !== null) {
        problems.push(`${opts.file}: <!-- ${closing ?? ''}${name} --> does not alternate with its other mark`)
        i++
        continue
      }
      ctx.region = closing ? null : name
      if (target === 'mdc')
        out.push(closing ? '::' : `::div{.docs-${name}}`)
      i++
      continue
    }
    const live = LIVE_MARK.exec(line.trimEnd())
    if (live) {
      flush()
      const opens = live[1]
      if (opens ? ctx.region !== null : ctx.region !== 'live-estimate') {
        problems.push(`${opts.file}: <!-- ${opens ? '' : '/'}live-estimate --> does not alternate with its other mark`)
        i++
        continue
      }
      ctx.region = opens ? 'live-estimate' : null
      // the app's component draws the table of the recorded answer itself: what stands between the marks is left out of the app's page
      if (target === 'mdc' && opens) {
        const end = lines.findIndex((other, at) => at > i && other.trimEnd() === '<!-- /live-estimate -->')
        if (end >= 0) {
          out.push(`::docs-live-estimate{mode="${opens}"}`, '::')
          ctx.region = null
          i = end + 1
          continue
        }
      }
      i++
      continue
    }
    if (/^<!--\s*\/?live-estimate\b/.test(line))
      problems.push(`${opts.file}: "${line.trim()}" is no mark: it is <!-- live-estimate interpolation -->, <!-- live-estimate summary --> or <!-- /live-estimate -->`)
    // (compared without its spaces; a mark as it is meant to be is read above)
    if (NEAR_MARK.test(line.replace(/\s/g, '')))
      problems.push(`${opts.file}: "${line.trim()}" is no mark: a mark starts its line and has a space inside each end`)
    const alert = alertOf(line)
    if (alert !== null) {
      flush()
      if (ctx.region)
        problems.push(`${opts.file}: a note cannot stand in <!-- ${ctx.region} -->`)
      // a GitHub alert, as the README writes them: the lines of the quote that follow are its text
      const quoted: string[] = []
      i++
      while (i < lines.length && lines[i]!.startsWith('>')) {
        quoted.push(lines[i]!.slice(1).replace(/^ /, ''))
        i++
      }
      out.push(callout(alert in CALLOUTS ? alert : 'note', convertLines(quoted.join('\n'), ctx, level).join('\n'), target))
      continue
    }
    if (fenceOf(line)) {
      flush()
      const { block, next, indent } = readBlock(lines, i)
      i = next
      if (!block.name) {
        // a plain code block (or a plain `:::`): kept as it is, nothing in it is converted
        const mark = fenceOf(block.raw[0]!)!
        if (mark.char === ':')
          out.push(callout(mark.info || 'note', convertLines(block.content.join('\n'), ctx, level).join('\n'), target))
        else
          out.push(...block.raw)
        continue
      }
      const name = block.name
      if (name === 'toctree') {
        const entries: string[] = []
        for (const entry of block.content) {
          if (entry.trim() && !entry.trim().startsWith(':'))
            entries.push(entry.trim())
        }
        ctx.toctree.push(...entries)
        ctx.toctrees.push({ caption: captionOf(block.options), section: sectionOf(block.options), entries })
        continue
      }
      if (name in ADMONITIONS) {
        if (ctx.region)
          problems.push(`${opts.file}: a note cannot stand in <!-- ${ctx.region} -->`)
        out.push(callout(name, convertLines(block.content.join('\n'), ctx, level).join('\n'), target))
        continue
      }
      if (name === 'code-cell') {
        const index = ctx.cells++
        const language = block.argument === 'bash' ? 'bash' : 'python'
        out.push(`\`\`\`${language}`, ...block.content, '```')
        const output = opts.cellOutput?.(opts.file, index, cellHash(block.content))
        if (output)
          out.push(...outputBlock(output))
        for (const image of opts.cellImages?.(opts.file, index, cellHash(block.content)) ?? [])
          out.push('', `![Chart ${image.name}, drawn by the code above](${image.src})`)
        continue
      }
      if (name === 'include') {
        const path = block.argument
        const raw = opts.include?.(resolvePath(opts.file, path))
        if (raw === undefined) {
          problems.push(`${opts.file}: {include} ${path} cannot be read`)
          continue
        }
        let body = included(raw, block, opts.file, problems)
        if (opts.includeSections)
          body = firstSections(body, opts.includeSections)
        // the text is read as part of this page: its links are relative to it (`:relative-docs:` has made the README's so)
        out.push(...convertLines(body, ctx, level))
        continue
      }
      if (GENERATED.has(name)) {
        const made = opts.generated?.(name, block.argument)
        if (made === undefined) {
          problems.push(`${opts.file}: {${name}}${block.argument ? ` ${block.argument}` : ''} has no generated page`)
          out.push(callout('note', `This is generated at build time from \`${name}${block.argument ? ` ${block.argument}` : ''}\` and is not there.`, target))
        }
        else {
          // the reference of an object has its own headings from level 2: they go below the heading the directive stands under
          const text = name === 'autodoc2-object' ? shiftHeadings(made, Math.max(0, level - 1)) : made
          out.push(...convertLines(text.replace(/\n+$/, ''), ctx, level))
        }
        continue
      }
      problems.push(`${opts.file}: unknown directive {${name}}`)
      out.push(`${indent}<!-- {${name}} is not converted -->`)
      continue
    }
    const heading = headingOf(line)
    if (heading)
      level = heading.level
    if (line.trim() === '') {
      flush()
      out.push(line)
    }
    else {
      paragraph.push(line)
    }
    i++
  }
  flush()
  return out
}

export function convertMyst(source: string, opts: ConvertOptions): ConvertResult {
  const ctx: Context = { opts, target: opts.target ?? 'mdc', problems: [], toctree: [], toctrees: [], cells: 0, region: null, tabBlocks: 0 }
  // the front matter is MyST-NB's (`file_format: mystnb`, the kernel): nothing the app reads
  const text = source.replace(/\r\n/g, '\n').replace(/^---\n[\s\S]*?\n---\n/, '')
  const marked = convertLines(text, ctx, 0).join('\n').trim().split('\n')
  if (ctx.region)
    ctx.problems.push(`${ctx.opts.file}: <!-- ${ctx.region} --> is not closed`)
  // the title is the heading the page starts with, which the page then does not repeat
  let title = ''
  const heading = headingOf(marked[0] ?? '')
  const titled = heading?.level === 1
  if (titled)
    title = heading.text
  // where the labels stood, in headings of the body (the title is no heading of it), and the lines that marked them out again
  const labels: { name: string, before: number }[] = []
  const lines: string[] = []
  marked.forEach((line, at) => {
    if (line.startsWith(LABEL_MARK))
      labels.push({ name: line.slice(LABEL_MARK.length), before: headingsBefore(marked, at) - (titled ? 1 : 0) })
    else if (!(titled && at === 0))
      lines.push(line)
  })
  const body = lines.join('\n').trim()
  // the description is the page's first paragraph, from before its first section: a page that starts with a table has none
  const intro = body.split('\n')
  const firstSection = intro.findIndex(line => line.startsWith('## '))
  return { title, description: describe(firstSection < 0 ? intro : intro.slice(0, firstSection)), body: `${body}\n`, toctree: ctx.toctree, toctrees: ctx.toctrees, problems: ctx.problems, labels }
}
