import type { BuildResult } from '../../modules/docs/build'
import { existsSync, mkdtempSync, readFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { gzipSync } from 'node:zlib'
import { afterAll, beforeAll, describe, expect, it } from 'vitest'
import { isSearchIndex, searchDocs } from '../../app/utils/docs-search'
import { buildDocs } from '../../modules/docs/build'
import { docsPaths } from '../../modules/docs/paths'
import { LLMS_SITE } from '../../shared/utils/docs-llms'
import { docsMovedAddress, MOVED_PAGES } from '../../shared/utils/docs-moved'
import { docsRedirect } from '../../shared/utils/docs-redirects'

// What the documentation needs to stand alone (GH-3419), held to the real `docs/`: the search's index of its sections and what the queries people
// type find first, `llms.txt` and its addresses, and every page of Sphinx's `.html` leading to its page. One build of all of `docs/`, as `docs-tree.test.ts` does.

const paths = docsPaths()
let root = ''
let result: BuildResult
let site = ''
// the entries of the glossary and the API reference are written by the generator (`uv run poe docs:generate`): a run without them, as the unit job of the app is, has those pages without them
const generated = existsSync(join(paths.generated, 'parameter-glossary.md'))

beforeAll(async () => {
  root = mkdtempSync(join(tmpdir(), 'docs-cutover-'))
  result = await buildDocs({ root, env: { WD_DOCS_DIR: paths.source, WD_DOCS_GENERATED: paths.generated, WD_DOCS_OUTPUTS: paths.outputs } })
  site = join(root, '.docs-build')
}, 60_000)

afterAll(() => {
  rmSync(root, { recursive: true, force: true })
})

const read = (...parts: string[]) => readFileSync(join(site, ...parts), 'utf8')

describe('the old addresses', () => {
  it('lead from the `.html` Sphinx published for every page to the page of the app', () => {
    // the file of a page is where Sphinx wrote its `.html`: `usage/cli.md` is `usage/cli.html`, and so is each `index.md` of a folder
    for (const page of result.pages)
      expect(docsRedirect(`/docs/${page.file.replace(/\.md$/, '.html')}`), page.file).toBe(page.route)
  })
})

// `docs/usage/app.md` was divided among the pages of the Web app section (GH-4672). Its headings, with the ids the page gave them (the ids Sphinx gave
// them are the same: none differs, so there is no alias), as the last version of the page had them; the server sends the page to the overview, and the
// page of the documentation leads each anchor on to the page that has the heading now
const OLD_APP_IDS = [
  'web-app',
  'what-is-in-it',
  'weather-warnings',
  'large-selections',
  'embed-the-forecast-on-another-site',
  'the-forecast-in-a-frame',
  'the-forecast-as-an-image',
  'run-your-own',
  'search-engines',
  'rate-limit',
  'who-the-client-is',
  'other-origins-cors',
  'what-the-app-serves-itself',
]

describe('the pages of the Web app in the head and the sitemap (GH-4672)', () => {
  const entries = () => JSON.parse(read('llms', 'docs-pages.json')) as Array<{ route: string, seoTitle: string, lastmod?: string }>

  it('are titled as no page of the Library & API or the Data is: the DWD radar is `DWD / Radar`, the tool of the web app `Web app / Radar`', () => {
    const pages = entries()
    const titles = pages.map(page => page.seoTitle)
    expect(new Set(titles).size).toBe(titles.length)
    expect(pages.find(page => page.route === '/docs/web-app/radar')!.seoTitle).toBe('Web app / Radar')
    expect(pages.find(page => page.route === '/docs/data/provider/dwd/radar')!.seoTitle).toBe('DWD / Radar')
    // a title that nothing shares stays its own
    expect(pages.find(page => page.route === '/docs/web-app/forecast')!.seoTitle).toBe('Forecast')
  })

  it('are all in the sitemap\'s list, and the old page is not', () => {
    const routes = entries().map(page => page.route)
    expect(routes).toEqual(expect.arrayContaining(result.pages.filter(page => page.route.startsWith('/docs/web-app')).map(page => page.route)))
    expect(routes).not.toContain('/docs/usage/app')
    expect(routes).toHaveLength(result.pages.length)
  })
})

describe('the page that was divided, usage/app', () => {
  const idsOf = (route: string) => new Set(result.pages.find(page => page.route === route)?.ids)

  it('is gone as a page, and its address and `.html` are the overview, whose `.md` the server has', () => {
    expect(result.pages.some(page => page.route === '/docs/usage/app')).toBe(false)
    expect(docsRedirect('/docs/usage/app')).toBe('/docs/web-app')
    expect(docsRedirect('/docs/usage/app.html')).toBe('/docs/web-app')
    expect(existsSync(join(site, 'public', 'docs', 'web-app.md'))).toBe(true)
  })

  it.each(OLD_APP_IDS)('leads #%s to a heading that a page has, from the address the server sent it to and from the old one', (id) => {
    for (const path of ['/docs/usage/app', '/docs/web-app']) {
      const address = docsMovedAddress(path, `#${id}`)
      // an anchor that the overview has itself stays on it: no address is made for it from there
      const [route, anchor] = (address ?? `/docs/web-app#${id}`).split('#') as [string, string | undefined]
      expect(idsOf(route).size, `${path}#${id} -> ${address}`).toBeGreaterThan(0)
      if (anchor !== undefined)
        expect(idsOf(route).has(anchor), `${path}#${id} -> ${address}`).toBe(true)
    }
  })

  it('has every anchor of the table as an id of the old page, and none that the overview has itself', () => {
    for (const moved of MOVED_PAGES) {
      expect(Object.keys(moved.anchors).filter(id => !OLD_APP_IDS.includes(id))).toEqual([])
      expect(Object.keys(moved.anchors).filter(id => idsOf(moved.to).has(id)), moved.from).toEqual([])
    }
  })

  it('keeps every id of the old page that the overview still has', () => {
    expect(OLD_APP_IDS.filter(id => !idsOf('/docs/web-app').has(id) && docsMovedAddress('/docs/web-app', `#${id}`) === null)).toEqual([])
  })
})

describe('llms.txt', () => {
  // the pages, which are the lines before the section that names the repository
  const links = () => [...read('llms', 'llms.txt').split('\n## Source')[0]!.matchAll(/^- \[([^\]]+)\]\(([^)]+)\)/gm)].map(match => ({ title: match[1]!, url: match[2]! }))

  it('lists every page once, with a title and the address of its Markdown, which is a file the server publishes', () => {
    const found = links()
    expect(found).toHaveLength(result.pages.length)
    expect(new Set(found.map(link => link.url)).size).toBe(found.length)
    for (const page of result.pages) {
      const url = `${LLMS_SITE}${page.route === '/docs' ? '/docs.md' : `${page.route}.md`}`
      expect(found.map(link => link.url), page.file).toContain(url)
      // `/docs/<page>.md` is a file of the public folder, which a static server answers
      expect(existsSync(join(site, 'public', url.slice(LLMS_SITE.length).replace(/^\//, ''))), url).toBe(true)
    }
    expect(found.every(link => link.title.trim().length > 0)).toBe(true)
  })

  it('tells the pages that are titled alike apart, and has no address of Read the Docs', () => {
    const titles = links().map(link => link.title)
    expect(new Set(titles).size).toBe(titles.length)
    expect(titles).toContain('AEMET / Observation / Hourly data')
    expect(read('llms', 'llms.txt')).not.toMatch(/readthedocs/i)
  })

  it('is grouped as the sidebar is, with a one-line description for the pages that have one', () => {
    const text = read('llms', 'llms.txt')
    const groups = [...text.matchAll(/^## (.+)$/gm)].map(match => match[1])
    // (a group of a part of the documentation is `Web app: Tools`)
    expect(groups).toEqual([...result.navigation.map(group => group.section && group.section !== group.caption ? `${group.section}: ${group.caption}` : group.caption), 'Source'])
    expect(text).toContain(`[Docker](${LLMS_SITE}/docs/usage/docker.md): `)
  })

  it('holds every page in llms-full.txt, each under its address, in the same stand-in', () => {
    const full = read('llms', 'llms-full.txt')
    for (const page of result.pages)
      expect(full, page.file).toContain(`<!-- ${LLMS_SITE}${page.route === '/docs' ? '/docs.md' : `${page.route}.md`} -->`)
    // no link of a page names the site by its address (the README's links to the documentation are routes of the app); the address may be written as text
    expect(full).not.toMatch(/\]\(https:\/\/wetterdienst\.eobs\.org\/docs|<https:\/\/wetterdienst\.eobs\.org\/docs/)
  })
})

describe('the index of the sections', () => {
  const raw = () => read('public', 'docs-search.json')
  const index = () => JSON.parse(raw()) as unknown

  it('is an index the search reads, with an entry for each page and for each of its sections, and a size that is held', () => {
    const loaded = index()
    expect(isSearchIndex(loaded)).toBe(true)
    if (!isSearchIndex(loaded))
      return
    const pages = loaded.docs.filter(doc => doc[0] === 'docs-page')
    expect(pages).toHaveLength(result.pages.length)
    expect(loaded.docs.length).toBeGreaterThan(generated ? 2500 : result.pages.length * 2)
    // the whole index is loaded when the search first opens: 1.3 MB raw and 330 kB gzipped are the bounds this build is held to, about 13 % and 15 %
    // above the 1,147 kB and 286 kB of the build with the generated pages once the reference and web app pages took their short pattern (GH-5104)
    expect(raw().length).toBeLessThan(1_300_000)
    expect(gzipSync(raw()).length).toBeLessThan(330_000)
  })

  it('has the changelog by version, and no result of its own for `Added`, `Fixed` and the like', () => {
    const loaded = index()
    if (!isSearchIndex(loaded))
      throw new Error('no index')
    const entries = loaded.docs.filter(doc => doc[4].startsWith('/docs/changelog#'))
    expect(entries.length).toBeGreaterThan(200)
    expect(entries.filter(doc => !/^(?:\d+\.\d+\.\d+ - |Unreleased$)/.test(doc[1]))).toEqual([])
  })

  // releases that are patched no more, so that no later version's title holds their number; a word that an old entry has may stand in a later one too,
  // which would come before it
  it.each<[string, string]>([
    ['0.150.0', '/docs/changelog#_01500-'],
    ['changelog 0.150.0', '/docs/changelog#_01500-'],
  ])('finds the version %s first of the changelog', (query, version) => {
    const loaded = index()
    if (!isSearchIndex(loaded))
      throw new Error('no index')
    expect(searchDocs(loaded, query).find(hit => hit.to.startsWith('/docs/changelog#'))?.to).toContain(version)
  })

  // words that the changelog's long entries hold as well: its versions stand after every page and section
  it.each(['python 3.10', 'python 3.14', 'duckdb 1.4', 'forecast 10 days', 'cache', 'security'])('keeps the versions below everything else for %s', (query) => {
    const loaded = index()
    if (!isSearchIndex(loaded))
      throw new Error('no index')
    const version = searchDocs(loaded, query).map(hit => hit.to.startsWith('/docs/changelog#'))
    expect(version.slice(version.indexOf(true)).every(Boolean)).toBe(true)
    expect(version[0]).toBe(false)
  })

  it('finds a word that only an old entry of the changelog has', () => {
    const loaded = index()
    if (!isSearchIndex(loaded))
      throw new Error('no index')
    expect(searchDocs(loaded, 'beartype').map(hit => hit.to)).toContain('/docs/changelog#_01530-2026-10-15')
  })

  it('finds every issue the changelog cites', () => {
    const loaded = index()
    if (!isSearchIndex(loaded))
      throw new Error('no index')
    const cited = new Set(readFileSync(join(paths.source, '..', 'CHANGELOG.md'), 'utf8').match(/\bGH-\d+\b/g))
    expect(cited.size).toBeGreaterThan(800)
    // the number is a term of an entry of the changelog
    const terms = new Set<string>()
    loaded.terms.forEach((term, at) => {
      let doc = 0
      if (loaded.postings[at]!.some(gap => loaded.docs[(doc += gap) >> 1]![4].startsWith('/docs/changelog')))
        terms.add(term)
    })
    expect([...cited].filter(issue => !terms.has(issue.slice(3)))).toEqual([])
  })

  it('leads every result to a page of the documentation, at a heading that page has', () => {
    const loaded = index()
    if (!isSearchIndex(loaded))
      throw new Error('no index')
    const ids = new Map(result.pages.map(page => [page.route, new Set(page.ids)]))
    for (const doc of loaded.docs) {
      const [route, id] = doc[4].split('#') as [string, string | undefined]
      expect(ids.has(route), doc[4]).toBe(true)
      if (id !== undefined)
        expect(ids.get(route)!.has(id), doc[4]).toBe(true)
    }
  })

  // what a reader types, and the first thing the search shows for it: a page whose title is the word before the sections that merely hold it, a
  // heading before a text that only mentions it, a word's other forms (`interpolate` for the Interpolation page) found as well
  it.each<[string, string]>([
    ['interpolate', '/docs/usage/restapi/interpolate'],
    ['interpolation', '/docs/usage/interpolation'],
    ['statistics', '/docs/usage/restapi/statistics'],
    ['values', '/docs/usage/restapi/values'],
    ['stations', '/docs/usage/restapi/stations'],
    ['providers', '/docs/usage/restapi/providers'],
    ['coverage', '/docs/usage/restapi/coverage'],
    ['glossary', '/docs/usage/restapi/glossary'],
    ['issues', '/docs/usage/restapi/issues'],
    ['alerts', '/docs/usage/restapi/alerts'],
    ['storm cells', '/docs/usage/restapi/storm-cells'],
    ['kostra', '/docs/usage/restapi/kostra'],
    ['design rainfall', '/docs/usage/restapi/kostra'],
    ['compact', '/docs/usage/compact'],
    ['docker', '/docs/usage/docker'],
    ['station ids', '/docs/usage/station_ids'],
    ...(generated ? [['frost days', '/docs/data/parameters#count_days_frost'] as [string, string]] : []),
    ['mcp', '/docs/usage/mcp'],
    ['rate limit', '/docs/web-app/run-your-own#rate-limit'],
    ['cors', '/docs/web-app/run-your-own#other-origins-cors'],
    ['migrating', '/docs/usage/migrating'],
    ['errors', '/docs/usage/restapi/errors'],
    ['limits', '/docs/usage/restapi/limits'],
    ['timeout', '/docs/usage/restapi/limits'],
    ['streaming', '/docs/usage/restapi/streaming'],
    ['caching', '/docs/usage/restapi/caching'],
    ['version', '/docs/usage/restapi/versioning'],
    ['health', '/docs/usage/restapi/server#health-and-readiness'],
  ])('finds %s first at %s', (query, first) => {
    const loaded = index()
    if (!isSearchIndex(loaded))
      throw new Error('no index')
    expect(searchDocs(loaded, query)[0]?.to).toBe(first)
  })

  // the web app has a page of that name, which is the first: the page of the API is not far below it
  it('finds the radar images of the API among the first three', () => {
    const loaded = index()
    if (!isSearchIndex(loaded))
      throw new Error('no index')
    expect(searchDocs(loaded, 'radar').slice(0, 3).map(hit => hit.to)).toContain('/docs/usage/restapi/radar')
  })

  it('puts a heading above a text and a page above a section of the same score', () => {
    const loaded = index()
    if (!isSearchIndex(loaded))
      throw new Error('no index')
    // "Docker" is the title of a page and a heading in other pages: the page first
    const docker = searchDocs(loaded, 'docker')
    expect(docker[0]).toMatchObject({ kind: 'docs-page', to: '/docs/usage/docker' })
    // `frost` is in the text of "Statistics" of the REST API, and in the heading of a parameter's entry (where the generator has written them): the headings come first
    const frost = searchDocs(loaded, 'frost')
    const firstText = frost.findIndex(hit => hit.score < 4)
    expect(firstText).toBeGreaterThan(generated ? 0 : -1)
    expect(frost.slice(0, firstText === -1 ? frost.length : firstText).every(hit => hit.score >= 6)).toBe(true)
  })
})
