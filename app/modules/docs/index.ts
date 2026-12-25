import { existsSync } from 'node:fs'
import { join } from 'node:path'
import process from 'node:process'
import { addTemplate, defineNuxtModule } from 'nuxt/kit'
import { codeWordCss } from '../../app/utils/docs-code-words'
import { shellWordCss } from '../../app/utils/docs-shell-words'
import { LLMS_ASSET } from '../../shared/utils/docs-llms'
import { buildDocs } from './build'
import { docsPaths } from './paths'

// The documentation (GH-3419): converts `../docs` into `.docs-build/` when Nuxt starts (a change to a page needs a restart of the
// development server) and publishes what is not a page of the app, as files of the server:
//   /docs/<page>.md, /docs.md      the page as plain Markdown (`.docs-build/public`, from the root of the site: a base of `/docs` would have
//                                  the static handler answer 404 for every page of the app below it)
//   /_doc-assets/<image>           `docs/assets`, the images the pages show (not under `/_docs`: a base is matched as a prefix)
//   /docs-navigation.json, /docs-search.json   the sidebar's groups and the index of the sections the search of the header finds
//   /llms.txt, /llms-full.txt      made here, answered by two routes of the server (`server/routes/`), which read them from the server's assets (`docs-llms`) and put
//                                  the instance's own address in place of the stand-in the build writes
// A production build holds the files pre-compressed (`nitro.compressPublicAssets`); no database is asked for any of them. The build reports
// what does not resolve (a link, an anchor, a `{term}`, a generated page that is not there); with `WD_DOCS_STRICT=1`, which `docs.yml` and the
// image's build set, that fails it. What is generated is read from `.docs-generated/` (`uv run poe docs:generate`); without it (a local
// `pnpm dev` that did not run it) the pages that need it say so, and the image's build always has it (`docker/app.Dockerfile`).
export default defineNuxtModule({
  meta: { name: 'docs' },
  async setup(_options, nuxt) {
    const { pages, problems, stats } = await buildDocs({ root: nuxt.options.rootDir })
    for (const problem of problems)
      console.warn(`[docs] ${problem}`)
    console.warn(`[docs] ${stats.pages} pages converted, ${problems.length} problems${stats.generated ? '' : ', no generated pages (uv run poe docs:generate)'}`)
    if (process.env.WD_DOCS_STRICT === '1' && problems.length)
      throw new Error(`[docs] ${problems.length} problems and WD_DOCS_STRICT=1: ${problems.slice(0, 5).join('; ')}`)
    if (!pages.length)
      throw new Error('[docs] no page was built')

    // where a long word of inline code may break (GH-5054)
    nuxt.options.css.push(addTemplate({ filename: 'docs-code-words.css', getContents: codeWordCss, write: true }).dst)
    // and a word of a shell sample (GH-5104)
    nuxt.options.css.push(addTemplate({ filename: 'docs-shell-words.css', getContents: shellWordCss, write: true }).dst)

    const paths = docsPaths(nuxt.options.rootDir)
    nuxt.hook('nitro:config', (nitro) => {
      nitro.publicAssets ||= []
      nitro.publicAssets.push({ dir: join(paths.work, 'public'), baseURL: '/', maxAge: 60 * 60 })
      nitro.serverAssets ||= []
      nitro.serverAssets.push({ baseName: LLMS_ASSET, dir: join(paths.work, 'llms') })
      const assets = join(paths.work, 'assets')
      if (existsSync(assets))
        nitro.publicAssets.push({ dir: assets, baseURL: '/_doc-assets', maxAge: 60 * 60 })
    })
  },
})
