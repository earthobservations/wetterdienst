// MyST to the Markdown the app renders (GH-3419). The pages under `docs/` stay as they are, so Read the Docs and the app
// can build from the same source while both run; this turns what only Sphinx reads into what Nuxt Content (MDC) and a
// plain reader of the `.md` understand. Pure: what it reads from elsewhere (the generated pages, the files an
// `{include}` names, the labels of the whole tree) is handed to it, so that a test can hold it.
//
// What it converts, with the counts of the whole of `docs/` (GH-3419 design note):
//   {toctree}            64   removed; the entries are the order of the navigation
//   {term}`name`       2249   a link to the parameter's entry of the glossary page
//   {code-cell}          62   a `python` block (the outputs of an executed cell are spliced in by the build, not here)
//   {autodoc2-object}    51   the generated API page of the object
//   {note}, {warning}    10   a callout (`::note`, `::warning`; a blockquote in the `.md`)
//   {include}             3   the file's text (README from a marker, LICENSE, CHANGELOG)
//   {parameter-glossary} and the four other directives of docs/_ext: the generated Markdown of the same name
//   {ref}                 2   a link to the heading that follows the `(label)=` line
//   [text](page.md#a)        a link to the page's route, or to the repository where the file is outside `docs/`

import { closesFence, fenceOf } from './lines'
import { headingIds } from './slug'

export type Target = 'mdc' | 'gfm'

export interface ConvertOptions {
  /** The path of the page below `docs/`, `usage/restapi.md` */
  file: string
  /** The Markdown a generated directive stands for (`parameter-glossary`, `autodoc2-object` with its argument), or undefined for one that has none */
  generated?: (name: string, argument: string) => string | undefined
  /** The text of a file an `{include}` names, by its path below `docs/` (`../CHANGELOG.md`, which is outside it) */
  include?: (path: string) => string | undefined
  /** How much of an included file to keep: the first N sections that start with `## ` (the changelog is 650 KB) */
  includeSections?: number
  /** The route of a page below `docs/`, or undefined for a page that is not served (yet) */
  routeOf: (file: string) => string | undefined
  /** The anchors of the headings of a page below `docs/`, for the link check; undefined where the page is not known */
  anchorsOf?: (file: string) => string[] | undefined
  /** The names the glossary page has an entry for, so that a `{term}` of a name it has not is a problem (as Sphinx's unresolved reference is) */
  terms?: ReadonlySet<string>
  /** The target of a `(label)=` name: the page below `docs/` and the id of the heading that follows */
  labels?: ReadonlyMap<string, { file: string, anchor: string }>
  /** What the output is for: MDC for the renderer, GFM for the `.md` of the page, which any reader of Markdown understands */
  target?: Target
}

export interface ConvertResult {
  title: string
  description: string
  body: string
  /** The entries of the `{toctree}` blocks, as written */
  toctree: string[]
  /** What could not be converted or does not resolve: an unknown directive, a link to a page or an anchor that is not there */
  problems: string[]
}

const REPOSITORY = 'https://github.com/earthobservations/wetterdienst/blob/main/'

const ADMONITIONS: Record<string, string> = { note: 'Note', warning: 'Warning', tip: 'Tip', important: 'Important', caution: 'Caution', attention: 'Warning', hint: 'Tip', danger: 'Warning', seealso: 'See also' }

const GENERATED = new Set(['parameter-glossary', 'aggregation-definitions', 'timestamp-position-definitions', 'mosmix-elements', 'provider-licenses', 'autodoc2-object'])

interface Block {
  /** `{name}` of the directive, or '' for a plain fence */
  name: string
  argument: string
  options: string[]
  content: string[]
  /** The lines of the fence as written, for a plain one */
  raw: string[]
}

/** Split `a/b/../c` the way a path is: the path below `docs/`, or one that leaves it (`../README.md`) with its leading `..` */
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
  // a `..` that was kept leads out of `docs/`; further `..` follow it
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
  const label = ADMONITIONS[kind] ?? 'Note'
  if (target === 'gfm') {
    const quoted = text.split('\n').map(line => (line ? `> ${line}` : '>'))
    return [`> **${label}**`, '>', ...quoted].join('\n')
  }
  return `::${kind === 'attention' || kind === 'danger' ? 'warning' : kind === 'seealso' ? 'note' : kind in ADMONITIONS ? kind : 'note'}\n${text}\n::`
}

