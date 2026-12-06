import { existsSync, mkdtempSync, readFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { buildDocs, llmsFull, llmsIndex, PAGES, routeOfTree, searchSections } from '../../docs-proto/build'
import { convertMyst, resolvePath } from '../../docs-proto/convert'
import { closesFence, fenceOf, headingOf } from '../../docs-proto/lines'
import { headingIds, headingText, slug } from '../../docs-proto/slug'

// The documentation prototype (GH-3419): the conversion of MyST into what the app renders and the `.md` serves, the ids the
// link check holds links to, and the files of a build. The converter is pure, so each rule is a few lines of Markdown.

const ROUTES: Record<string, string> = {
  'usage/restapi.md': '/docs/usage/restapi',
  'data/parameters.md': '/docs/data/parameters',
}
const base = {
  file: 'usage/page.md',
  routeOf: (file: string) => ROUTES[file],
}

describe('slug and headingIds', () => {
  it('makes the id the page makes: lower case, no punctuation, dashes for spaces', () => {
    expect(slug('What every endpoint shares')).toBe('what-every-endpoint-shares')
    expect(slug('Station ids (a WMO, WIGOS or ICAO id)')).toBe('station-ids-a-wmo-wigos-or-icao-id')
    expect(slug('`wind_speed_mean`')).toBe('wind_speed_mean')
    expect(headingText('temperature_air_2m and **bold**')).toBe('temperature_air_2m and bold')
  })

  it('numbers a heading that repeats, and skips what is in a code block', () => {
    const text = '# A\n\n## Same\n\n```bash\n# a comment\n```\n\n## Same\n\n### `Same`\n'
    expect(headingIds(text)).toEqual(['a', 'same', 'same-1', 'same-2'])
  })
})

describe('fenceOf and headingOf', () => {
  it('reads the opening and the closing line of a fence', () => {
    const open = fenceOf('  ```{note} text')!
    expect(open).toMatchObject({ indent: '  ', char: '`', length: 3, info: '{note} text' })
    expect(closesFence('  ```', open)).toBe(true)
    expect(closesFence('````', open)).toBe(true)
    expect(closesFence('``', open)).toBe(false)
    expect(closesFence('```python', open)).toBe(false)
    expect(closesFence(':::', open)).toBe(false)
    expect(fenceOf('``not a fence``')).toBeNull()
  })

  it('reads an ATX heading, without its closing hashes', () => {
    expect(headingOf('## Title ##')).toEqual({ level: 2, text: 'Title' })
    expect(headingOf('### C# language')).toEqual({ level: 3, text: 'C# language' })
    expect(headingOf('#nospace')).toBeNull()
    expect(headingOf('####### seven')).toBeNull()
    expect(headingOf('text')).toBeNull()
  })
})

describe('convertMyst', () => {
  it('removes a toctree and keeps its entries', () => {
    const result = convertMyst('# T\n\n```{toctree}\n:hidden:\n\na.md\nb.md\n```\n\nText\n', base)
    expect(result.body).not.toContain('toctree')
    expect(result.toctree).toEqual(['a.md', 'b.md'])
    expect(result.title).toBe('T')
    expect(result.body.trim()).toBe('Text')
  })

  it('makes a callout of an admonition: MDC for the page, a quote for the .md', () => {
    const source = '# T\n\n```{note}\nSomething `code`.\n```\n\n```{warning}\nCareful.\n```\n'
    expect(convertMyst(source, base).body).toBe('::note\nSomething `code`.\n::\n\n::warning\nCareful.\n::\n')
    expect(convertMyst(source, { ...base, target: 'gfm' }).body).toContain('> **Note**\n>\n> Something `code`.')
  })

  it('turns a code cell into a python block and drops its options', () => {
    const source = '# T\n\n```{code-cell} ipython3\n---\nmystnb:\n  number_source_lines: true\n---\nprint(1)\n```\n'
    expect(convertMyst(source, base).body).toBe('```python\nprint(1)\n```\n')
  })

  it('leaves a plain code block and what is in a code span alone', () => {
    const source = '# T\n\n```bash\n{term}`x` [a](b.md)\n```\n\nand `{term}` `x` in code\n'
    expect(convertMyst(source, base).body).toContain('{term}`x` [a](b.md)')
    expect(convertMyst(source, base).body).toContain('and `{term}` `x` in code')
  })

  it('links a term to its entry of the glossary page, and reports one that has none', () => {
    const terms = new Set(['wind_speed_mean'])
    const ok = convertMyst('| {term}`wind_speed_mean` |\n', { ...base, terms })
    expect(ok.body).toContain('[`wind_speed_mean`](/docs/data/parameters#wind_speed_mean)')
    expect(ok.problems).toEqual([])
    const bad = convertMyst('{term}`nothing`\n', { ...base, terms })
    expect(bad.problems).toEqual(['usage/page.md: {term}`nothing` is no entry of the glossary'])
  })

  it('resolves a link to a page of the app, to the repository, and to Read the Docs where the page is not served yet', () => {
    const anchors = new Map([['usage/restapi.md', ['errors']], ['usage/other.md', []], ['usage/page.md', ['here']]])
    const result = convertMyst(
      '[a](restapi.md#errors) [b](../../README.md) [c](other.md) [d](#here) [e](https://example.org/x.md)\n',
      { ...base, anchorsOf: file => anchors.get(file) },
    )
    expect(result.body).toBe('[a](/docs/usage/restapi#errors) [b](https://github.com/earthobservations/wetterdienst/blob/main/README.md) [c](https://wetterdienst.readthedocs.io/en/latest/usage/other.html) [d](#here) [e](https://example.org/x.md)\n')
    expect(result.problems).toEqual([])
  })

  it('fails the check for a page, a heading or an anchor that is not there', () => {
    const anchors = new Map([['usage/restapi.md', ['errors']], ['usage/page.md', ['here']]])
    const result = convertMyst('[a](restapi.md#nowhere) [b](missing.md) [c](#gone)\n', { ...base, anchorsOf: file => anchors.get(file) })
    expect(result.problems).toEqual([
      'usage/page.md: restapi.md#nowhere names a heading that is not there',
      'usage/page.md: missing.md names a page that is not there',
      'usage/page.md: #gone is no heading of the page',
    ])
  })

  it('includes a file from a marker on, and the first sections of it only', () => {
    const files: Record<string, string> = {
      '../README.md': 'before\n<!-- docs-start -->\n\nafter\n',
      '../CHANGELOG.md': '# Changelog\n\n## [1]\n\none\n\n## [2]\n\ntwo\n\n## [3]\n\nthree\n',
    }
    const include = (path: string) => files[path]
    expect(convertMyst('```{include} ../README.md\n:start-after: <!-- docs-start -->\n```\n', { ...base, file: 'index.md', include }).body).toBe('after\n')
    const limited = convertMyst('```{include} ../CHANGELOG.md\n```\n', { ...base, file: 'changelog.md', include, includeSections: 2 })
    expect(limited.body).toContain('two')
    expect(limited.body).not.toContain('three')
  })

  it('takes the text of a generated directive from the generator, and reports one it has none for', () => {
    const made = convertMyst('```{parameter-glossary}\n```\n', { ...base, generated: name => name === 'parameter-glossary' ? '### a\n\ntext\n' : undefined })
    expect(made.body).toBe('### a\n\ntext\n')
    const missing = convertMyst('```{autodoc2-object} wetterdienst.x\nrender_plugin = "myst"\n```\n', { ...base, generated: () => undefined })
    expect(missing.problems).toEqual(['usage/page.md: {autodoc2-object} has no generated page'])
  })

  it('resolves a {ref} through the label that stands before a heading', () => {
    const labels = new Map([['the-label', { file: 'usage/restapi.md', anchor: 'errors' }]])
    const result = convertMyst('see {ref}`text <the-label>` and\n\n(the-label)=\n', { ...base, labels })
    expect(result.body).toContain('see [text](/docs/usage/restapi#errors) and')
    expect(result.body).not.toContain('(the-label)=')
  })

  it('describes a page by its first paragraph before the first section', () => {
    expect(convertMyst('# T\n\nThe [first](a.md) `one`.\nStill it.\n\nSecond.\n\n## S\n\nNo.\n', base).description).toBe('The first one. Still it.')
    expect(convertMyst('# T\n\n## S\n\nNo.\n', base).description).toBe('')
  })
})

describe('resolvePath', () => {
  it('resolves against the page and keeps the `..` that leaves docs/', () => {
    expect(resolvePath('usage/restapi.md', '../data/parameters.md')).toBe('data/parameters.md')
    expect(resolvePath('index.md', '../README.md')).toBe('../README.md')
    expect(resolvePath('usage/a.md', '../../CHANGELOG.md')).toBe('../CHANGELOG.md')
    expect(resolvePath('a.md', '../../x.md')).toBe('../../x.md')
  })
})

describe('build', () => {
  it('numbers the tree for the order and leaves the numbers out of the route', () => {
    expect(routeOfTree('2.data/2.provider/1.dwd/1.observation/1.daily.md')).toBe('/docs/data/provider/dwd/observation/daily')
    expect(routeOfTree('4.changelog.md')).toBe('/docs/changelog')
  })

  it('builds the five pages of the tree from docs/ with every link and term resolved, and writes the .md and llms files', () => {
    const root = mkdtempSync(join(tmpdir(), 'docs-proto-'))
    try {
      const { pages, problems } = buildDocs(root)
      expect(problems).toEqual([])
      expect(pages.map(page => page.route)).toEqual(PAGES.map(page => routeOfTree(page.tree)))
      for (const page of pages) {
        const md = join(root, '.docs-proto', 'md', `${page.route.slice('/docs/'.length)}.md`)
        expect(existsSync(md)).toBe(true)
        // the .md is plain Markdown: no MDC, no MyST
        const text = readFileSync(md, 'utf8')
        expect(text.startsWith(`# ${page.title}\n`)).toBe(true)
        expect(text).not.toMatch(/^::[a-z]/m)
        expect(text).not.toMatch(/\{(term|ref|toctree|autodoc2-object)\}/)
      }
      const index = readFileSync(join(root, '.docs-proto', 'llms', 'llms.txt'), 'utf8')
      for (const page of pages)
        expect(index).toContain(`${page.route}.md)`)
      expect(readFileSync(join(root, '.docs-proto', 'llms', 'llms-full.txt'), 'utf8')).toContain('# Parameters')
    }
    finally {
      rmSync(root, { recursive: true, force: true })
    }
  })

  it('writes llms.txt as an index with one line a page, and llms-full.txt as the pages one after the other', () => {
    const pages = [
      { file: 'a.md', route: '/docs/a', title: 'A', description: 'About a.', body: 'Body a.\n', problems: [] },
      { file: 'b.md', route: '/docs/b', title: 'B', description: '', body: 'Body b.\n', problems: [] },
    ]
    const index = llmsIndex(pages)
    expect(index).toMatch(/^# Wetterdienst\n\n> /)
    expect(index).toContain('- [A](https://wetterdienst.eobs.org/docs/a.md): About a.\n- [B](https://wetterdienst.eobs.org/docs/b.md)\n')
    expect(llmsFull(pages)).toBe('<!-- https://wetterdienst.eobs.org/docs/a.md -->\n\n# A\n\nBody a.\n\n\n---\n\n<!-- https://wetterdienst.eobs.org/docs/b.md -->\n\n# B\n\nBody b.\n')
  })

  it('cuts a page into the sections the search leads to, with the anchor of each', () => {
    const sections = searchSections([{ file: 'a.md', route: '/docs/a', title: 'A', description: '', body: 'Intro text.\n\n## One\n\nFirst.\n\n```bash\n## not a heading\n```\n\n## One\n\nAgain.\n', problems: [] }])
    expect(sections.map(section => [section.to, section.heading])).toEqual([['/docs/a', 'A'], ['/docs/a#one', 'One'], ['/docs/a#one-1', 'One']])
    expect(sections[0]!.text).toBe('Intro text.')
  })
})
