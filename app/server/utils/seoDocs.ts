import type { SeoDocsPage } from '../../shared/utils/docs-pages'
import { Buffer } from 'node:buffer'
import { LLMS_ASSET } from '../../shared/utils/docs-llms'
import { DOCS_PAGES_FILE, docsPagesOf } from '../../shared/utils/docs-pages'

// The pages of the documentation, for the sitemap and for the head of each page (GH-4667): the list the build of the documentation wrote
// (`modules/docs/build.ts`, `docs-pages.json`), which `modules/docs` makes a server asset. It is a file of the build and does not change
// while the server runs, so it is read once and kept. A build without it (one that has no documentation) has no pages: the sitemap then
// has no entry for them, and their paths are told as the site, as any path that is no page of the index.

let held: Promise<readonly SeoDocsPage[]> | undefined

async function read(): Promise<readonly SeoDocsPage[]> {
  const item = await useStorage(`assets:${LLMS_ASSET}`).getItem<unknown>(DOCS_PAGES_FILE)
  if (item === null || item === undefined)
    return []
  // the storage parses a `.json` file it reads; a driver that hands the bytes or the text is read as JSON here
  const value = item instanceof Uint8Array ? JSON.parse(Buffer.from(item).toString('utf8')) : typeof item === 'string' ? JSON.parse(item) : item
  return docsPagesOf(value)
}

/** The pages of the documentation, none where the build has no list; a failed read is not kept, so the next request reads again */
export function loadDocsPages(): Promise<readonly SeoDocsPage[]> {
  if (held === undefined) {
    held = read().catch((error) => {
      held = undefined
      console.warn(`[seo] the list of the documentation's pages cannot be read: ${error instanceof Error ? error.message : String(error)}`)
      return []
    })
  }
  return held
}

/** Forgets the list (tests) */
export function resetDocsPages(): void {
  held = undefined
}
