// The pages of the documentation as the server's head and sitemap know them (GH-4667): the build of the documentation
// (`modules/docs/build.ts`) writes one entry for each page into `docs-pages.json`, a server asset beside `llms.txt`, and
// the server reads it (`server/utils/seoDocs.ts`). One list, the one the build made, so the sitemap, the head of a page
// and the breadcrumbs cannot name a page that is not there or leave one out.

/** The file of the build the entries are in, among the server's assets of `LLMS_ASSET` */
export const DOCS_PAGES_FILE = 'docs-pages.json'

/** What a page of the documentation tells a crawler */
export interface SeoDocsPage {
  /** The route: `/docs` for the home of the documentation, `/docs/usage/python-api` for a page */
  route: string
  /** The page's own title (its first heading, the toctree entry's where the navigation names it otherwise): what a breadcrumb shows */
  title: string
  /** The title the document has, which is told from every other page's (`AEMET / Observation / daily`), before the app's name */
  seoTitle: string
  /** The first paragraph of the page, cut to the line or two a result shows */
  description: string
  /** The route of the page above this one in the navigation, none for a page the groups of the sidebar list first */
  parent?: string
  /**
   * The day the page's Markdown (and the files it includes) was last committed, `YYYY-MM-DD`; absent where the build had no
   * history of them, or the page holds what the code generated (`modules/docs/dates.ts`)
   */
  lastmod?: string
}

/** The longest description a page gets: the line or two of a result, as the descriptions of the app's own pages are held to */
export const DOCS_DESCRIPTION_LIMIT = 200

/**
 * A text cut to a length at the end of a word, with an ellipsis where it was cut.
 *
 * @param text The text, any white space in it as one space
 * @param limit The most characters the result has
 * @returns The text, or its first words and `…`
 */
export function cutAtWord(text: string, limit: number = DOCS_DESCRIPTION_LIMIT): string {
  const flat = text.replace(/\s+/g, ' ').trim()
  if (flat.length <= limit)
    return flat
  const head = flat.slice(0, limit - 1)
  const space = head.lastIndexOf(' ')
  return `${(space > limit / 2 ? head.slice(0, space) : head).replace(/[\s,;:.\-–]+$/, '')}…`
}

/** The entries of what `docs-pages.json` holds that are entries: a damaged file is no list of pages */
export function docsPagesOf(value: unknown): SeoDocsPage[] {
  if (!Array.isArray(value))
    return []
  return value.filter((entry): entry is SeoDocsPage => entry !== null && typeof entry === 'object'
    && typeof entry.route === 'string' && /^\/docs(?:\/[\w.\-/]*)?$/.test(entry.route)
    && typeof entry.title === 'string' && typeof entry.seoTitle === 'string' && typeof entry.description === 'string'
    && (entry.parent === undefined || typeof entry.parent === 'string')
    && (entry.lastmod === undefined || (typeof entry.lastmod === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(entry.lastmod))))
}
