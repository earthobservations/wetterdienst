import { join, resolve } from 'node:path'
import process from 'node:process'
import { fileURLToPath } from 'node:url'

// Where the build of the documentation reads and writes (GH-3419).

/** The app's folder (the root of the Nuxt project): this file is `modules/docs/paths.ts` of it */
export const APP_ROOT = fileURLToPath(new URL('../../', import.meta.url)).replace(/\/$/, '')

export interface DocsPaths {
  /** The Markdown of the documentation, which is read where it is (`docs/` of the repository); `WD_DOCS_DIR` */
  source: string
  /** What `uv run poe docs:generate` wrote (the API reference, the parameter glossary, the tables); git-ignored; `WD_DOCS_GENERATED` */
  generated: string
  /** The recorded outputs of the code cells; `WD_DOCS_OUTPUTS` */
  outputs: string
  /** The dates a workflow wrote down for a build without git (`scripts/docs-dates.mjs`, GH-4667), `.docs-dates.json` at the root of the repository; `WD_DOCS_DATES` */
  dates: string
  /** What the build writes, which Nuxt Content, the server and the search read: not committed */
  work: string
}

export function docsPaths(root: string = APP_ROOT, env: Record<string, string | undefined> = process.env): DocsPaths {
  const generated = env.WD_DOCS_GENERATED ? resolve(env.WD_DOCS_GENERATED) : resolve(root, '../.docs-generated')
  return {
    source: env.WD_DOCS_DIR ? resolve(env.WD_DOCS_DIR) : resolve(root, '../docs'),
    generated,
    outputs: env.WD_DOCS_OUTPUTS ? resolve(env.WD_DOCS_OUTPUTS) : join(generated, 'outputs.json'),
    dates: env.WD_DOCS_DATES ? resolve(env.WD_DOCS_DATES) : resolve(root, '../.docs-dates.json'),
    work: join(root, '.docs-build'),
  }
}

/** The converted pages: what Nuxt Content indexes (`content.config.ts`) */
export const DOCS_CONTENT_DIR = join(APP_ROOT, '.docs-build', 'content')
