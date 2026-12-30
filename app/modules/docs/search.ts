// The index of the sections of the documentation, for the search of the header (GH-3419): one entry for each page and one for each of its
// `##` and `###` headings (the changelog's `###` are part of the entry of their `##`), in the form the app's own search holds its pages in (`app/utils/search-index.ts`: terms and postings, the
// documents with what is shown and none of the text), written as `/docs-search.json` and loaded by the search when it first opens.
//
// The sections are read from the page as the page is rendered: the MDC the build wrote is parsed by the parser that renders it, so a heading's
// id is the one the page gives it and a result leads to a heading that is there (the build checks it).

import type { SearchDoc, SearchIndex } from '../../app/utils/search-index'
import type { Node } from './ids'
import { DOCS_PAGE_KIND, DOCS_SECTION_KIND } from '../../app/utils/docs-search'
import { buildIndex, excerpt } from '../../app/utils/search-index'

/** How much of the text of a section is searched: the first paragraphs say what a section is about */
const TEXT_LIMIT = 600

/** An issue or pull request as the changelog (and now and then a page) cites it: searched wherever it stands, also past `TEXT_LIMIT` */
const ISSUE = /\bGH-\d+\b/g

/** Where the index is published, a file of the server like the navigation: `DOCS_SEARCH_URL` of the app */
export const SEARCH_FILE = 'docs-search.json'

export interface DocsSection {
  /** The id the page gives the heading */
  id: string
  depth: 2 | 3
  heading: string
  /** The words under the heading up to the next one, to `TEXT_LIMIT` characters, and the issues cited after them */
  text: string
}

const BLOCKS = /^(?:p|li|td|th|tr|pre|div|blockquote|h[1-6]|ul|ol|table)$/

function textOf(node: Node): string {
  if (node.type === 'text')
    return node.value ?? ''
  // the parser makes one break of the two paragraphs of a list item
  if (node.type === 'element' && node.tag === 'br')
    return ' '
  const text = (node.children ?? []).map(textOf).join('')
  // a block is a word apart from the next one (a cell of a table, a list item, a paragraph); inline elements run into the text around them
  return node.type === 'element' && BLOCKS.test(node.tag ?? '') ? ` ${text} ` : text
}

function flat(text: string): string {
  return text.replace(/\s+/g, ' ').trim()
}

/**
 * The blocks of a page in order, those of the parts it lays out (`::div`) and of its folds and their titles among them: a heading in one starts a
 * section like any other. With `folds`, a `####` in a fold is where a section that was folded away has its heading (GH-5029), one of the third
 * level here
 */
function blocks(nodes: readonly Node[], folds: boolean, inFold = false): Node[] {
  return nodes.flatMap((node) => {
    if (node.type === 'element' && (node.tag === 'div' || node.tag === 'details' || node.tag === 'summary'))
      return blocks(node.children ?? [], folds, inFold || node.tag === 'details')
    return folds && inFold && node.type === 'element' && node.tag === 'h4' ? [{ ...node, tag: 'h3' }] : [node]
  })
}

/** The text before the first heading of a parsed page, and its `##` and `###` sections, as the page is rendered; with `folds`, the folded ones too */
export function sectionsIn(body: Node, folds = false): { lead: string, sections: DocsSection[] } {
  // the words of a section, cut to `TEXT_LIMIT`, and those of its variants of an example, which are all searched: the same request in each
  // way is short, and the later ways would be cut off
  const lead = { words: '', variants: '', issues: new Set<string>() }
  const found: (Omit<DocsSection, 'text'> & typeof lead)[] = []
  for (const node of blocks(body.children ?? [], folds)) {
    const depth = node.type === 'element' ? /^h([23])$/.exec(node.tag ?? '')?.[1] : undefined
    if (depth) {
      found.push({ id: String(node.props?.id ?? ''), depth: Number(depth) as 2 | 3, heading: flat(textOf(node)), words: '', variants: '', issues: new Set() })
      continue
    }
    const text = flat(textOf(node))
    if (!text)
      continue
    const into = found.at(-1) ?? lead
    for (const issue of text.match(ISSUE) ?? [])
      into.issues.add(issue)
    if (node.tag === 'docs-tabs')
      into.variants = `${into.variants} ${text}`.trim()
    else if (into.words.length < TEXT_LIMIT)
      into.words = `${into.words} ${text}`.trim()
  }
  const textFor = ({ words, variants, issues }: typeof lead) => {
    const kept = `${words.slice(0, TEXT_LIMIT)} ${variants}`.trim()
    const named = new Set(kept.match(ISSUE))
    return [kept, ...[...issues].filter(issue => !named.has(issue))].join(' ').trim()
  }
  return { lead: textFor(lead), sections: found.map(({ words, variants, issues, ...section }) => ({ ...section, text: textFor({ words, variants, issues }) })) }
}

