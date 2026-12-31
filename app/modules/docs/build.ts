// The build of the documentation (GH-3419): reads every page of `docs/` where it is, with what the generator wrote
// (`.docs-generated/`, from `uv run poe docs:generate`) and the recorded outputs of the code cells, converts them (`convert.ts`)
// in the order and the hierarchy of the toctrees (`tree.ts`), and writes, under `.docs-build/`:
//   content/        what Nuxt Content indexes: MDC, one file for each page, in the numbered tree
//   public/         what the server publishes as files: the `.md` of each page, plain Markdown, as `/docs/<page>.md` (`/docs.md` for the home),
//                   and the navigation, the groups of the sidebar from the toctrees' captions (`navigation.ts`), as `/docs-navigation.json`
//                   and the index of the sections for the search of the header, as `/docs-search.json` (`search.ts`)
//                   and the charts of the recorded outputs, as `/docs-outputs/<hash>.svg`
//   llms/           `llms.txt` and `llms-full.txt`, which the server answers at `/llms.txt` and `/llms-full.txt` (`server/routes/`), with the address of the
//                   instance in the place of the stand-in the build writes (`shared/utils/docs-llms.ts`), and `docs-pages.json`, the list of the
//                   pages for the sitemap and the head of each (`shared/utils/docs-pages.ts`, GH-4667)
// All of it is a build output (git-ignored). `modules/docs/index.ts` runs this when Nuxt starts; `tests/unit/docs-tree.test.ts`
// runs it over the real tree, which is the check of the links, the anchors, the `{term}` and `{ref}` of the pages.

