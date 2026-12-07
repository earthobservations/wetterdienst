import { existsSync } from 'node:fs'
import { join } from 'node:path'
import process from 'node:process'
import { defineNuxtModule } from 'nuxt/kit'
import { buildDocs } from './build'
import { docsPaths } from './paths'

// The documentation (GH-3419): converts `../docs` into `.docs-build/` when Nuxt starts (a change to a page needs a restart of the
// development server) and serves what is not a page of the app:
//   /docs/<page>.md                the page as plain Markdown (a server asset, `server/middleware/docs-markdown.ts`)
//   /llms.txt, /llms-full.txt      the index of the pages, and all of them in one file (public files)
//   /_docs/search.json             the index of the sections of the pages, which the search of the header loads when it opens
//   /_doc-assets/<image>          `docs/assets`, the images the pages show
// A production build holds all of them as files, the public ones pre-compressed (`nitro.compressPublicAssets`); no database is asked
// for any of them. The build reports what does not resolve (a link, an anchor, a `{term}`, a generated page that is not there); with
// `WD_DOCS_STRICT=1`, which `docs.yml` sets, that fails it. What is generated is read from `.docs-generated/` (`uv run poe docs:generate`);
// without it (a local `pnpm dev` that did not run it) the pages that need it say so; the image's build always has it (`docker/app.Dockerfile`).
export default defineNuxtModule({
  meta: { name: 'docs' },
  setup(_options, nuxt) {
    const { pages, problems, stats } = buildDocs({ root: nuxt.options.rootDir })
    for (const problem of problems)
      console.warn(`[docs] ${problem}`)
    console.warn(`[docs] ${stats.pages} pages converted, ${problems.length} problems${stats.generated ? '' : ', no generated pages (uv run poe docs:generate)'}`)
    if (process.env.WD_DOCS_STRICT === '1' && problems.length)
      throw new Error(`[docs] ${problems.length} problems and WD_DOCS_STRICT=1: ${problems.slice(0, 5).join('; ')}`)
    if (!pages.length)
      throw new Error('[docs] no page was built')

    const paths = docsPaths(nuxt.options.rootDir)
    nuxt.hook('nitro:config', (nitro) => {
      nitro.serverAssets ||= []
      nitro.serverAssets.push({ baseName: 'docs-md', dir: join(paths.work, 'md') })
      nitro.publicAssets ||= []
      nitro.publicAssets.push(
        { dir: join(paths.work, 'llms'), baseURL: '/', maxAge: 60 * 60 },
        { dir: join(paths.work, 'search'), baseURL: '/_docs', maxAge: 60 * 60 },
      )
      const assets = join(paths.work, 'assets')
      if (existsSync(assets))
        nitro.publicAssets.push({ dir: assets, baseURL: '/_doc-assets', maxAge: 60 * 60 })
    })
  },
})
