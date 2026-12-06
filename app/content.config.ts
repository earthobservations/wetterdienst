import { defineCollection, defineContentConfig, z } from '@nuxt/content'
import { DOCS_CONTENT_DIR } from './docs-proto/paths'

// The prototype's one collection (GH-3419): the pages that `modules/docs-proto` converted from `../docs`.
// `source` is the file of the repository the page comes from, for "Edit on GitHub"; `tocDepth` the deepest heading the
// table of contents of a page lists (a reference of hundreds of entries lists the modules only).
export default defineContentConfig({
  collections: {
    docs: defineCollection({
      type: 'page',
      source: { cwd: DOCS_CONTENT_DIR, include: '**', prefix: '/docs' },
      schema: z.object({ source: z.string(), tocDepth: z.number().optional() }),
    }),
  },
})
