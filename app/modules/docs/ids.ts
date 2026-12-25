// The ids of the headings of a page, as the page gives them, and the ids Sphinx gave the same headings (GH-3419).
//
// A link to `#heading` is only as good as the id the page renders. MDC makes it from the text of the heading with github-slugger, then
// folds runs of `-` into one, strips the dashes at the ends and puts `_` before a leading digit (`@nuxtjs/mdc` `compileHast`); the text
// is the rendered one (`__init__` is emphasis, a code span is its text). An id predicted by another rule is not what the page has: 309
// of 3,760 differed. So the ids are read from MDC's own parser, which is what renders the pages, and a link is checked against them.
//
// Sphinx's ids (docutils `make_id` of the title, `usage/migrating.html#migrating-from-0-139-0`) are what the links out there name, and
// they are not the page's (`#migrating-from-0139-0`; `10_minutes` is `#minutes` there and `#_10_minutes` here). Each that differs is an
// alias the page follows to the heading (`aliases` of the page), so that a deep link to the old address still lands.

import { parseMarkdown } from '@nuxtjs/mdc/runtime'
import rehypeDocs from './rehype.mjs'

export interface PageHeading {
  /** The id the page gives the heading */
  id: string
  /** The text of the heading as rendered, which the ids come from */
  text: string
  depth: number
}

/** A node of the parsed page, as MDC's parser gives it */
export interface Node {
  type: string
  tag?: string
  value?: string
  props?: Record<string, unknown>
  children?: Node[]
}

function textOf(node: Node): string {
  if (node.type === 'text')
    return node.value ?? ''
  return (node.children ?? []).map(textOf).join('')
}

/** A Markdown text as the parser that renders the pages reads it: parsed once, for the ids of the headings and the sections of the search */
export async function parseBody(markdown: string): Promise<Node> {
  const { body } = await parseMarkdown(markdown, { highlight: false, rehype: { plugins: { docs: { instance: rehypeDocs } } } })
  return body as unknown as Node
}

/** The headings of a Markdown text with the ids MDC renders them with, in order (the ids of a repeated heading are numbered, as the page does) */
export async function headingsOf(markdown: string): Promise<PageHeading[]> {
  return headingsIn(await parseBody(markdown))
}

/** The headings of a parsed page */
export function headingsIn(body: Node): PageHeading[] {
  const found: PageHeading[] = []
  const walk = (node: Node) => {
    const depth = node.type === 'element' && node.tag ? /^h([1-6])$/.exec(node.tag)?.[1] : undefined
    if (depth)
      found.push({ id: String(node.props?.id ?? ''), text: textOf(node), depth: Number(depth) })
    for (const child of node.children ?? [])
      walk(child)
  }
  walk(body)
  return found
}

/** What docutils turns the letters it cannot put into an id into (`docutils.nodes`: the digraphs, then the single letters) */
const DIGRAPHS: Record<string, string> = { ß: 'sz', æ: 'ae', œ: 'oe', ĳ: 'ij', þ: 'th' }
const SINGLES: Record<string, string> = { ø: 'o', đ: 'd', ð: 'd', ħ: 'h', ı: 'i', ĸ: 'k', ł: 'l', ŋ: 'n', ŧ: 't' }

/** The id Sphinx gives a section of this title: docutils' `make_id` (lower case, the letters above spelt out, accents dropped, runs of anything else a `-`, no digit or dash first, no dash last) */
export function sphinxId(title: string): string {
  const lower = title.toLowerCase()
  let spelt = ''
  for (const letter of lower)
    spelt += DIGRAPHS[letter] ?? SINGLES[letter] ?? letter
  const ascii = spelt.normalize('NFKD').replace(/\P{ASCII}/gu, '')
  const dashed = ascii.split(/\s+/).filter(Boolean).join(' ').replace(/[^a-z0-9]+/g, '-')
  return dashed.replace(/^[-0-9]+/, '').replace(/-+$/, '')
}

/**
 * The ids Sphinx had for the headings of a page that the page does not have, by the Sphinx id: each (the first of a repeated one)
 * to the id of the heading. `terms` are the names of the glossary, which Sphinx gave an id of their own (`term-<name>`).
 */
export function aliasesOf(headings: readonly PageHeading[], terms?: ReadonlySet<string>): Record<string, string> {
  const own = new Set(headings.map(heading => heading.id))
  const aliases: Record<string, string> = {}
  for (const heading of headings) {
    const candidates = [sphinxId(heading.text)]
    if (terms?.has(heading.text))
      candidates.push(`term-${heading.text}`)
    for (const alias of candidates) {
      if (alias && !own.has(alias) && !(alias in aliases))
        aliases[alias] = heading.id
    }
  }
  return aliases
}
