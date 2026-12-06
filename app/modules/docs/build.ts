// The build of the documentation (GH-3419): reads every page of `docs/` where it is, with what the generator wrote
// (`.docs-generated/`, from `uv run poe docs:generate`) and the recorded outputs of the code cells, converts them (`convert.ts`)
// in the order and the hierarchy of the toctrees (`tree.ts`), and writes, under `.docs-build/`:
//   content/        what Nuxt Content indexes: MDC, one file for each page, in the numbered tree
//   md/             the `.md` of each page, plain Markdown, served as `/docs/<page>.md` (`server/middleware/docs-markdown.ts`)
//   llms/           `llms.txt` and `llms-full.txt`
//   search/         the index of the sections of the pages, which the search of the header loads when it opens
//   assets/         the images of `docs/assets`, which the pages show (`/_doc-assets/<image>`)
// All of it is a build output (git-ignored). `modules/docs/index.ts` runs this when Nuxt starts; `tests/unit/docs-tree.test.ts`
// runs it over the real tree, which is the check of the links, the anchors, the `{term}` and `{ref}` of the pages.

import { cpSync, existsSync, mkdirSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { buildIndex, excerpt } from '../../app/utils/search-index'
import { DEFAULT_SITE_URL } from '../../shared/utils/seo'
import { anchorsOf, convertMyst } from './convert'
import { fenceOf, headingOf } from './lines'
import { outputLookup, readOutputs } from './outputs'
import { APP_ROOT, docsPaths } from './paths'
import { headingIds, headingText, slug } from './slug'
import { planTree } from './tree'

const REPOSITORY = 'https://github.com/earthobservations/wetterdienst'

export interface BuiltPage {
  file: string
  route: string
  title: string
  description: string
  /** The page as plain Markdown, without its title */
  body: string
  problems: string[]
}

export interface BuildResult {
  pages: BuiltPage[]
  problems: string[]
  stats: { pages: number, bytes: number, cellsShown: number, cellsStale: number, cellsFailed: number, generated: boolean }
}

export interface BuildOptions {
  /** The folder of the app, which has the build's output in `.docs-build/`; the default is this app's */
  root?: string
  env?: Record<string, string | undefined>
  /** How many sections of the pages that include a long file to keep (`changelog.md`); none by default */
  includeSections?: Record<string, number>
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

/** The `(label)=` targets of the pages, with the id of the heading each stands before */
function readLabels(sources: ReadonlyMap<string, string>): Map<string, { file: string, anchor: string }> {
  const labels = new Map<string, { file: string, anchor: string }>()
  for (const [file, text] of sources) {
    const lines = text.split('\n')
    lines.forEach((line, index) => {
      const label = /^\(([\w.-]+)\)=\s*$/.exec(line)
      if (!label)
        return
      const offset = lines.slice(index + 1).findIndex(next => headingOf(next) !== null)
      if (offset >= 0) {
        // the heading that follows the label is the last of the text up to it
        const all = anchorsOf(lines.slice(0, index + 1 + offset + 1).join('\n'))
        labels.set(label[1]!, { file, anchor: all[all.length - 1]! })
      }
    })
  }
  return labels
}

function frontmatter(fields: Record<string, string | number>): string {
  const lines = Object.entries(fields).map(([key, value]) => `${key}: ${JSON.stringify(value)}`)
  return `---\n${lines.join('\n')}\n---\n\n`
}

/** How many headings of a level a Markdown text has outside its code blocks */
function countHeadings(markdown: string, level: number): number {
  let count = 0
  let open: ReturnType<typeof fenceOf> = null
  for (const line of markdown.split('\n')) {
    const mark = fenceOf(line)
    if (open === null && mark) {
      open = mark
      continue
    }
    if (open !== null) {
      if (mark && mark.char === open.char && mark.length >= open.length && mark.info === '')
        open = null
      continue
    }
    if (headingOf(line)?.level === level)
      count++
  }
  return count
}

export function buildDocs(options: BuildOptions = {}): BuildResult {
  const root = options.root ?? APP_ROOT
  const paths = docsPaths(root, options.env)
  rmSync(paths.work, { recursive: true, force: true })
  for (const dir of ['content', 'md', 'llms', 'search'])
    mkdirSync(join(paths.work, dir), { recursive: true })
  const stats = { pages: 0, bytes: 0, cellsShown: 0, cellsStale: 0, cellsFailed: 0, generated: existsSync(paths.generated) }
  const problems: string[] = []

  if (!existsSync(paths.source)) {
    // an image of the app that has no `docs/` (the Docker build copies it): one page that says so, and no more
    const body = 'The documentation is not part of this build.\n'
    const page = { file: 'index.md', route: '/docs', title: 'Documentation', description: '', body, problems: [] }
    writeFileSync(join(paths.work, 'content', '000.index.md'), `${frontmatter({ title: page.title, description: '', source: 'docs/index.md' })}${body}`)
    writeFileSync(join(paths.work, 'md', 'index.md'), `# ${page.title}\n\n${body}`)
    writeFileSync(join(paths.work, 'llms', 'llms.txt'), llmsIndex([page]))
    writeFileSync(join(paths.work, 'llms', 'llms-full.txt'), llmsFull([page]))
    writeFileSync(join(paths.work, 'search', 'search.json'), JSON.stringify(searchIndexOf([page])))
    problems.push(`${paths.source} is not there: the build has no documentation`)
    return { pages: [page], problems, stats }
  }

  // the images the pages show, beside the files the server publishes (a folder outside the app is not served by the development server)
  if (existsSync(join(paths.source, 'assets')))
    cpSync(join(paths.source, 'assets'), join(paths.work, 'assets'), { recursive: true })

  const sources = new Map(walk(paths.source).map(path => [path.slice(paths.source.length + 1), readFileSync(path, 'utf8')]))
  const files = [...sources.keys()].sort()
  const labels = readLabels(sources)
  const glossary = join(paths.generated, 'parameter-glossary.md')
  const terms = existsSync(glossary) ? new Set([...readFileSync(glossary, 'utf8').matchAll(/^### (.+)$/gm)].map(match => match[1]!)) : undefined
  const { document, problem } = readOutputs(paths.outputs)
  if (problem)
    problems.push(problem)
  // the lookups of the first pass and of the `.md` are not counted: a cell is shown once, on its page
  const quiet = outputLookup(document)
  const counting = outputLookup(document)

  const generated = (name: string, argument: string): string | undefined => {
    const file = name === 'autodoc2-object' ? join(paths.generated, 'api', `${argument}.md`) : join(paths.generated, `${name}.md`)
    return existsSync(file) ? readFileSync(file, 'utf8') : undefined
  }
  const include = (path: string): string | undefined => {
    const file = join(paths.source, path)
    return existsSync(file) ? readFileSync(file, 'utf8') : undefined
  }
  const common = { generated, include, labels, terms, cellOutput: quiet }

  // the first pass converts every page to know what it holds: its toctrees (the order), and its headings, with those of what it includes
  // and generates (the anchors a link to the page can name)
  const first = new Map(files.map(file => [file, convertMyst(sources.get(file)!, {
    ...common,
    file,
    includeSections: options.includeSections?.[file],
    routeOf: page => `/docs/${page}`,
  })]))
  const plan = planTree(files, file => first.get(file)!.toctree)
  problems.push(...plan.problems)
  const routes = new Map(plan.pages.map(page => [page.file, page.route]))
  const anchors = new Map(files.map((file) => {
    const page = first.get(file)!
    return [file, headingIds(`# ${page.title || file}\n\n${page.body}`)] as const
  }))

  const pages: BuiltPage[] = []
  for (const entry of plan.pages) {
    const settings = { ...common, file: entry.file, includeSections: options.includeSections?.[entry.file], routeOf: (file: string) => routes.get(file), anchorsOf: (file: string) => anchors.get(file) }
    const mdc = convertMyst(sources.get(entry.file)!, { ...settings, cellOutput: counting, target: 'mdc' })
    const gfm = convertMyst(sources.get(entry.file)!, { ...settings, target: 'gfm' })
    const title = mdc.title || entry.file.replace(/\.md$/, '').split('/').pop()!
    const page: BuiltPage = { file: entry.file, route: entry.route, title, description: mdc.description, body: gfm.body, problems: mdc.problems }
    problems.push(...mdc.problems)

    const path = join(paths.work, 'content', entry.tree)
    mkdirSync(dirname(path), { recursive: true })
    // a page of hundreds of entries (the glossary, the API reference) lists its sections in its table of contents, not its entries
    const fields: Record<string, string | number> = { title, description: mdc.description, source: `docs/${entry.file}` }
    if (countHeadings(mdc.body, 3) > 30)
      fields.tocDepth = 2
    writeFileSync(path, frontmatter(fields) + mdc.body)
    const mdPath = join(paths.work, 'md', mdFileOfRoute(entry.route))
    mkdirSync(dirname(mdPath), { recursive: true })
    writeFileSync(mdPath, `# ${title}\n\n${gfm.body}`)
    pages.push(page)
    stats.bytes += mdc.body.length
  }
  stats.pages = pages.length
  stats.cellsShown = counting.stats.shown
  stats.cellsStale = counting.stats.stale
  stats.cellsFailed = counting.stats.failed

  writeFileSync(join(paths.work, 'llms', 'llms.txt'), llmsIndex(pages))
  writeFileSync(join(paths.work, 'llms', 'llms-full.txt'), llmsFull(pages))
  writeFileSync(join(paths.work, 'search', 'search.json'), JSON.stringify(searchIndexOf(pages)))
  return { pages, problems, stats }
}

/** The `.md` of a page, as a path below the folder the server reads them from: `/docs/usage/restapi` is `usage/restapi.md`, `/docs/usage` is `usage.md`, `/docs` is `index.md` */
export function mdFileOfRoute(route: string): string {
  return route === '/docs' ? 'index.md' : `${route.slice('/docs/'.length)}.md`
}

/** The title of each top-level section: the title of its `index.md`, else its name */
function sectionTitle(pages: readonly BuiltPage[], dir: string): string {
  return pages.find(page => page.file === `${dir}/index.md`)?.title ?? dir.replace(/^./, first => first.toUpperCase())
}

/** `llms.txt`: the index of the pages with a line each, under the sections of the documentation (llmstxt.org) */
export function llmsIndex(pages: readonly BuiltPage[], site: string = DEFAULT_SITE_URL): string {
  const groups = new Map<string, BuiltPage[]>()
  for (const page of pages) {
    const dir = page.file.includes('/') ? page.file.split('/')[0]! : ''
    groups.set(dir, [...groups.get(dir) ?? [], page])
  }
  const lines = [
    '# Wetterdienst',
    '',
    '> Wetterdienst gives unified access to weather, climate and hydrology data of national weather services (DWD, NOAA, ECCC and more) as a Python library, a command line, a REST API, an MCP server and a web app.',
    '',
    `Every page of the documentation is also served as Markdown: append \`.md\` to its address. \`${site}/llms-full.txt\` has all of them in one file.`,
    '',
  ]
  for (const [dir, group] of groups) {
    lines.push(`## ${dir ? sectionTitle(pages, dir) : 'Overview'}`, '')
    for (const page of group)
      lines.push(`- [${page.title}](${site}${page.route === '/docs' ? '/docs.md' : `${page.route}.md`})${page.description ? `: ${page.description}` : ''}`)
    lines.push('')
  }
  lines.push('## Source', '', `- [Repository](${REPOSITORY})`, '')
  return lines.join('\n')
}

/** `llms-full.txt`: every page, one after the other, each under its address */
export function llmsFull(pages: readonly BuiltPage[], site: string = DEFAULT_SITE_URL): string {
  return pages.map(page => `<!-- ${site}${page.route === '/docs' ? '/docs.md' : `${page.route}.md`} -->\n\n# ${page.title}\n\n${page.body}`).join('\n\n---\n\n')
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
export function searchSections(pages: readonly BuiltPage[]): SearchSection[] {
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
export function searchIndexOf(pages: readonly BuiltPage[]) {
  return buildIndex(searchSections(pages).map(section => ({
    kind: 'docs',
    title: section.heading,
    context: section.heading === section.title ? undefined : section.title,
    summary: excerpt(section.text),
    text: section.text,
    to: section.to,
  })))
}
