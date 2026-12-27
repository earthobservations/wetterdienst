// What the search of the header finds of the documentation (GH-3419): the entries of its index (`modules/docs/search.ts` writes it, one entry for each
// page and one for each `##` and `###` section, the changelog's `###` within their `##`), ranked. Pure, so that a test can hold it; imports the search's own matching only.

import type { Hit, SearchIndex } from './search-index'
import { rankOfHits } from './palette'
import { matchesQuery, searchIndex } from './search-index'

/** The kind of the entry of a page and of a section */
export const DOCS_PAGE_KIND = 'docs-page'
export const DOCS_SECTION_KIND = 'docs'

/** Where the index is published (a file of the server, `modules/docs`) */
export const DOCS_SEARCH_URL = '/docs-search.json'

/**
 * What a match in a page's title counts above the same match in a section's heading. The matching weighs a term in a title 6 to 10 and one in the text 1 to 3,
 * so a heading beats a text without help; the bonus makes the page whose title holds the word come before a section whose heading merely starts with it,
 * and the page whose title is the word before the section whose heading is, and still lets a heading that is the word beat a title that only holds it.
 */
const PAGE_BONUS = 3

/** What a hit counts for in the order of the documentation: its score, a page's with `PAGE_BONUS` */
function boosted(hit: Pick<Hit, 'kind' | 'score'>): number {
  return hit.score + (hit.kind === DOCS_PAGE_KIND ? PAGE_BONUS : 0)
}

/** The rank of the documentation's group: of the score its first hit is ordered by (`rankDocs`), as the hit that Enter takes is, and not of the unboosted one (`rankOfHits` caps at 1) */
export function rankOfDocs(hits: readonly Hit[], words: number): number {
  return rankOfHits(hits.map(hit => ({ score: boosted(hit) })), words)
}

/** The hits in the order the documentation is shown in: by score, a page's counting `PAGE_BONUS` more, those that score alike in the order given */
export function rankDocs(hits: readonly Hit[]): Hit[] {
  return hits
    .map((hit, order) => ({ hit, order, score: boosted(hit) }))
    .sort((a, b) => b.score - a.score || a.order - b.order)
    .map(entry => entry.hit)
}

const SUFFIXES = ['ation', 'ating', 'ated', 'ate', 'izing', 'ized', 'ize', 'ing', 'ed', 'es', 's']

/**
 * The stem of an English word, to find the other forms of it: `interpolate` and `interpolation` are `interpol`, `summarize` is `summar`, `statistics` is
 * `statistic`. Only a suffix of the list, and only where five letters stay (`values` is `value`, never `valu`), so that a short word is left as it is; null for no stem.
 */
export function stemOf(word: string): string | null {
  for (const suffix of SUFFIXES) {
    if (word.endsWith(suffix) && word.length - suffix.length >= 5)
      return word.slice(0, -suffix.length)
  }
  return null
}

/**
 * Whether a hit is a version of the changelog that the query does not ask for: one whose title and page's title do not hold every word of it. Its
 * text is all that changed, so it holds the words of many a query.
 */
function isAside(hit: Hit, query: string): boolean {
  return hit.to.startsWith('/docs/changelog#') && !matchesQuery(query, [hit.title, hit.context])
}

/**
 * The pages and sections of the documentation that answer a query, best first. The versions of the changelog that it does not ask for come after
 * all else, however well they match: they push no page down. None of them scores more than the last hit before them, so that the group is ranked
 * by what stands first in it (`rankOfDocs`).
 */
export function searchDocs(index: SearchIndex, query: string): Hit[] {
  const hits = searchIndex(index, query, stemOf)
  const ranked = rankDocs(hits.filter(hit => !isAside(hit, query)))
  const last = ranked.at(-1)
  const aside = rankDocs(hits.filter(hit => isAside(hit, query)))
  return [...ranked, ...aside.map(hit => last ? { ...hit, score: Math.min(hit.score, last.score) } : hit)]
}

/** Whether a value is an index the search can read: a file that is not one (the app's shell answers a missing file with a 200) is no index */
export function isSearchIndex(value: unknown): value is SearchIndex {
  const index = value as Partial<SearchIndex> | null
  return !!index && Array.isArray(index.docs) && Array.isArray(index.terms) && Array.isArray(index.postings)
}

let held: Promise<SearchIndex | null> | null = null

/**
 * The index of the documentation, loaded once for the visit: the file is 260 kB compressed and 1 MB parsed, and the search is opened again and again. What
 * `load` gives is the index or null where it is none (it fails, or the shell answers); null is not kept, so the next opening asks again.
 */
export function docsIndex(load: () => Promise<unknown>): Promise<SearchIndex | null> {
  if (held)
    return held
  const promise: Promise<SearchIndex | null> = load()
    .then(value => isSearchIndex(value) ? value : null, () => null)
    .then((index) => {
      if (index === null && held === promise)
        held = null
      return index
    })
  held = promise
  return promise
}

/** Forgets the index that was loaded (a test's, and a deploy's that is told of): the next opening loads it again */
export function forgetDocsIndex(): void {
  held = null
}
