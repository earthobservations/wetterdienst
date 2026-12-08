import { defineCollection, defineContentConfig, z } from '@nuxt/content'
import { DOCS_CONTENT_DIR } from './modules/docs/paths'

// The one collection of the documentation (GH-3419): the pages that `modules/docs` converted from `../docs`.
// `source` is the file of the repository the page comes from, for "Edit on GitHub"; `tocDepth` the deepest heading the
// table of contents of a page lists (a reference of hundreds of entries lists the modules only).
export default defineContentConfig({
  collections: {
    docs: defineCollection({
      type: 'page',
      source: { cwd: DOCS_CONTENT_DIR, include: '**', prefix: '/docs' },
      schema: z.object({
        source: z.string(),
        tocDepth: z.number().optional(),
        // the title of the document, told from every other page's by the pages above it (`<title>`, GH-4667)
        seoTitle: z.string().optional(),
        // the description of the document: the first paragraph, or the text before the first heading, cut to a line or two
        seoDescription: z.string().optional(),
        // the id the page gives its own title, which a link to `#<title>` names
        titleId: z.string().optional(),
        // the ids Sphinx gave the page's headings that the page does not have, to the id of the heading: a deep link to the old address is followed
        aliases: z.record(z.string(), z.string()).optional(),
      }),
    }),
  },
})
