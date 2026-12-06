// The build step of the documentation prototype (GH-3419): reads the pages of `../docs` (and what the Python generators
// wrote to `./generated`), converts them (`convert.ts`) and writes
//   .docs-proto/content/   what Nuxt Content indexes (MDC, a numbered tree so that the navigation has the order of the toctrees)
//   .docs-proto/md/        the `.md` of each page, plain Markdown, served as `/docs/<page>.md`
//   .docs-proto/llms/      `llms.txt` and `llms-full.txt`
//   .docs-proto/search/    the sections of the pages, for the search of the header
// All of it is a build output (git-ignored); `modules/docs-proto` runs this when Nuxt starts.

import { existsSync, mkdirSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { buildIndex, excerpt } from '../app/utils/search-index'
import { anchorsOf, convertMyst } from './convert'
import { fenceOf, headingOf } from './lines'
import { DOCS_CONTENT_DIR, DOCS_GENERATED_DIR, DOCS_SOURCE_DIR } from './paths'
import { headingText, slug } from './slug'

/** A page of the prototype: its source below `docs/` and where it stands in the navigation */
export interface PageSpec {
  file: string
  /** The numbered path in the content tree, `1.usage/1.restapi.md`; the route is that without the numbers */
  tree: string
  /** The source of the page where it is no file of `docs/` (a page the generators write) */
  edit?: string
  /** How many sections of an included file to keep */
  includeSections?: number
  /** The deepest heading level the table of contents lists, where a page has too many entries for it (the glossary, the API reference) */
  tocDepth?: number
  /** The title, where the page has no heading of its own that says what it is */
  title?: string
  /** The one-line description, where the page's first paragraph is not one */
  description?: string
}

export const PAGES: PageSpec[] = [
  { file: 'usage/restapi.md', tree: '1.usage/1.restapi.md', description: 'The endpoints of the REST API, the metadata and the options they share, the errors, and examples for every route.' },
  { file: 'data/parameters.md', tree: '2.data/1.parameters.md', tocDepth: 2, description: 'The canonical parameter names every provider is mapped onto, with the unit type, the aggregation and whether a parameter can be interpolated: the glossary is generated from the code.' },
  { file: 'data/provider/dwd/observation/daily.md', tree: '2.data/2.provider/1.dwd/1.observation/1.daily.md', title: 'DWD observation: daily', description: 'The parameters of the daily station observations of the German Weather Service: datasets, original names, units and constraints.' },
  { file: 'library/core.md', tree: '3.library/1.core.md', tocDepth: 2, description: 'The reference of the library: interpolation, station search, the request, values and result models, export, charts, settings and options.' },
  { file: 'changelog.md', tree: '4.changelog.md', includeSections: 4, title: 'Changelog' },
]

/** The titles of the directories of the tree, which `.navigation.yml` carries */
const DIRECTORY_TITLES: Record<string, string> = {
  usage: 'Use',
  data: 'Data',
  provider: 'Providers',
  dwd: 'DWD',
  observation: 'Observation',
  library: 'Reference',
}

const SITE = 'https://wetterdienst.eobs.org'
const REPOSITORY = 'https://github.com/earthobservations/wetterdienst'

export interface BuiltPage {
  file: string
  route: string
  title: string
  description: string
  body: string
  problems: string[]
}

export function routeOfTree(tree: string): string {
  const parts = tree.replace(/\.md$/, '').split('/').map(part => part.replace(/^\d+\./, ''))
  if (parts[parts.length - 1] === 'index')
    parts.pop()
  return `/docs/${parts.join('/')}`
}

function walk(dir: string): string[] {
  const found: string[] = []
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    if (entry.name.startsWith('_') || entry.name === 'assets')
      continue
    const path = join(dir, entry.name)
    if (entry.isDirectory())
      found.push(...walk(path))
    else if (entry.name.endsWith('.md'))
      found.push(path)
  }
  return found
}

