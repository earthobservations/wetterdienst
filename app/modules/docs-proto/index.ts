import { join } from 'node:path'
import { defineNuxtModule } from 'nuxt/kit'
import { buildDocs } from '../../docs-proto/build'

// The documentation prototype (GH-3419): converts `../docs` into `.docs-proto/` when Nuxt starts (a change to a page
// needs a restart of the development server) and serves what is not a page of the app:
//   /docs/<page>.md                the page as plain Markdown (a server asset, `server/middleware/docs-markdown.ts`)
//   /llms.txt, /llms-full.txt      the index of the pages, and all of them in one file (public files)
//   /_docs/search.json             the index of the sections of the pages, which the search of the header loads when it is opened
// A production build holds all of them as files, the public ones pre-compressed (`nitro.compressPublicAssets`); no
// database is asked for any of them. Remove this folder, `docs-proto/`, `content.config.ts`, `server/middleware/docs-markdown.ts`
// and the page `app/pages/docs/` to remove the prototype.
export default defineNuxtModule({
  meta: { name: 'docs-proto' },
  setup(_options, nuxt) {
    const { problems, pages } = buildDocs(nuxt.options.rootDir)
    for (const problem of problems)
      console.warn(`[docs-proto] ${problem}`)
    console.warn(`[docs-proto] ${pages.length} pages converted, ${problems.length} problems`)
    const out = join(nuxt.options.rootDir, '.docs-proto')
    nuxt.hook('nitro:config', (nitro) => {
      nitro.serverAssets ||= []
      nitro.serverAssets.push({ baseName: 'docs-md', dir: join(out, 'md') })
      nitro.publicAssets ||= []
      nitro.publicAssets.push(
        { dir: join(out, 'llms'), baseURL: '/', maxAge: 60 * 60 },
        { dir: join(out, 'search'), baseURL: '/_docs', maxAge: 60 * 60 },
      )
    })
  },
})
