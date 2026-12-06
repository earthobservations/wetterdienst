import { existsSync, mkdtempSync, readFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import process from 'node:process'
import { describe, expect, it } from 'vitest'
import { buildDocs, llmsFull, llmsIndex, mdFileOfRoute, searchSections } from '../../modules/docs/build'
import { docsPaths } from '../../modules/docs/paths'
import { entryTarget, planTree, routeOfTree } from '../../modules/docs/tree'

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

  it('writes llms.txt as an index with one line a page under its section, and llms-full.txt as the pages one after the other', () => {
    const pages = [
      { file: 'index.md', route: '/docs', title: 'Overview', description: '', body: 'Home.\n', problems: [] },
      { file: 'usage/index.md', route: '/docs/usage', title: 'Usage', description: 'How.', body: 'Body.\n', problems: [] },
      { file: 'usage/a.md', route: '/docs/usage/a', title: 'A', description: 'About a.', body: 'Body a.\n', problems: [] },
    ]
    const index = llmsIndex(pages, 'https://x.test')
    expect(index).toMatch(/^# Wetterdienst\n\n> /)
    expect(index).toContain('## Overview\n\n- [Overview](https://x.test/docs.md)\n\n## Usage\n\n- [Usage](https://x.test/docs/usage.md): How.\n- [A](https://x.test/docs/usage/a.md): About a.\n')
    expect(llmsFull(pages, 'https://x.test')).toBe('<!-- https://x.test/docs.md -->\n\n# Overview\n\nHome.\n\n\n---\n\n<!-- https://x.test/docs/usage.md -->\n\n# Usage\n\nBody.\n\n\n---\n\n<!-- https://x.test/docs/usage/a.md -->\n\n# A\n\nBody a.\n')
  })

  it('cuts a page into the sections the search leads to, with the anchor of each', () => {
    const sections = searchSections([{ file: 'a.md', route: '/docs/a', title: 'A', description: '', body: 'Intro text.\n\n## One\n\nFirst.\n\n```bash\n## not a heading\n```\n\n## One\n\nAgain.\n', problems: [] }])
    expect(sections.map(section => [section.to, section.heading])).toEqual([['/docs/a', 'A'], ['/docs/a#one', 'One'], ['/docs/a#one-1', 'One']])
    expect(sections[0]!.text).toBe('Intro text.')
  })

  it('writes the pages of an image of the app that has no docs/ as one page that says so', () => {
    const root = mkdtempSync(join(tmpdir(), 'docs-build-'))
    try {
      const { pages, problems } = buildDocs({ root, env: { WD_DOCS_DIR: join(root, 'nowhere') } })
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

  it('builds every page with every link, anchor, term and reference resolved, in the order of the toctrees', () => {
    try {
      const { pages, problems, stats } = buildDocs({ root, env: { WD_DOCS_DIR: paths.source, WD_DOCS_GENERATED: paths.generated, WD_DOCS_OUTPUTS: paths.outputs } })
      const unexpected = strict ? problems : problems.filter(problem => !problem.includes('has no generated page'))
      expect(unexpected).toEqual([])
      expect(stats.pages).toBe(pages.length)
      expect(pages.length).toBeGreaterThanOrEqual(198)
      expect(pages[0]).toMatchObject({ file: 'index.md', route: '/docs' })
      expect(new Set(pages.map(page => page.route)).size).toBe(pages.length)
      // every page has a title, and the home loads nothing of another host: the badges of the README are not in it
      expect(pages.every(page => page.title)).toBe(true)
      const home = readFileSync(join(root, '.docs-build', 'md', 'index.md'), 'utf8')
      expect(home).not.toMatch(/https:\/\/(?:img\.shields\.io|codecov\.io|raw\.githubusercontent\.com|static\.pepy\.tech|zenodo\.org\/badge)/)
      expect(home).toContain('/_doc-assets/readme-stripes.png')
      // and no page loads an image of another host, which the policy would refuse: the images are local or of this site's own
      for (const page of pages) {
        const md = readFileSync(join(root, '.docs-build', 'md', mdFileOfRoute(page.route)), 'utf8')
        const foreign = [...md.matchAll(/!\[[^\]]*\]\((https?:\/\/[^)\s]+)\)|<img\b[^>]*\ssrc="(https?:\/\/[^"]+)"/g)].filter(match => !(match[1] ?? match[2] ?? '').startsWith('https://wetterdienst.eobs.org/'))
        expect(foreign.map(match => `${page.file}: ${match[1] ?? match[2]}`)).toEqual([])
      }
      expect(existsSync(join(root, '.docs-build', 'llms', 'llms-full.txt'))).toBe(true)
      expect(existsSync(paths.source)).toBe(true)
    }
    finally {
      rmSync(root, { recursive: true, force: true })
    }
  })
})