/** The anchors of every page of `docs/` and the `(label)=` targets, for the link check */
function readTree(): { anchors: Map<string, string[]>, labels: Map<string, { file: string, anchor: string }> } {
  const anchors = new Map<string, string[]>()
  const labels = new Map<string, { file: string, anchor: string }>()
  for (const path of walk(DOCS_SOURCE_DIR)) {
    const file = path.slice(DOCS_SOURCE_DIR.length + 1)
    const text = readFileSync(path, 'utf8')
    const ids = anchorsOf(text)
    anchors.set(file, ids)
    const lines = text.split('\n')
    lines.forEach((line, index) => {
      const label = /^\(([\w.-]+)\)=\s*$/.exec(line)
      if (!label)
        return
      const offset = lines.slice(index + 1).findIndex(l => /^#{1,6}\s/.test(l))
      if (offset >= 0) {
        // the heading that follows the label is the last of the text up to it
        const all = anchorsOf(lines.slice(0, index + 1 + offset + 1).join('\n'))
        labels.set(label[1]!, { file, anchor: all[all.length - 1]! })
      }
    })
  }
  return { anchors, labels }
}

function generatedFile(name: string, argument: string): string | undefined {
  const file = name === 'autodoc2-object'
    ? join(DOCS_GENERATED_DIR, 'api', `${argument}.md`)
    : join(DOCS_GENERATED_DIR, `${name}.md`)
  return existsSync(file) ? readFileSync(file, 'utf8') : undefined
}

function frontmatter(fields: Record<string, string>, tocDepth?: number): string {
  const lines = Object.entries(fields).map(([key, value]) => `${key}: ${JSON.stringify(value)}`)
  if (tocDepth)
    lines.push(`tocDepth: ${tocDepth}`)
  return `---\n${lines.join('\n')}\n---\n\n`
}

export interface BuildResult {
  pages: BuiltPage[]
  problems: string[]
}

export function buildDocs(root: string): BuildResult {
  const out = join(root, '.docs-proto')
  rmSync(out, { recursive: true, force: true })
  for (const dir of ['content', 'md', 'llms', 'search'])
    mkdirSync(join(out, dir), { recursive: true })

  const { anchors, labels } = readTree()
  const routes = new Map(PAGES.map(page => [page.file, routeOfTree(page.tree)]))
  const pages: BuiltPage[] = []
  const problems: string[] = []
  const glossary = generatedFile('parameter-glossary', '')
  const terms = glossary ? new Set([...glossary.matchAll(/^### (.+)$/gm)].map(match => match[1]!)) : undefined

  for (const spec of PAGES) {
    const source = readFileSync(join(DOCS_SOURCE_DIR, spec.file), 'utf8')
    const options = {
      file: spec.file,
      generated: generatedFile,
      include: (path: string) => {
        const file = join(DOCS_SOURCE_DIR, path)
        return existsSync(file) ? readFileSync(file, 'utf8') : undefined
      },
      includeSections: spec.includeSections,
      routeOf: (file: string) => routes.get(file),
      anchorsOf: (file: string) => anchors.get(file),
      labels,
      terms,
    }
    const mdc = convertMyst(source, { ...options, target: 'mdc' })
    const gfm = convertMyst(source, { ...options, target: 'gfm' })
    const route = routeOfTree(spec.tree)
    const title = spec.title ?? (mdc.title || spec.file)
    const description = spec.description ?? mdc.description
    problems.push(...mdc.problems)

    const path = join(out, 'content', spec.tree)
    mkdirSync(dirname(path), { recursive: true })
    writeFileSync(path, frontmatter({ title, description, source: spec.edit ?? `docs/${spec.file}` }, spec.tocDepth) + mdc.body)
    const mdPath = join(out, 'md', `${route.slice('/docs/'.length)}.md`)
    mkdirSync(dirname(mdPath), { recursive: true })
    writeFileSync(mdPath, `# ${title}\n\n${gfm.body}`)
    pages.push({ file: spec.file, route, title, description, body: gfm.body, problems: mdc.problems })
  }

  // the titles of the directories
  const done = new Set<string>()
  for (const spec of PAGES) {
    const parts = spec.tree.split('/').slice(0, -1)
    parts.forEach((_, index) => {
      const dir = parts.slice(0, index + 1).join('/')
      if (done.has(dir))
        return
      done.add(dir)
      const name = parts[index]!.replace(/^\d+\./, '')
      writeFileSync(join(out, 'content', dir, '.navigation.yml'), `title: ${DIRECTORY_TITLES[name] ?? name}\n`)
    })
  }

  writeFileSync(join(out, 'llms', 'llms.txt'), llmsIndex(pages))
  writeFileSync(join(out, 'llms', 'llms-full.txt'), llmsFull(pages))
  writeFileSync(join(out, 'search', 'search.json'), JSON.stringify(searchIndexOf(pages)))
  return { pages, problems }
}

/** `llms.txt`: the index of the pages with a line each (llmstxt.org) */
export function llmsIndex(pages: BuiltPage[]): string {
  const lines = [
    '# Wetterdienst',
    '',
    '> Wetterdienst gives unified access to weather, climate and hydrology data of national weather services (DWD, NOAA, ECCC and more) as a Python library, a command line, a REST API, an MCP server and a web app.',
    '',
    `Every page of the documentation is also served as Markdown: append \`.md\` to its address. \`${SITE}/llms-full.txt\` has all of them in one file.`,
    '',
    '## Documentation',
    '',
    ...pages.map(page => `- [${page.title}](${SITE}${page.route}.md)${page.description ? `: ${page.description}` : ''}`),
    '',
    '## Source',
    '',
    `- [Repository](${REPOSITORY})`,
    '',
  ]
  return lines.join('\n')
}

/** `llms-full.txt`: every page, one after the other, each under its address */
export function llmsFull(pages: BuiltPage[]): string {
  return `${pages.map(page => `<!-- ${SITE}${page.route}.md -->\n\n# ${page.title}\n\n${page.body}`).join('\n\n---\n\n')}`
}

export interface SearchSection {
  /** the page's route and the anchor of the section */
  to: string
  title: string
  /** the section's heading, the page's title for the first part */
  heading: string
  text: string
}

/** The sections of the pages at their `##` and `###` headings, for the search: what the reader can be led to */
export function searchSections(pages: BuiltPage[]): SearchSection[] {
  const sections: SearchSection[] = []
  for (const page of pages) {
    const seen = new Map<string, number>()
    let current: SearchSection = { to: page.route, title: page.title, heading: page.title, text: '' }
    sections.push(current)
    let fence = false
    for (const line of page.body.split('\n')) {
      const mark = fenceOf(line)
      if (mark && mark.char !== ':') {
        fence = !fence
        continue
      }
      const heading = fence ? null : headingOf(line)
      if (heading && heading.level >= 2 && heading.level <= 3) {
        const text = headingText(heading.text)
        const base = slug(text)
        const count = seen.get(base) ?? 0
        seen.set(base, count + 1)
        current = { to: `${page.route}#${count ? `${base}-${count}` : base}`, title: page.title, heading: text, text: '' }
        sections.push(current)
      }
      else if (current.text.length < 600) {
        current.text += `${line} `
      }
    }
  }
  return sections.map(section => ({ ...section, text: section.text.replace(/[`*|#>[\]]/g, '').replace(/\s+/g, ' ').trim().slice(0, 600) }))
}

/** The index of the sections, in the form the search of the app uses (`app/utils/search-index.ts`): terms and postings, no text */
export function searchIndexOf(pages: BuiltPage[]) {
  return buildIndex(searchSections(pages).map(section => ({
    kind: 'docs',
    title: section.heading,
    context: section.heading === section.title ? undefined : section.title,
    summary: excerpt(section.text),
    text: section.text,
    to: section.to,
  })))
}

/** The dir Nuxt Content reads, for the collection */
export const CONTENT_DIR = DOCS_CONTENT_DIR