/** The first `n` sections (`## `) of a Markdown text, with what comes before the first */
function firstSections(text: string, n: number): string {
  const lines = text.split('\n')
  let seen = 0
  const out: string[] = []
  let fence = false
  for (const line of lines) {
    const mark = fenceOf(line)
    if (mark && mark.char !== ':')
      fence = !fence
    if (!fence && line.startsWith('## ')) {
      seen++
      if (seen > n)
        break
    }
    out.push(line)
  }
  return out.join('\n')
}

/** The text of a file from a marker (`:start-after:`) or a line (`:start-line:`, counted from 0 as MyST does) on */
function included(text: string, block: Block): string {
  const after = option(block, 'start-after')
  if (after) {
    const at = text.indexOf(after)
    if (at >= 0)
      text = text.slice(at + after.length)
  }
  const startLine = option(block, 'start-line')
  if (startLine)
    text = text.split('\n').slice(Number(startLine)).join('\n')
  return text.replace(/^\n+/, '')
}

/** Inline conversions of one line outside code: roles, links. Code spans are left alone. */
function inline(line: string, opts: ConvertOptions, problems: string[]): string {
  const parts = line.split(/((?:`+[^`]+`+|`{2,})(?!`))/)
  // a role is a code span that is preceded by its name, `{term}` + `name`: the split has the name at the end of the text before
  const out: string[] = []
  for (let i = 0; i < parts.length; i++) {
    let text = parts[i]!
    const isCode = i % 2 === 1
    if (isCode) {
      const before = out[out.length - 1] ?? ''
      const role = /\{(term|ref|doc|ids)\}$/.exec(before)
      if (role) {
        out[out.length - 1] = before.slice(0, role.index)
        out.push(roleLink(role[1]!, text.replace(/^`+|`+$/g, ''), opts, problems))
        continue
      }
      out.push(text)
      continue
    }
    text = text.replace(/(!?)\[([^\]]*)\]\(([^)\s]+)((?:\s+"[^"]*")?)\)/g, (whole, bang: string, label: string, href: string, title: string) => {
      if (bang)
        return whole
      return `[${label}](${link(href, opts, problems)}${title})`
    })
    out.push(text)
  }
  return out.join('')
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
  return `\`${text}\``
}

/** Where a page that is not served by the app is: the Read the Docs page, in the prototype */
function pageUrl(file: string, anchor?: string): string {
  const html = file.replace(/\.md$/, '.html')
  return `https://wetterdienst.readthedocs.io/en/latest/${html}${anchor ? `#${anchor}` : ''}`
}

function link(href: string, opts: ConvertOptions, problems: string[]): string {
  if (/^(?:[a-z][a-z0-9+.-]*:|\/\/)/i.test(href))
    return href
  const [path = '', anchor] = href.split('#') as [string, string | undefined]
  if (path === '') {
    const own = opts.anchorsOf?.(opts.file)
    if (anchor && own && !own.includes(anchor))
      problems.push(`${opts.file}: #${anchor} is no heading of the page`)
    return href
  }
  const resolved = resolvePath(opts.file, path)
  if (leavesDocs(resolved)) {
    // the repository's files: README.md, CHANGELOG.md, src/, tests/
    const repoPath = resolved.replace(/^(\.\.\/)+/, '')
    return `${REPOSITORY}${repoPath}${anchor ? `#${anchor}` : ''}`
  }
  if (!resolved.endsWith('.md'))
    return href
  const known = opts.anchorsOf?.(resolved)
  if (opts.anchorsOf && known === undefined)
    problems.push(`${opts.file}: ${href} names a page that is not there`)
  else if (anchor && known && !known.includes(anchor))
    problems.push(`${opts.file}: ${href} names a heading that is not there`)
  const route = opts.routeOf(resolved)
  return route ? `${route}${anchor ? `#${anchor}` : ''}` : pageUrl(resolved, anchor)
}

/** The first paragraph of a page as plain text, for a description */
function describe(lines: string[]): string {
  const paragraph: string[] = []
  let fence = false
  for (const line of lines) {
    if (fenceOf(line))
      fence = !fence
    if (fence || /^\s*(?:[#|><\-*{]|!\[|\d+\.)/.test(line)) {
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
  const text = paragraph.join(' ').replace(/\[([^\]]*)\]\([^)]*\)/g, '$1').replace(/[`*_]/g, '')
  return text.length > 200 ? `${text.slice(0, text.lastIndexOf(' ', 197))}...` : text
}

export function convertMyst(source: string, opts: ConvertOptions): ConvertResult {
  const target = opts.target ?? 'mdc'
  const problems: string[] = []
  const toctree: string[] = []
  let text = source.replace(/\r\n/g, '\n')
  // the front matter is MyST-NB's (`file_format: mystnb`, the kernel): nothing the app reads
  text = text.replace(/^---\n[\s\S]*?\n---\n/, '')
  const lines = text.split('\n')
  const out: string[] = []
  const labelTarget = /^\([\w.-]+\)=\s*$/

  for (let i = 0; i < lines.length;) {
    const line = lines[i]!
    if (labelTarget.test(line)) {
      i++
      continue
    }
    if (fenceOf(line)) {
      const { block, next, indent } = readBlock(lines, i)
      i = next
      if (!block.name) {
        // a plain code block (or a plain `:::`): kept as it is, nothing in it is converted
        const mark = fenceOf(block.raw[0]!)!
        if (mark.char === ':') {
          const kind = mark.info || 'note'
          out.push(callout(kind, convertMyst(block.content.join('\n'), { ...opts, target }).body, target))
        }
        else {
          out.push(...block.raw)
        }
        continue
      }
      const name = block.name
      if (name === 'toctree') {
        for (const entry of block.content) {
          if (entry.trim() && !entry.trim().startsWith(':'))
            toctree.push(entry.trim())
        }
        continue
      }
      if (name in ADMONITIONS) {
        out.push(callout(name, convertMyst(block.content.join('\n'), { ...opts, target }).body, target))
        continue
      }
      if (name === 'code-cell') {
        const body = block.content
        out.push('```python', ...body, '```')
        continue
      }
      if (name === 'include') {
        const path = block.argument
        const raw = opts.include?.(resolvePath(opts.file, path))
        if (raw === undefined) {
          problems.push(`${opts.file}: {include} ${path} cannot be read`)
          continue
        }
        let body = included(raw, block)
        if (opts.includeSections)
          body = firstSections(body, opts.includeSections)
        // the included file's own links are relative to the file that was included, `:relative-docs:` aside: they were written for the page
        // that includes them, so they are read from this page
        const inner = convertMyst(body, { ...opts, target })
        out.push(inner.body)
        problems.push(...inner.problems)
        continue
      }
      if (GENERATED.has(name)) {
        const made = opts.generated?.(name, block.argument)
        if (made === undefined) {
          problems.push(`${opts.file}: {${name}} has no generated page`)
          out.push(callout('note', `This page is generated at build time from \`${name}${block.argument ? ` ${block.argument}` : ''}\`; the prototype does not have it.`, target))
        }
        else {
          out.push(made.replace(/\n+$/, ''))
        }
        continue
      }
      problems.push(`${opts.file}: unknown directive {${name}}`)
      out.push(`${indent}<!-- {${name}} is not converted -->`)
      continue
    }
    out.push(inline(line, opts, problems))
    i++
  }

  let body = out.join('\n').replace(/\n{3,}/g, '\n\n').trim()
  let title = ''
  const h1 = /^# (.+)$/m.exec(body)
  if (h1) {
    title = h1[1]!.trim()
    body = body.replace(h1[0], '').trim()
  }
  // the description is the page's first paragraph, from before its first section: a page that starts with a table has none
  const intro = body.split('\n')
  const firstSection = intro.findIndex(line => line.startsWith('## '))
  return { title, description: describe(firstSection < 0 ? intro : intro.slice(0, firstSection)), body: `${body}\n`, toctree, problems }
}

/** The anchors of every heading of a page, for the link check */
export function anchorsOf(markdown: string): string[] {
  return headingIds(markdown)
}