export interface IndexedPage {
  route: string
  /** The title the search shows: the page's, with the pages above it where the title alone is not told from another's (`qualifiedTitles`) */
  title: string
  description: string
  lead: string
  sections: readonly DocsSection[]
}

/** The words of the last part of a route, which a reader types for a page whose title says it otherwise: `station_ids` for "Find a station by WMO, WIGOS or ICAO id" */
function routeWords(name: string): string {
  return name.replace(/[_-]+/g, ' ')
}

/** The changelog's page, whose `###` headings (`Added`, `Changed`, `Fixed`, ...) say nothing on their own and are no results */
const CHANGELOG_ROUTE = '/docs/changelog'

/**
 * The sections with each `###` folded into the `##` above it: its words are searched under that one, its heading too, and its link goes to the
 * `##`. `shown` is the words alone, of which the excerpt the result shows is made: the headings are searched only.
 */
function folded(sections: readonly DocsSection[]): (DocsSection & { shown: string })[] {
  const groups: { section: DocsSection, under: DocsSection[] }[] = []
  for (const section of sections) {
    const group = groups.at(-1)
    if (section.depth === 3 && group?.section.depth === 2)
      group.under.push(section)
    else
      groups.push({ section, under: [] })
  }
  return groups.map(({ section, under }) => {
    const shown = [section.text, ...under.map(sub => sub.text)].filter(Boolean).join(' ')
    const headings = new Set(under.map(sub => sub.heading))
    return { ...section, shown, text: [shown, ...headings].filter(Boolean).join(' ') }
  })
}

/** The documents the search is built from: a page, then its sections in order, page after page */
export function searchDocs(pages: readonly IndexedPage[]): SearchDoc[] {
  const docs: SearchDoc[] = []
  for (const page of pages) {
    docs.push({
      kind: DOCS_PAGE_KIND,
      title: page.title,
      alias: routeWords(page.route.split('/').pop()!),
      summary: excerpt(page.description || page.lead),
      text: page.lead,
      to: page.route,
    })
    const sections: readonly (DocsSection & { shown?: string })[] = page.route === CHANGELOG_ROUTE ? folded(page.sections) : page.sections
    for (const section of sections) {
      docs.push({
        kind: DOCS_SECTION_KIND,
        title: section.heading,
        context: page.title,
        // the page's title is where the section is, not what it is about: a word of it finds the page, not each of its sections
        contextAsText: true,
        summary: excerpt(section.shown ?? section.text),
        text: section.text,
        to: `${page.route}#${section.id}`,
      })
    }
  }
  return docs
}

export function searchIndexOf(pages: readonly IndexedPage[]): SearchIndex {
  return buildIndex(searchDocs(pages))
}

/**
 * The title each page is shown by in the search and in `llms.txt`: its own where no other page is titled so, else the titles of the pages above
 * it in the navigation (nearest last) added until it is told from every other (25 pages are titled `hourly`: `AEMET / Observation / hourly`).
 * `parents` is the route of each page to the route of the page above it. A page that has none and stands in a part of the documentation (`sections`, the part
 * of each such page) has the part before its title where it is needed: `Radar` of the Web app is `Web app / Radar` where the Data's page of the DWD radar is `DWD / Radar`.
 */
export function qualifiedTitles(pages: ReadonlyArray<{ route: string, title: string }>, parents: ReadonlyMap<string, string>, sections: ReadonlyMap<string, string> = new Map()): Map<string, string> {
  const own = new Map(pages.map(page => [page.route, page.title]))
  // the titles from the top of the navigation down to the page
  const chains = new Map<string, string[]>()
  for (const page of pages) {
    const chain = [page.title]
    const seen = new Set([page.route])
    for (let route = parents.get(page.route); route && own.has(route) && !seen.has(route); route = parents.get(route)) {
      seen.add(route)
      chain.unshift(own.get(route)!)
    }
    const section = sections.get(page.route)
    if (section && !parents.has(page.route) && section !== page.title)
      chain.unshift(section)
    chains.set(page.route, chain)
  }
  const depth = new Map(pages.map(page => [page.route, 0]))
  const label = (route: string) => chains.get(route)!.slice(-1 - depth.get(route)!).join(' / ')
  // `Daily data` alone does not say whose: a provider's page of that shape is always told by the pages above it (GH-5029)
  for (const page of pages) {
    if (page.route.startsWith('/docs/data/provider/') && page.title.endsWith(' data'))
      depth.set(page.route, Math.min(2, chains.get(page.route)!.length - 1))
  }
  for (let again = true; again;) {
    again = false
    const count = new Map<string, number>()
    for (const page of pages)
      count.set(label(page.route), (count.get(label(page.route)) ?? 0) + 1)
    for (const page of pages) {
      if ((count.get(label(page.route)) ?? 0) > 1 && depth.get(page.route)! < chains.get(page.route)!.length - 1) {
        depth.set(page.route, depth.get(page.route)! + 1)
        again = true
      }
    }
  }
  return new Map(pages.map(page => [page.route, label(page.route)]))
}
