import { fileURLToPath } from 'node:url'

// Where the prototype reads and writes (GH-3419).
const here = (path: string) => fileURLToPath(new URL(path, import.meta.url)).replace(/\/$/, '')

/** The Markdown of the existing documentation: not copied, read where it is */
export const DOCS_SOURCE_DIR = here('../../docs/')
/** What the Python generators wrote (the API reference and the parameter glossary) */
export const DOCS_GENERATED_DIR = here('./generated/')
/** The converted pages: what Nuxt Content reads and what `/docs/<page>.md` serves (build output, not committed) */
export const DOCS_CONTENT_DIR = here('../.docs-proto/content/')
