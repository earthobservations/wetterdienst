import { existsSync, mkdtempSync, readFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import process from 'node:process'
import { describe, expect, it } from 'vitest'
import { DOCS_SECTIONS, docsMenu, openChain, sectionOfPath, walkOrder } from '../../app/utils/docs-navigation'
import { buildDocs, llmsFull, llmsIndex, mdFileOfRoute } from '../../modules/docs/build'
import { docsPaths } from '../../modules/docs/paths'
import { entryTarget, planTree, routeOfTree } from '../../modules/docs/tree'
import SPHINX_IDS from '../fixtures/docs-sphinx-ids.json'

// The tree of the pages from the toctrees, and the build of all of `docs/` (GH-3419). The last test is the check that replaces the
// warnings-as-errors of Sphinx's build for what the app reads: every link, anchor, `{term}`, `{ref}` and generated page of the 198 pages.

describe('planTree', () => {
  const toctrees: Record<string, string[]> = {
    'index.md': ['usage/quickstart.md', 'usage/index.md', 'data/index.md'],
    'usage/index.md': ['python-api.md', 'Title <restapi>'],
    'data/index.md': ['provider/index.md'],
    'provider/index.md': [],
  }
  const files = ['index.md', 'usage/index.md', 'usage/quickstart.md', 'usage/python-api.md', 'usage/restapi.md', 'data/index.md', 'data/provider/index.md', 'data/provider/x.md']

  it('orders the pages as the toctrees do and numbers each folder by the first of its pages', () => {
    const plan = planTree(files, file => toctrees[file] ?? [])
    expect(plan.pages.map(page => [page.file, page.tree])).toEqual([
      ['index.md', '000.index.md'],
      ['usage/quickstart.md', '001.usage/001.quickstart.md'],
      ['usage/index.md', '001.usage/000.index.md'],
      ['usage/python-api.md', '001.usage/002.python-api.md'],
      ['usage/restapi.md', '001.usage/003.restapi.md'],
      ['data/index.md', '002.data/000.index.md'],
      ['data/provider/index.md', '002.data/001.provider/000.index.md'],
      ['data/provider/x.md', '002.data/001.provider/001.x.md'],
    ])
  })

  it('makes the routes of the pages: no numbers, `index` is its folder, the home is /docs', () => {
    const plan = planTree(files, file => toctrees[file] ?? [])
    expect(plan.pages.map(page => page.route)).toEqual([
      '/docs',
      '/docs/usage/quickstart',
      '/docs/usage',
      '/docs/usage/python-api',
      '/docs/usage/restapi',
      '/docs/data',
      '/docs/data/provider',
      '/docs/data/provider/x',
    ])
    expect(routeOfTree('003.data/008.provider/004.aemet/002.observation/010.hourly.md')).toBe('/docs/data/provider/aemet/observation/hourly')
  })

  it('reports a page that no toctree names and an entry that names no page', () => {
    const plan = planTree([...files, 'orphan.md'], file => file === 'index.md' ? [...toctrees['index.md']!, 'gone.md'] : toctrees[file] ?? [])
    expect(plan.problems).toEqual([
      'index.md: the toctree names gone.md, which is not a page',
      'data/provider/x.md: no toctree names the page',
      'orphan.md: no toctree names the page',
    ])
  })

  it('pads the numbers, so that 10 follows 9 where the names are ordered as text', () => {
    const many = Array.from({ length: 12 }, (_, at) => `p${at}.md`)
    const plan = planTree(['index.md', ...many], file => file === 'index.md' ? many : [])
    expect(plan.pages.map(page => page.tree).slice(-3)).toEqual(['010.p9.md', '011.p10.md', '012.p11.md'])
    expect(plan.pages.map(page => page.tree).toSorted()).toEqual(plan.pages.map(page => page.tree))
  })

  it('reads an entry as a path from the folder of the page, with or without the title and the extension, and leaves a link to another site', () => {
    expect(entryTarget('usage/index.md', 'Title <restapi>')).toBe('usage/restapi.md')
    expect(entryTarget('index.md', 'data/index.md')).toBe('data/index.md')
    expect(entryTarget('a/index.md', '../b/c.md')).toBe('b/c.md')
    expect(entryTarget('index.md', 'GitHub <https://github.com>')).toBeNull()
  })
})

describe('the files of a build', () => {
  it('names the .md of a page by its route', () => {
    expect(mdFileOfRoute('/docs')).toBe('index.md')
    expect(mdFileOfRoute('/docs/usage')).toBe('usage.md')
    expect(mdFileOfRoute('/docs/usage/restapi')).toBe('usage/restapi.md')
  })

  it('writes llms.txt as an index with one line a page under the groups of the sidebar, and llms-full.txt as the pages one after the other', () => {
    const pages = [
      { file: 'index.md', route: '/docs', title: 'Overview', description: '', body: 'Home.\n', problems: [], ids: [], aliases: {} },
      { file: 'usage/index.md', route: '/docs/usage', title: 'Usage', description: 'How.', body: 'Body.\n', problems: [], ids: [], aliases: {} },
      { file: 'usage/a.md', route: '/docs/usage/a', title: 'A', description: 'About a.', body: 'Body a.\n', problems: [], ids: [], aliases: {} },
    ]
    const navigation = [
      { caption: 'Get started', children: [{ title: 'Overview', path: '/docs' }] },
      { caption: 'Guides', children: [{ title: 'Usage', path: '/docs/usage', children: [{ title: 'A', path: '/docs/usage/a' }] }] },
    ]
    const index = llmsIndex(pages, navigation, 'https://x.test')
    expect(index).toMatch(/^# Wetterdienst\n\n> /)
    expect(index).toContain('## Get started\n\n- [Overview](https://x.test/docs.md)\n\n## Guides\n\n- [Usage](https://x.test/docs/usage.md): How.\n- [A](https://x.test/docs/usage/a.md): About a.\n')
    expect(llmsFull(pages, 'https://x.test')).toBe('<!-- https://x.test/docs.md -->\n\n# Overview\n\nHome.\n\n\n---\n\n<!-- https://x.test/docs/usage.md -->\n\n# Usage\n\nBody.\n\n\n---\n\n<!-- https://x.test/docs/usage/a.md -->\n\n# A\n\nBody a.\n')
  })

  it('writes the pages of an image of the app that has no docs/ as one page that says so', async () => {
    const root = mkdtempSync(join(tmpdir(), 'docs-build-'))
    try {
      const { pages, problems } = await buildDocs({ root, env: { WD_DOCS_DIR: join(root, 'nowhere') } })
      expect(pages.map(page => page.route)).toEqual(['/docs'])
      expect(problems).toHaveLength(1)
      expect(readFileSync(join(root, '.docs-build', 'content', '000.index.md'), 'utf8')).toContain('not part of this build')
    }
    finally {
      rmSync(root, { recursive: true, force: true })
    }
  })
})

describe('all of docs/', () => {
  // `docs.yml` generates the pages first and sets WD_DOCS_STRICT=1, which makes a page that asks for a generated page a problem as well;
  // a run without them (the tests of the app) checks everything else
  const strict = process.env.WD_DOCS_STRICT === '1'
  const root = mkdtempSync(join(tmpdir(), 'docs-build-'))
  const paths = docsPaths()

  it('builds every page with every link, anchor, term and reference resolved, in the order of the toctrees', async () => {
    try {
      const { pages, navigation, problems, stats } = await buildDocs({ root, env: { WD_DOCS_DIR: paths.source, WD_DOCS_GENERATED: paths.generated, WD_DOCS_OUTPUTS: paths.outputs } })
      // the headings of the warning codes, one per code, are written by the generator too: without it a link to one has nothing to reach
      const codes = existsSync(join(paths.generated, 'warning-codes.md'))
      const unexpected = strict
        ? problems
        : problems.filter(problem => !problem.includes('has no generated page') && (codes || !/warnings\.md#\S+ names a heading that is not there$/.test(problem)))
      expect(unexpected).toEqual([])
      expect(stats.pages).toBe(pages.length)
      expect(pages.length).toBeGreaterThanOrEqual(198)
      expect(pages[0]).toMatchObject({ file: 'index.md', route: '/docs' })
      expect(new Set(pages.map(page => page.route)).size).toBe(pages.length)
      // every page has a title, and the home loads nothing of another host (no badges), and holds no link to Read the Docs
      expect(pages.every(page => page.title)).toBe(true)
      const home = readFileSync(join(root, '.docs-build', 'public', 'docs.md'), 'utf8')
      expect(home).not.toMatch(/https:\/\/(?:img\.shields\.io|codecov\.io|raw\.githubusercontent\.com|static\.pepy\.tech|zenodo\.org\/badge)/)
      // its picture is the app's live climate stripes, which the hosted instance loads from its own origin (GH-4586)
      expect(home).toContain('![Warming stripes for Hohenpeißenberg')
      expect(home).toContain('](https://wetterdienst.eobs.org/stripes.svg?station=02290&start_year=1781)')
      expect(home).not.toContain('readme-stripes')
      expect(home).not.toContain('readthedocs.io')
      // and no page loads an image of another host, which the policy would refuse: the images are local or of this site's own
      for (const page of pages) {
        const md = readFileSync(join(root, '.docs-build', 'public', page.route === '/docs' ? 'docs.md' : `docs/${mdFileOfRoute(page.route)}`), 'utf8')
        const foreign = [...md.matchAll(/!\[[^\]]*\]\((https?:\/\/[^)\s]+)\)|<img\b[^>]*\ssrc="(https?:\/\/[^"]+)"/g)].filter(match => !(match[1] ?? match[2] ?? '').startsWith('https://wetterdienst.eobs.org/'))
        expect(foreign.map(match => `${page.file}: ${match[1] ?? match[2]}`)).toEqual([])
      }
      expect(existsSync(join(root, '.docs-build', 'llms', 'llms-full.txt'))).toBe(true)
      // the sidebar is the toctrees' captions: the home's own group, the four of the Web app (its overview and Run your own are a group of their own name each,
      // which the sidebar draws as a link), the five of the Library & API and Data, every page of the collection once, the file the server publishes the same
      // (the sections are what the sidebar puts its headings over, GH-4672)
      expect(navigation.map(group => group.caption)).toEqual(['Wetterdienst', 'Overview', 'Tools', 'Using the app', 'Run your own', 'Get started', 'Guides', 'Reference', 'Run and fix', 'Project', 'Data'])
      expect(navigation.map(group => group.section)).toEqual([undefined, ...Array.from({ length: 4 }).fill('Web app'), ...Array.from({ length: 5 }).fill('Library & API'), 'Data'])
      const listed = walkOrder(navigation).map(page => page.path)
      expect(new Set(listed).size).toBe(listed.length)
      expect(listed.toSorted()).toEqual(pages.map(page => page.route).toSorted())
      expect(JSON.parse(readFileSync(join(root, '.docs-build', 'public', 'docs-navigation.json'), 'utf8'))).toEqual(navigation)
      const titles = (caption: string) => navigation.find(group => group.caption === caption)!.children.map(node => [node.title, node.path])
      expect(titles('Wetterdienst')).toEqual([['Wetterdienst', '/docs']])
      expect(titles('Get started')).toEqual([
        ['Quickstart', '/docs/usage/quickstart'],
        ['Concepts', '/docs/usage/concepts'],
        ['Choose your surface', '/docs/usage'],
      ])
      // the Web app: a page for each tool, then the pages of the app that are none, the overview first under the title "Overview"; the old page `usage/app` is gone from the Guides
      expect(titles('Tools')).toEqual([
        ['Forecast', '/docs/web-app/forecast'],
        ['Explorer', '/docs/web-app/explorer'],
        ['Climate stripes', '/docs/web-app/climate-stripes'],
        ['Radar', '/docs/web-app/radar'],
        ['Climate of a place', '/docs/web-app/climate'],
        ['Compare', '/docs/web-app/compare'],
        ['History', '/docs/web-app/history'],
        ['Map', '/docs/web-app/map'],
        ['Heavy rainfall', '/docs/web-app/heavy-rainfall'],
        ['Query', '/docs/web-app/query'],
      ])
      expect(titles('Overview')).toEqual([['Overview', '/docs/web-app']])
      expect(titles('Using the app')).toEqual([
        ['Ask the weather', '/docs/web-app/ask-the-weather'],
        ['Search and settings', '/docs/web-app/search-and-settings'],
        ['Reference pages', '/docs/web-app/reference-pages'],
        ['Embedding', '/docs/web-app/embedding'],
      ])
      expect(titles('Run your own')).toEqual([['Run your own', '/docs/web-app/run-your-own']])
      // the walk, which is the order of the previous and next links: the home, the Web app in the order of the sidebar, then the library
      expect(walkOrder(navigation).slice(0, 3).map(page => page.path)).toEqual(['/docs', '/docs/web-app', '/docs/web-app/forecast'])
      const walked = walkOrder(navigation).map(page => page.path)
      expect(walked.slice(walked.indexOf('/docs/web-app/query') + 1, walked.indexOf('/docs/web-app/query') + 7)).toEqual([
        '/docs/web-app/ask-the-weather',
        '/docs/web-app/search-and-settings',
        '/docs/web-app/reference-pages',
        '/docs/web-app/embedding',
        '/docs/web-app/run-your-own',
        '/docs/usage/quickstart',
      ])
      expect(pages.some(page => page.route === '/docs/usage/app')).toBe(false)
      expect(titles('Guides').map(([, path]) => path)).not.toContain('/docs/usage/app')
      // the placement the toctrees give: the library's index "Generated reference", the data overview "Providers at a glance",
      // and Data's own page first in its group, marked as such so that the sidebar can name it "Overview"
      expect(titles('Reference')).toContainEqual(['Generated reference', '/docs/library'])
      expect(navigation[10]!.children.slice(0, 2)).toEqual([{ title: 'Data', path: '/docs/data', own: true }, { title: 'Providers at a glance', path: '/docs/data/overview' }])
      // every page is reached by the side menus (GH-5029): from the first page of its part in the header, by the menu of each page reached,
      // never leaving the part; and no menu is deeper than two levels (`DocsMenuItem.children` are links with none of their own)
      const reached = new Set<string>(['/docs'])
      for (const section of DOCS_SECTIONS) {
        // the header's link is the first page of its part
        expect(walkOrder(navigation.filter(group => sectionOfPath(navigation, group.children[0]!.path) === section))[0]?.path, section.label).toBe(section.to)
        const queue: string[] = [section.to]
        const seen = new Set(queue)
        while (queue.length) {
          const path = queue.shift()!
          expect(sectionOfPath(navigation, path), path).toBe(section)
          for (const item of docsMenu(navigation, path).flatMap(group => group.items)) {
            for (const link of [item, ...(item.children ?? [])]) {
              if (!seen.has(link.path)) {
                seen.add(link.path)
                queue.push(link.path)
              }
            }
          }
        }
        for (const path of seen)
          reached.add(path)
      }
      expect(pages.map(page => page.route).filter(route => !reached.has(route))).toEqual([])
      // and every page's own menu has its link, which the menu marks as the current one
      for (const { route } of pages.filter(page => page.route !== '/docs')) {
        const links = docsMenu(navigation, route).flatMap(group => group.items).flatMap(item => [item, ...(item.children ?? [])])
        expect(links.filter(link => link.path === route), route).toHaveLength(1)
      }
      // the group that is open for the home, a page of usage, a network and a resolution
      const chain = (path: string) => openChain(navigation, path)
      expect(chain('/docs')).toEqual({ group: 0, ancestors: [] })
      expect(chain('/docs/web-app')).toEqual({ group: 1, ancestors: [] })
      expect(chain('/docs/web-app/map')).toEqual({ group: 2, ancestors: [] })
      expect(chain('/docs/web-app/run-your-own')).toEqual({ group: 4, ancestors: [] })
      expect(chain('/docs/usage/restapi')).toEqual({ group: 7, ancestors: [] })
      expect(chain('/docs/usage/docker')).toEqual({ group: 8, ancestors: [] })
      expect(chain('/docs/data/provider/dwd/observation')).toEqual({ group: 10, ancestors: ['/docs/data/provider', '/docs/data/provider/dwd'] })
      expect(chain('/docs/data/provider/dwd/observation/daily')).toEqual({
        group: 10,
        ancestors: ['/docs/data/provider', '/docs/data/provider/dwd', '/docs/data/provider/dwd/observation'],
      })
      // each id Sphinx gave a heading of these pages is one the app page has, or an alias that leads to one: a deep link out there lands
      // (the glossary's entries, and their `term-<name>` ids, are written by the generator: a run without `.docs-generated/`, as the unit job
      // of the app is, has the page without them, and holds the rest of the page to Sphinx's ids)
      const glossary = existsSync(join(paths.generated, 'parameter-glossary.md'))
      for (const [file, sphinxIds] of Object.entries(SPHINX_IDS.pages)) {
        const page = pages.find(entry => entry.file === file)!
        const known = new Set([...page.ids, ...Object.keys(page.aliases)])
        const expected = glossary || file !== 'data/parameters.md' ? sphinxIds : sphinxIds.filter(id => !id.startsWith('term-'))
        expect(expected.filter(id => !known.has(id)), file).toEqual([])
      }
      if (glossary)
        expect(pages.find(page => page.file === 'data/parameters.md')!.aliases).toHaveProperty('term-temperature_air_mean_2m')
      expect(pages.find(page => page.file === 'data/provider/dwd/observation/10_minutes.md')!.aliases).toMatchObject({ minutes: '_10-minute-data', _10_minutes: '_10-minute-data' })
      expect(pages.find(page => page.file === 'usage/migrating.md')!.aliases).toMatchObject({ 'migrating-from-0-139-0': 'migrating-from-01390' })
      expect(existsSync(paths.source)).toBe(true)
    }
    finally {
      rmSync(root, { recursive: true, force: true })
    }
  }, 60_000)
})