import type { DocsNavGroup, DocsNavNode } from '../../app/utils/docs-navigation'
import type { SeoDocsPage } from '../../shared/utils/docs-pages'
import type { IndexedPage } from './search'
import { createHash } from 'node:crypto'
import { existsSync, mkdirSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { brotliCompressSync, constants, gzipSync } from 'node:zlib'
import { LLMS_SITE } from '../../shared/utils/docs-llms'
import { cutAtWord, DOCS_PAGES_FILE } from '../../shared/utils/docs-pages'
import { convertMyst } from './convert'
import { datesFromFile, fileDates, latestDay } from './dates.mjs'
import { aliasesOf, headingsIn, headingsOf, parseBody, sphinxId } from './ids'
import { fenceOf, headingOf } from './lines'
import { buildNavigation } from './navigation'
import { outputLookup, readOutputs } from './outputs'
import { APP_ROOT, docsPaths } from './paths'
import { qualifiedTitles, SEARCH_FILE, searchIndexOf, sectionsIn } from './search'
import { planTree } from './tree'

/** The navigation as a file the server publishes, below the root of the site */
export const NAVIGATION_FILE = 'docs-navigation.json'

const REPOSITORY = 'https://github.com/earthobservations/wetterdienst'

/**
 * The `metadata` and `parameters` headings of a data page whose tables are generated now (`{provider-dataset}`, GH-5029): the page's own
 * `metadata` leads to its datasets, and the ones of each dataset, numbered in page order, to the dataset
 */
export function metadataAnchors(source: string): Record<string, string> {
  const datasets = [...source.matchAll(/^```\{provider-dataset\} (\S+)$/gm)].map(match => match[1]!.split('/').pop()!)
  if (!datasets.length)
    return {}
  return Object.fromEntries([
    ['metadata', 'datasets'],
    ...datasets.map((name, index) => [`metadata-${index + 1}`, name]),
    ...datasets.map((name, index) => [index ? `parameters-${index}` : 'parameters', name]),
  ])
}

/**
 * The page of a resolution is titled in words (`Daily data`, GH-5029): the ids its title had as the resolution's name lead to the title
 */
export async function titleAnchors(file: string, title: string): Promise<string[]> {
  const name = /^data\/provider\/[^/]+\/[^/]+\/([0-9a-z_]+)\.md$/.exec(file)?.[1]
  if (!name || !title.endsWith(' data'))
    return []
  const ids = await Promise.all([name, name.replace('_', ' ')].map(async old => (await headingsOf(`# ${old}`))[0]!.id))
  // Sphinx's id of the name, which drops the number it begins with (`10_minutes` was `#minutes`)
  return [...new Set([...ids, sphinxId(name)])].filter(Boolean)
}

/**
 * The headings a page no longer has (GH-5029, GH-5215), to the id of the heading that says it now: an old link to one is followed there (the page's
 * `aliases`, as for the ids of Sphinx)
 */
export const REMOVED_ANCHORS: Readonly<Record<string, Readonly<Record<string, string>>>> = {
  // two headings in plain words (GH-5104)
  'usage/docker.md': { 'acquire-image': 'get-the-image', 'invoke': 'run-it' },
  // one heading for three datasets, now one for each (GH-5029)
  // and the numbered anchors of the two datasets after it, which count the dataset sections
  'data/provider/dwd/derived/monthly.md': {
    'cooling_degreehours': 'cooling_degreehours_13',
    'metadata-3': 'climate_correction_factor',
    'parameters-2': 'climate_correction_factor',
    'metadata-4': 'soil',
    'parameters-3': 'soil',
  },
  'index.md': {
    'two-ways-in': 'pick-how-you-want-to-work',
    'install-and-make-a-first-request': 'pick-how-you-want-to-work',
    'start-here': 'common-tasks',
    'do-something': 'common-tasks',
    'look-something-up': 'common-tasks',
    'run-it-yourself': 'common-tasks',
    'stay-current': 'common-tasks',
    'the-project': 'common-tasks',
  },
  'usage/quickstart.md': {
    'the-same-request-on-the-command-line': 'the-same-without-python',
    'the-same-request-from-the-rest-api': 'the-same-without-python',
    // the page became one task in steps (GH-4873)
    'your-first-request': '_1-find-the-station-of-a-city',
    'from-an-assistant-or-the-app': 'the-same-without-python',
    'if-something-fails': 'where-to-go-next',
  },
  // the long list gave way to a short page (GH-5215)
  'usage/migrating.md': {
    'installation': 'how-to-upgrade',
    'the-request': 'python-api',
    'the-results': 'python-api',
    'settings-and-options': 'environment-variables',
    'export-targets': 'full-guide',
    'the-statistic-in-the-name': 'parameters-renamed',
    'windows-gusts-and-other-quantities': 'parameters-renamed',
    'removed': 'parameters-renamed',
    'the-resolution': 'parameters-renamed',
    'values-units-and-timestamps': 'what-changes-without-an-error',
    'interpolation': 'values',
    'units-and-meaning': 'units',
    'quality-flags': 'values',
    'requests': 'rest-api',
    'answers-and-errors': 'rest-api',
    'verified': 'full-guide',
  },
}

export interface BuiltPage {
  file: string
  route: string
  title: string
  description: string
  /** The page as plain Markdown, without its title */
  body: string
  problems: string[]
  /** The ids the page gives its title and its headings (the ones MDC renders), which a link to the page is checked against */
  ids: string[]
  /** The ids Sphinx gave its headings that the page does not have, to the id of the heading each names */
  aliases: Record<string, string>
  /** The day of the last commit of the page's source and of the files it includes (`dates.mjs`); none where no date can be backed, or where the page holds text the code generates */
  lastmod?: string
  /** The title the document has: the page's, told from every other page's by the pages above it (`qualifiedTitles`), `Documentation` for the home */
  seoTitle?: string
  /** The description the document has: the page's first paragraph, else the text before its first heading, else its title, cut to a line or two */
  seoDescription?: string
}

export interface BuildResult {
  pages: BuiltPage[]
  /** The groups of the sidebar: the captions of the root's toctrees and the pages under them, as `/docs-navigation.json` has them */
  navigation: DocsNavGroup[]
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
    if (entry.name.startsWith('_'))
      continue
    const path = join(dir, entry.name)
    if (entry.isDirectory())
      found.push(...walk(path))
    else if (entry.name.endsWith('.md'))
      found.push(path)
  }
  return found
}

function frontmatter(fields: Record<string, unknown>): string {
  const lines = Object.entries(fields).map(([key, value]) => `${key}: ${JSON.stringify(value)}`)
  return `---\n${lines.join('\n')}\n---\n\n`
}

/** How many headings of a level a Markdown text has outside its code blocks */
function countHeadings(markdown: string, level: number): number {
  let count = 0
  let open: ReturnType<typeof fenceOf> = null
  for (const line of markdown.split('\n')) {
    const mark = fenceOf(line)
    // (colons are components of the app in the converted text, not code)
    if (open === null && mark && mark.char !== ':') {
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

export async function buildDocs(options: BuildOptions = {}): Promise<BuildResult> {
  const root = options.root ?? APP_ROOT
  const paths = docsPaths(root, options.env)
  rmSync(paths.work, { recursive: true, force: true })
  for (const dir of ['content', 'public/docs', 'llms'])
    mkdirSync(join(paths.work, dir), { recursive: true })
  const stats = { pages: 0, bytes: 0, cellsShown: 0, cellsStale: 0, cellsFailed: 0, generated: existsSync(paths.generated) }
  const problems: string[] = []

  if (!existsSync(paths.source)) {
    // an image of the app that has no `docs/` (the Docker build copies it): one page that says so, and no more
    const body = 'The documentation is not part of this build.\n'
    const page = { file: 'index.md', route: '/docs', title: 'Documentation', seoTitle: 'Documentation', seoDescription: 'Documentation of Wetterdienst.', description: '', body, problems: [], ids: [], aliases: {} }
    writeFileSync(join(paths.work, 'content', '000.index.md'), `${frontmatter({ title: page.title, description: '', source: 'docs/index.md' })}${body}`)
    writeFileSync(join(paths.work, 'public', 'docs.md'), `# ${page.title}\n\n${body}`)
    const navigation = [{ caption: page.title, children: [{ title: page.title, path: page.route }] }]
    writeFileSync(join(paths.work, 'llms', 'llms.txt'), llmsIndex([page], navigation))
    writeFileSync(join(paths.work, 'llms', 'llms-full.txt'), llmsFull([page]))
    writeFileSync(join(paths.work, 'llms', DOCS_PAGES_FILE), `${JSON.stringify(docsPageEntries([page], navigation))}\n`)
    writeFileSync(join(paths.work, 'public', SEARCH_FILE), JSON.stringify(searchIndexOf([{ route: page.route, title: page.title, description: '', lead: body.trim(), sections: [] }])))
    writeFileSync(join(paths.work, 'public', NAVIGATION_FILE), `${JSON.stringify(navigation)}\n`)
    problems.push(`${paths.source} is not there: the build has no documentation`)
    return { pages: [page], navigation, problems, stats }
  }

  const sources = new Map(walk(paths.source).map(path => [path.slice(paths.source.length + 1), readFileSync(path, 'utf8')]))
  const files = [...sources.keys()].sort()
  const glossary = join(paths.generated, 'parameter-glossary.md')
  const terms = existsSync(glossary) ? new Set([...readFileSync(glossary, 'utf8').matchAll(/^### (.+)$/gm)].map(match => match[1]!)) : undefined
  // a recording that cannot be read costs the pages their outputs and not the build: a release goes on without them (GH-5178)
  const { document, problem } = readOutputs(paths.outputs)
  if (problem)
    console.warn(`[docs] no outputs of the code cells: ${problem}`)
  // the lookups of the first pass and of the `.md` are not counted: a cell is shown once, on its page
  const quiet = outputLookup(document)
  const counting = outputLookup(document)

  // a chart of a cell is a file of the site, named by what it holds
  const cellImages = (file: string, index: number, hash: string) => quiet.images(file, index, hash).map(({ name, svg }) => {
    const served = `docs-outputs/${createHash('sha256').update(svg).digest('hex').slice(0, 16)}.svg`
    mkdirSync(join(paths.work, 'public', 'docs-outputs'), { recursive: true })
    writeFileSync(join(paths.work, 'public', served), svg)
    return { name, src: `/${served}` }
  })

  const generated = (name: string, argument: string): string | undefined => {
    const file = name === 'autodoc2-object'
      ? join(paths.generated, 'api', `${argument}.md`)
      : name.startsWith('provider-') && name !== 'provider-licenses'
        ? join(paths.generated, 'provider', `${name}--${argument.replaceAll('/', '--')}.md`)
        : join(paths.generated, `${name}.md`)
    return existsSync(file) ? readFileSync(file, 'utf8') : undefined
  }
  const include = (path: string): string | undefined => {
    const file = join(paths.source, path)
    return existsSync(file) ? readFileSync(file, 'utf8') : undefined
  }
  const common = { generated, include, terms }

  // the first pass, without the recorded outputs (which are neither searched nor the description of a page), converts every page to know
  // what it holds: its toctrees (the order), its labels, and its headings, with those of what it includes and generates; the ids of those are what MDC, which renders the pages, gives them, and a link to one is checked against them
  const first = new Map(files.map(file => [file, convertMyst(sources.get(file)!, {
    ...common,
    file,
    includeSections: options.includeSections?.[file],
    routeOf: page => `/docs/${page}`,
  })]))
  const plan = planTree(files, file => first.get(file)!.toctree)
  problems.push(...plan.problems)
  const routes = new Map(plan.pages.map(page => [page.file, page.route]))
  // the sidebar is the toctrees' own tree, not the folders: a page's title there is its toctree entry's, else its own
  const built = buildNavigation(
    new Map(files.map(file => [file, { title: first.get(file)!.title || file.replace(/\.md$/, '').split('/').pop()!, toctrees: first.get(file)!.toctrees }])),
    file => routes.get(file)!,
  )
  problems.push(...built.problems)
  writeFileSync(join(paths.work, 'public', NAVIGATION_FILE), `${JSON.stringify(built.groups)}\n`)
  const headings = new Map<string, Awaited<ReturnType<typeof headingsOf>>>()
  const titleIds = new Map<string, string>()
  const anchors = new Map<string, string[]>()
  const labels = new Map<string, { file: string, anchor: string }>()
  // what the search leads to: the sections of each page, read from the parse that gives the ids (the first pass is the MDC the page is rendered from, less its links' targets)
  const readSections = new Map<string, ReturnType<typeof sectionsIn>>()
  for (const file of files) {
    const page = first.get(file)!
    const parsed = await parseBody(page.body)
    const own = headingsIn(parsed)
    // (the start pages of the providers fold their sections away, GH-5029: their headings are results all the same)
    readSections.set(file, sectionsIn(parsed, /^data\/provider\/.+\/index\.md$/.test(file)))
    headings.set(file, own)
    // the title is a heading of the page too (the header gives it an id), numbered as the first heading of its text
    const titleId = (await headingsOf(`# ${page.title || file}`))[0]?.id ?? ''
    titleIds.set(file, titleId)
    anchors.set(file, [titleId, ...own.map(heading => heading.id)])
    for (const label of page.labels) {
      const target = own[label.before]
      if (target)
        labels.set(label.name, { file, anchor: target.id })
      else
        problems.push(`${file}: the label ${label.name} stands before no heading`)
    }
  }

  const pages: BuiltPage[] = []
  const indexed: IndexedPage[] = []
  // the title of each page for the document (`<title>`), told from every other's: `hourly` is the title of 25 pages
  const qualified = qualifiedTitles(
    plan.pages.map(entry => ({ route: entry.route, title: first.get(entry.file)!.title || entry.file.replace(/\.md$/, '').split('/').pop()! })),
    parentsOf(built.groups),
    sectionsOf(built.groups),
  )
  // the day of the last commit of each page's source and of the files it includes: from git where the build has the whole history of the repository,
  // else from the file a workflow wrote down for it (the image has no `.git`), else none (`dates.mjs`, GH-4667)
  const repository = join(paths.source, '..')
  // (and the intros of the tools that the pages of the Web app include, `app/i18n/about`, GH-4672)
  const dates = fileDates(paths.source, [paths.source, join(repository, 'README.md'), join(repository, 'LICENSE.md'), join(repository, 'CHANGELOG.md'), join(repository, 'app', 'i18n', 'about')])
    ?? datesFromFile(paths.dates, repository)
  for (const entry of plan.pages) {
    // what a page reads besides its own file: the files it includes, and text the code generated (which no commit of the page dates)
    const read = { files: [] as string[], generated: false }
    const settings = {
      ...common,
      include: (path: string) => {
        const text = include(path)
        if (text !== undefined)
          read.files.push(join(paths.source, path))
        return text
      },
      generated: (name: string, argument: string) => {
        const text = generated(name, argument)
        if (text !== undefined)
          read.generated = true
        return text
      },
      labels,
      file: entry.file,
      includeSections: options.includeSections?.[entry.file],
      routeOf: (file: string) => routes.get(file),
      anchorsOf: (file: string) => anchors.get(file),
    }
    const mdc = convertMyst(sources.get(entry.file)!, { ...settings, cellOutput: counting, cellImages, target: 'mdc' })
    const gfm = convertMyst(sources.get(entry.file)!, { ...settings, cellOutput: quiet, cellImages, target: 'gfm' })
    const title = mdc.title || entry.file.replace(/\.md$/, '').split('/').pop()!
    // (the title is a section for Sphinx as well: `usage/migrating.html#migrating-from-0-139-0`)
    const aliases = aliasesOf([{ id: titleIds.get(entry.file)!, text: title, depth: 1 }, ...headings.get(entry.file)!], entry.file === 'data/parameters.md' ? terms : undefined)
    for (const [old, id] of Object.entries({ ...metadataAnchors(sources.get(entry.file)!), ...REMOVED_ANCHORS[entry.file] })) {
      if (anchors.get(entry.file)!.includes(id))
        aliases[old] = id
      else
        problems.push(`${entry.file}: the removed anchor #${old} leads to #${id}, which is no heading of the page`)
    }
    for (const old of await titleAnchors(entry.file, title)) {
      if (!anchors.get(entry.file)!.includes(old))
        aliases[old] = titleIds.get(entry.file)!
    }
    const seoTitle = entry.route === '/docs' ? 'Documentation' : (qualified.get(entry.route) ?? title)
    const lastmod = dates && !read.generated ? latestDay([join(paths.source, entry.file), ...read.files].map(file => dates.of(file))) : undefined
    const seoDescription = seoDescriptionOf(entry.route, seoTitle, mdc.description, readSections.get(entry.file)!)
    const page: BuiltPage = { file: entry.file, route: entry.route, title, description: mdc.description, body: gfm.body, problems: mdc.problems, ids: anchors.get(entry.file)!, aliases, seoTitle, seoDescription, lastmod }
    problems.push(...mdc.problems)
    indexed.push({ route: entry.route, title, description: mdc.description, ...readSections.get(entry.file)! })

    const path = join(paths.work, 'content', entry.tree)
    mkdirSync(dirname(path), { recursive: true })
    // a page of hundreds of entries (the glossary, the API reference) lists its sections in its table of contents, not its entries
    const fields: Record<string, unknown> = { title, seoTitle, seoDescription, titleId: titleIds.get(entry.file), description: mdc.description, source: `docs/${entry.file}` }
    if (countHeadings(mdc.body, 3) > 30)
      fields.tocDepth = 2
    // the ids Sphinx gave the headings, which a link out there names, and the page does not have: the page follows them to the heading
    if (Object.keys(aliases).length)
      fields.aliases = aliases
    writeFileSync(path, frontmatter(fields) + mdc.body)
    const mdPath = join(paths.work, 'public', entry.route === '/docs' ? 'docs.md' : `docs/${mdFileOfRoute(entry.route)}`)
    mkdirSync(dirname(mdPath), { recursive: true })
    const md = `# ${title}\n\n${gfm.body}`
    writeFileSync(mdPath, md)
    // Nitro compresses the public files of the types it knows, which has no Markdown: the two encodings are written beside the file, and the
    // server answers the one the request accepts
    writeFileSync(`${mdPath}.gz`, gzipSync(md, { level: 9 }))
    writeFileSync(`${mdPath}.br`, brotliCompressSync(md, { params: { [constants.BROTLI_PARAM_QUALITY]: 9 } }))
    pages.push(page)
    stats.bytes += mdc.body.length
  }
  stats.pages = pages.length
  stats.cellsShown = counting.stats.shown
  stats.cellsStale = counting.stats.stale
  stats.cellsFailed = counting.stats.failed

  const titles = qualifiedTitles(pages, parentsOf(built.groups), sectionsOf(built.groups))
  writeFileSync(join(paths.work, 'public', SEARCH_FILE), JSON.stringify(searchIndexOf(indexed.map(page => ({ ...page, title: titles.get(page.route) ?? page.title })))))
  writeFileSync(join(paths.work, 'llms', 'llms.txt'), llmsIndex(pages, built.groups))
  writeFileSync(join(paths.work, 'llms', 'llms-full.txt'), llmsFull(pages))
  writeFileSync(join(paths.work, 'llms', DOCS_PAGES_FILE), `${JSON.stringify(docsPageEntries(pages, built.groups))}\n`)
  if (!dates)
    console.warn('[docs] no dates for the pages here (no full git history, and no .docs-dates.json): the sitemap has no lastmod for the documentation')
  return { pages, navigation: built.groups, problems, stats }
}

/**
 * The description a page's document has: its first paragraph, else the text before its first heading, else the text of its first section; the
 * pages of a provider's network, which are tables from their title on, are told by what they list. Cut to the line or two a result shows.
 */
export function seoDescriptionOf(route: string, title: string, description: string, read: { lead: string, sections: ReadonlyArray<{ text: string }> }): string {
  const own = description || read.lead || (route.startsWith('/docs/data/provider/') ? '' : read.sections.find(section => section.text)?.text)
  return cutAtWord(own || `${title}: the datasets, parameters and units Wetterdienst returns for it, with their original names and what they mean.`)
}

/**
 * The list of the pages the server reads for the sitemap and the head of each page (`docs-pages.json`, GH-4667). The title of the
 * document is the page's, told from every other's by the pages above it (`qualifiedTitles`, as the search shows them); the home of the
 * documentation, whose own title is the site's name, is "Documentation". A page with no paragraph of its own is described by the
 * text before its first heading, and none that has neither by its title, so no page has a tag with no text.
 */
export function docsPageEntries(pages: readonly BuiltPage[], navigation: readonly DocsNavGroup[]): SeoDocsPage[] {
  const parents = parentsOf(navigation)
  // a group's own page (`Data`) stands above the group's other pages, as the path above their titles says (GH-5029)
  for (const { children } of navigation) {
    const own = children.find(node => node.own)
    for (const node of own ? children.filter(node => node !== own) : [])
      parents.set(node.path, own!.path)
  }
  return pages.map((page) => {
    const title = page.route === '/docs' ? 'Documentation' : page.title
    const seoTitle = page.seoTitle ?? title
    const parent = parents.get(page.route)
    return {
      route: page.route,
      title,
      seoTitle,
      description: page.seoDescription ?? cutAtWord(page.description || title),
      ...(parent ? { parent } : {}),
      ...(page.lastmod ? { lastmod: page.lastmod } : {}),
    }
  })
}

/** The `.md` of a page, as a path below the folder the server reads them from: `/docs/usage/restapi` is `usage/restapi.md`, `/docs/usage` is `usage.md`, `/docs` is `index.md` */
export function mdFileOfRoute(route: string): string {
  return route === '/docs' ? 'index.md' : `${route.slice('/docs/'.length)}.md`
}

/** The route of the page above each page of the navigation: the page whose own toctree names it */
export function parentsOf(groups: readonly DocsNavGroup[]): Map<string, string> {
  const parents = new Map<string, string>()
  const walk = (node: DocsNavNode) => {
    for (const child of node.children ?? []) {
      parents.set(child.path, node.path)
      walk(child)
    }
  }
  for (const group of groups)
    group.children.forEach(walk)
  return parents
}

/** The part of the documentation (`Web app`, `Library & API`) of each page that stands directly in a group of one (GH-4672), which tells it from a page of another part of the same title */
export function sectionsOf(groups: readonly DocsNavGroup[]): Map<string, string> {
  return new Map(groups.filter(group => group.section).flatMap(group => group.children.map(node => [node.path, group.section!] as const)))
}

/** The address a page's Markdown is served at, below the site's */
function markdownUrl(site: string, route: string): string {
  return `${site}${route === '/docs' ? '/docs.md' : `${route}.md`}`
}

/** The pages of a list of nodes and of the pages below them, in the order of the walk */
function flatten(nodes: readonly DocsNavNode[]): DocsNavNode[] {
  return nodes.flatMap(node => [node, ...flatten(node.children ?? [])])
}

/**
 * `llms.txt`: the index of the pages with a line each, under the groups of the sidebar (the captions of the root's toctrees; llmstxt.org), a page's
 * title qualified where another page has the same (`AEMET / Observation / daily`), and its description where it has one
 */
export function llmsIndex(pages: readonly BuiltPage[], navigation: readonly DocsNavGroup[], site: string = LLMS_SITE): string {
  const byRoute = new Map(pages.map(page => [page.route, page]))
  const titles = qualifiedTitles(pages, parentsOf(navigation), sectionsOf(navigation))
  const lines = [
    '# Wetterdienst',
    '',
    '> Wetterdienst gives unified access to weather and climate data of national weather services (DWD, NOAA, ECCC and more) as a Python library, a command line, a REST API, an MCP server and a web app.',
    '',
    `Every page of the documentation is also served as Markdown: append \`.md\` to its address. \`${site}/llms-full.txt\` has all of them in one file.`,
    '',
  ]
  const listed = new Set<string>()
  for (const group of navigation) {
    // (the part of the documentation a group belongs to is in its heading: `Web app: Tools`, `Library & API: Guides`)
    lines.push(`## ${group.section && group.section !== group.caption ? `${group.section}: ${group.caption}` : group.caption}`, '')
    for (const node of flatten(group.children)) {
      const page = byRoute.get(node.path)
      if (!page || listed.has(page.route))
        continue
      listed.add(page.route)
      lines.push(`- [${titles.get(page.route) ?? page.title}](${markdownUrl(site, page.route)})${page.description ? `: ${page.description}` : ''}`)
    }
    lines.push('')
  }
  lines.push('## Source', '', `- [Repository](${REPOSITORY})`, '')
  return lines.join('\n')
}

/** `llms-full.txt`: every page, one after the other, each under its address */
export function llmsFull(pages: readonly BuiltPage[], site: string = LLMS_SITE): string {
  return pages.map(page => `<!-- ${markdownUrl(site, page.route)} -->\n\n# ${page.title}\n\n${page.body}`).join('\n\n---\n\n')
}
