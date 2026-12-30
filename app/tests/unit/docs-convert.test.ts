import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'
import { captionOf, cellHash, convertMyst, README_ICON, resolvePath, sectionOf, shiftHeadings } from '../../modules/docs/convert'
import { closesFence, fenceOf, headingOf } from '../../modules/docs/lines'

// The conversion of MyST into what the app renders and the `.md` serves (GH-3419), and the ids the link check holds links to. The
// converter is pure, so each rule is a few lines of Markdown.

const ROUTES: Record<string, string> = {
  'usage/restapi.md': '/docs/usage/restapi',
  'data/parameters.md': '/docs/data/parameters',
  'library/core.md': '/docs/library/core',
}
const base = {
  file: 'usage/page.md',
  routeOf: (file: string) => ROUTES[file],
}

describe('the live example (GH-5175)', () => {
  const source = '# T\n\n<!-- live-estimate summary -->\n\n| a |\n| - |\n| 1 |\n\n<!-- /live-estimate -->\n\nAfter.\n'

  it('is the component in the app, without the table, and the table in the .md', () => {
    expect(convertMyst(source, base).body).toBe('::docs-live-estimate{mode="summary"}\n::\n\nAfter.\n')
    const gfm = convertMyst(source, { ...base, target: 'gfm' })
    expect(gfm.body).toContain('| a |')
    expect(gfm.body).not.toContain('live-estimate')
    expect(gfm.problems).toEqual([])
  })

  it.each([
    ['<!-- live-estimate summary -->\n\nno end'],
    ['<!-- /live-estimate -->'],
    ['<!-- live-estimate other -->'],
    ['<!--live-estimate summary-->'],
    ['<!-- example -->\n<!-- live-estimate summary -->\n<!-- /live-estimate -->\n<!-- /example -->'],
  ])('tells a mark that is wrong: %j', (text) => {
    for (const target of ['mdc', 'gfm'] as const) {
      const result = convertMyst(text, { ...base, target })
      expect(result.problems.length, `${target}: ${text}`).toBeGreaterThan(0)
    }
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

  it('makes the list between the parameter marks a block of the app, and drops the marks from the `.md`', () => {
    const source = '# T\n\n<!-- parameters -->\n\n- **`a`** \u00B7 text\n\n<!-- /parameters -->\n'
    expect(convertMyst(source, base).body).toBe('::div{.docs-parameters}\n\n- **`a`** \u00B7 text\n\n::\n')
    expect(convertMyst(source, { ...base, target: 'gfm' }).body).toBe('- **`a`** \u00B7 text\n')
  })

  it('says so where the parameter marks do not alternate or the list is not closed', () => {
    const problems = (source: string) => convertMyst(source, base).problems.length
    expect(problems('# T\n\n<!-- parameters -->\n\ntext\n')).toBe(1)
    expect(problems('# T\n\ntext\n\n<!-- /parameters -->\n')).toBe(1)
    expect(problems('# T\n\n<!-- parameters -->\n\n<!-- parameters -->\n\n<!-- /parameters -->\n')).toBe(1)
  })

  it('keeps the caption of each toctree with its entries, in order, a `Title <path>` entry as written, and none where there is none', () => {
    const source = [
      '# T',
      '',
      '```{toctree}',
      ':hidden:',
      ':caption: Run and fix',
      '',
      'docker.md',
      'Choose your surface <usage/index.md>',
      '```',
      '',
      '```{toctree}',
      ':hidden:',
      '',
      'plain.md',
      '```',
      '',
      '```{toctree}',
      '---',
      'caption: "Quoted: caption"',
      'maxdepth: 1',
      '---',
      'other.md',
      '```',
      '',
    ].join('\n')
    const result = convertMyst(source, base)
    expect(result.toctrees).toEqual([
      { caption: 'Run and fix', section: null, entries: ['docker.md', 'Choose your surface <usage/index.md>'] },
      { caption: null, section: null, entries: ['plain.md'] },
      { caption: 'Quoted: caption', section: null, entries: ['other.md'] },
    ])
    // the flat list of every entry is as it was
    expect(result.toctree).toEqual(['docker.md', 'Choose your surface <usage/index.md>', 'plain.md', 'other.md'])
  })

  it('reads a caption from the options of a toctree', () => {
    expect(captionOf([':hidden:', ':caption: Get started'])).toBe('Get started')
    expect(captionOf([':caption:   Spaced out  '])).toBe('Spaced out')
    expect(captionOf(['caption: Yaml'])).toBe('Yaml')
    expect(captionOf([':caption:'])).toBeNull()
    expect(captionOf([':hidden:', ':maxdepth: 2'])).toBeNull()
  })

  it('reads the section of a toctree, the part of the documentation its group belongs to', () => {
    expect(sectionOf([':hidden:', ':caption: Tools', ':section: Web app'])).toBe('Web app')
    expect(sectionOf(['section: Library & API'])).toBe('Library & API')
    expect(sectionOf([':section:'])).toBeNull()
    expect(sectionOf([':caption: Tools'])).toBeNull()
    const result = convertMyst('```{toctree}\n:caption: Tools\n:section: Web app\n\nforecast.md\n```\n', base)
    expect(result.toctrees).toEqual([{ caption: 'Tools', section: 'Web app', entries: ['forecast.md'] }])
  })

  it('takes the title from the first line only, not from a comment of a code block', () => {
    expect(convertMyst('Text\n\n```bash\n# a comment\n```\n', base).title).toBe('')
    expect(convertMyst('# Title\n\n## S\n', base).title).toBe('Title')
  })

  it('makes a callout of an admonition: MDC for the page, a quote for the .md', () => {
    const source = '# T\n\n```{note}\nSomething `code`.\n```\n\n```{warning}\nCareful.\n```\n\n::::{note}\nColons.\n::::\n'
    expect(convertMyst(source, base).body).toBe('::note\nSomething `code`.\n::\n\n::warning\nCareful.\n::\n\n::note\nColons.\n::\n')
    expect(convertMyst(source, { ...base, target: 'gfm' }).body).toContain('> **Note**\n>\n> Something `code`.')
  })

  it('makes a callout of a GitHub alert, as the README writes them', () => {
    const source = '> [!WARNING]\n> This is a work in progress!\n> Pin the version.\n\nAfter.\n'
    expect(convertMyst(source, base).body).toBe('::warning\nThis is a work in progress!\nPin the version.\n::\n\nAfter.\n')
    expect(convertMyst('> a quote\n> [!NOTE] inside\n', base).body).toBe('> a quote\n> [!NOTE] inside\n')
  })

  it('turns a code cell into a block of its language and drops its options', () => {
    const source = '# T\n\n```{code-cell} ipython3\n---\nmystnb:\n  number_source_lines: true\n---\nprint(1)\n```\n\n```{code-cell} bash\nls\n```\n'
    expect(convertMyst(source, base).body).toBe('```python\nprint(1)\n```\n\n```bash\nls\n```\n')
  })

  it('leaves a plain code block and what is in a code span alone', () => {
    const source = '# T\n\n```bash\n{term}`x` [a](b.md)\n```\n\nand `{term}` `x` in code\n'
    expect(convertMyst(source, base).body).toContain('{term}`x` [a](b.md)')
    expect(convertMyst(source, base).body).toContain('and `{term}` `x` in code')
  })

  it('keeps the blank lines of a code block', () => {
    expect(convertMyst('```python\na = 1\n\n\nb = 2\n```\n', base).body).toBe('```python\na = 1\n\n\nb = 2\n```\n')
  })

  it('links a term to its entry of the glossary page, and reports one that has none', () => {
    const terms = new Set(['wind_speed_mean'])
    const ok = convertMyst('| {term}`wind_speed_mean` |\n', { ...base, terms })
    expect(ok.body).toContain('[`wind_speed_mean`](/docs/data/parameters#wind_speed_mean)')
    expect(ok.problems).toEqual([])
    const bad = convertMyst('{term}`nothing`\n', { ...base, terms })
    expect(bad.problems).toEqual(['usage/page.md: {term}`nothing` is no entry of the glossary'])
  })

  it('resolves a link to a page of the app, to the repository, and to the source of the page in the repository where the page is not served', () => {
    const anchors = new Map([['usage/restapi.md', ['errors']], ['usage/other.md', []], ['usage/page.md', ['here']]])
    const result = convertMyst(
      '[a](restapi.md#errors) [b](../../README.md) [c](other.md) [d](#here) [e](https://example.org/x.md)\n',
      { ...base, anchorsOf: file => anchors.get(file) },
    )
    expect(result.body).toBe('[a](/docs/usage/restapi#errors) [b](https://github.com/earthobservations/wetterdienst/blob/main/README.md) [c](https://github.com/earthobservations/wetterdienst/blob/main/docs/usage/other.md) [d](#here) [e](https://example.org/x.md)\n')
    expect(result.problems).toEqual([])
  })

  it('keeps a link to a page of Read the Docs in the app, where the app has the page (the README that the home page includes links there)', () => {
    const routes: Record<string, string> = { ...ROUTES, 'index.md': '/docs', 'usage/quickstart.md': '/docs/usage/quickstart', 'contribution/index.md': '/docs/contribution', 'data/provider/dwd/alerts/index.md': '/docs/data/provider/dwd/alerts' }
    const convert = (href: string) => convertMyst(`[x](${href})\n`, { ...base, routeOf: file => routes[file] }).body
    // a page, with and without its anchor, of the latest and the stable version
    expect(convert('https://wetterdienst.readthedocs.io/en/latest/usage/quickstart.html')).toBe('[x](/docs/usage/quickstart)\n')
    expect(convert('https://wetterdienst.readthedocs.io/en/stable/usage/restapi.html#mcp-endpoint')).toBe('[x](/docs/usage/restapi#mcp-endpoint)\n')
    // a folder, by its index and by its address, and the root
    expect(convert('https://wetterdienst.readthedocs.io/en/latest/data/provider/dwd/alerts/index.html')).toBe('[x](/docs/data/provider/dwd/alerts)\n')
    expect(convert('https://wetterdienst.readthedocs.io/en/latest/contribution/')).toBe('[x](/docs/contribution)\n')
    expect(convert('https://wetterdienst.readthedocs.io/en/latest/')).toBe('[x](/docs)\n')
    expect(convert('https://wetterdienst.readthedocs.io/')).toBe('[x](/docs)\n')
    expect(convert('http://wetterdienst.readthedocs.io/en/latest/usage/quickstart.html')).toBe('[x](/docs/usage/quickstart)\n')
    // not a page the app has, not a page at all, another host or another project of Read the Docs: left as written
    for (const href of [
      'https://wetterdienst.readthedocs.io/en/latest/usage/missing.html',
      'https://wetterdienst.readthedocs.io/en/latest/_static/x.css',
      'https://wetterdienst.readthedocs.io/en/latest/?badge=latest',
      'https://wetterdienst.readthedocs.io/en/latest',
      'https://wetterdienst.readthedocs.io/de/latest/usage/quickstart.html',
      'https://other.readthedocs.io/en/latest/usage/quickstart.html',
      'https://notwetterdienst.readthedocs.io/en/latest/usage/quickstart.html',
    ])
      expect(convert(href), href).toBe(`[x](${href})\n`)
  })

  it('keeps a link to the documentation by its address in the app, where the path is a page of docs/ (the README that the home page includes links there)', () => {
    const routes: Record<string, string> = { ...ROUTES, 'index.md': '/docs', 'usage/quickstart.md': '/docs/usage/quickstart', 'contribution/index.md': '/docs/contribution', 'data/provider/dwd/alerts/index.md': '/docs/data/provider/dwd/alerts' }
    const convert = (href: string) => convertMyst(`[x](${href})\n`, { ...base, routeOf: file => routes[file] }).body
    expect(convert('https://wetterdienst.eobs.org/docs/usage/quickstart')).toBe('[x](/docs/usage/quickstart)\n')
    expect(convert('https://wetterdienst.eobs.org/docs/usage/restapi#mcp-endpoint')).toBe('[x](/docs/usage/restapi#mcp-endpoint)\n')
    // a folder by its address, with and without the slash, and the root
    expect(convert('https://wetterdienst.eobs.org/docs/data/provider/dwd/alerts')).toBe('[x](/docs/data/provider/dwd/alerts)\n')
    expect(convert('https://wetterdienst.eobs.org/docs/contribution/')).toBe('[x](/docs/contribution)\n')
    expect(convert('https://wetterdienst.eobs.org/docs')).toBe('[x](/docs)\n')
    expect(convert('http://wetterdienst.eobs.org/docs/usage/quickstart#a')).toBe('[x](/docs/usage/quickstart#a)\n')
    // not a page of docs/ (Swagger UI is the REST API's own), not a page at all, or another host: left as written
    for (const href of [
      'https://wetterdienst.eobs.org/docs/rest-api/reference',
      'https://wetterdienst.eobs.org/docs/usage/missing',
      'https://wetterdienst.eobs.org/docsx',
      'https://wetterdienst.eobs.org/stripes',
      'https://other.eobs.org/docs/usage/quickstart',
    ])
      expect(convert(href), href).toBe(`[x](${href})\n`)
  })

  it('reads `docs:` as a link from the root of docs/, which is how the generator names a page', () => {
    const anchors = new Map([['library/core.md', ['wetterdienstcoreinterpolate']]])
    const ok = convertMyst('see [`interpolate`](docs:library/core.md#wetterdienstcoreinterpolate)\n', { ...base, anchorsOf: file => anchors.get(file) })
    expect(ok.body).toBe('see [`interpolate`](/docs/library/core#wetterdienstcoreinterpolate)\n')
    expect(ok.problems).toEqual([])
    const bad = convertMyst('[x](docs:library/core.md#nowhere)\n', { ...base, anchorsOf: file => anchors.get(file) })
    expect(bad.problems).toEqual(['usage/page.md: docs:library/core.md#nowhere names a heading that is not there'])
  })

  it('fails the check for a relative link that is no page: a label, or a page without its `.md`', () => {
    const result = convertMyst('[a](filter-by-region) [b](restapi#errors)\n', base)
    expect(result.problems).toEqual([
      'usage/page.md: filter-by-region is no page of the documentation',
      'usage/page.md: restapi#errors is no page of the documentation',
    ])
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

  it('draws the README\'s icon from the app\'s own file, which GitHub and PyPI read in the repository', () => {
    expect(convertMyst(`<img src="${README_ICON}" alt=""/>\n`, base).body).toBe('<img src="/icon.svg" alt=""/>\n')
    const repository = fileURLToPath(new URL('../../../', import.meta.url))
    expect(readFileSync(`${repository}README.md`, 'utf-8')).toContain(README_ICON)
    expect(readFileSync(`${repository}assets/icon.svg`, 'utf-8')).toBe(readFileSync(`${repository}app/public/icon.svg`, 'utf-8'))
  })

  it('loads no image of another host: a badge is its alt text, a lone image a link', () => {
    const result = convertMyst('[![DOI](https://zenodo.org/badge/1.svg)](https://zenodo.org/badge/latestdoi/1) and ![chart](https://example.org/c.png)\n', base)
    expect(result.body).toBe('[DOI](https://zenodo.org/badge/latestdoi/1) and [chart](https://example.org/c.png)\n')
    const html = '<a href="https://jb.gg/x"><img src="https://resources.jetbrains.com/j.svg" alt="JetBrains logo" width="224"/></a> <img src="https://wetterdienst.eobs.org/stripes.svg" alt="own"/> <img src="/a.png" alt="local"/>\n'
    expect(convertMyst(html, base).body).toBe('<a href="https://jb.gg/x">JetBrains logo</a> <img src="https://wetterdienst.eobs.org/stripes.svg" alt="own"/> <img src="/a.png" alt="local"/>\n')
  })

  it('includes a file from the marker the app starts at, else from `:start-after:`, and from a line', () => {
    const files: Record<string, string> = {
      '../README.md': 'before\n<!-- docs-start -->\nbadge\n<!-- docs-app-start -->\n\nafter\n',
      '../LICENSE.md': '# MIT License\n\ntext\n',
    }
    const include = (path: string) => files[path]
    const start = '```{include} ../README.md\n:start-after: <!-- docs-start -->\n```\n'
    expect(convertMyst(start, { ...base, file: 'index.md', include }).body).toBe('after\n')
    expect(convertMyst('```{include} ../README.md\n:start-after: <!-- docs-start -->\n```\n', { ...base, file: 'index.md', include: () => 'x\n<!-- docs-start -->\nbadge\nbody\n' }).body).toBe('badge\nbody\n')
    expect(convertMyst('```{include} ../LICENSE.md\n:start-line: 2\n```\n', { ...base, file: 'license.md', include }).body).toBe('text\n')
  })

  it('includes a part of a file, between `:start-after:` and `:end-before:`', () => {
    const include = () => 'lead\n\n## Example\n\nexample\n\n## Questions\n\nquestions\n'
    const part = (options: string) => convertMyst(`\`\`\`{include} ../a.md\n${options}\`\`\`\n`, { ...base, file: 'index.md', include }).body.trim()
    expect(part(':end-before: ## Example\n')).toBe('lead')
    expect(part(':start-after: ## Example\n:end-before: ## Questions\n')).toBe('example')
    expect(part(':start-after: ## Questions\n')).toBe('questions')
    // a reworded file must not bring the whole of it onto the page unnoticed
    const lost = convertMyst('```{include} ../a.md\n:start-after: ## Gone\n:end-before: ## Away\n```\n', { ...base, file: 'index.md', include })
    expect(lost.problems).toEqual(['index.md: {include} finds no "## Gone" for :start-after:', 'index.md: {include} finds no "## Away" for :end-before:'])
  })

  it('reads the links of an included file from the folder `docs/` with `:relative-docs:`', () => {
    const include = () => 'see [a](docs/usage/restapi.md) and <a href="docs/usage/restapi.md">b</a>\n'
    const result = convertMyst('```{include} ../README.md\n:relative-docs: docs/\n```\n', { ...base, file: 'index.md', include, anchorsOf: file => file === 'usage/restapi.md' ? [] : undefined })
    expect(result.body).toBe('see [a](/docs/usage/restapi) and <a href="usage/restapi.md">b</a>\n')
  })

  it('keeps the first sections of an included file', () => {
    const include = () => '# Changelog\n\n## [1]\n\none\n\n```bash\n## not a section\n```\n\n## [2]\n\ntwo\n\n## [3]\n\nthree\n'
    const limited = convertMyst('```{include} ../CHANGELOG.md\n```\n', { ...base, file: 'changelog.md', include, includeSections: 2 })
    expect(limited.body).toContain('two')
    expect(limited.body).toContain('## not a section')
    expect(limited.body).not.toContain('three')
  })

  it('takes the text of a generated directive from the generator, and reports one it has none for', () => {
    const made = convertMyst('```{parameter-glossary}\n```\n', { ...base, generated: name => name === 'parameter-glossary' ? '### a\n\ntext {term}`x`\n' : undefined, terms: new Set(['x']) })
    expect(made.body).toBe('### a\n\ntext [`x`](/docs/data/parameters#x)\n')
    const missing = convertMyst('```{autodoc2-object} wetterdienst.x\nrender_plugin = "myst"\n```\n', { ...base, generated: () => undefined })
    expect(missing.problems).toEqual(['usage/page.md: {autodoc2-object} wetterdienst.x has no generated page'])
  })

  it('puts the headings of a generated object below the heading it stands under', () => {
    const generated = () => '## wetterdienst.x\n\n### wetterdienst.x.f\n\n```python\n## a comment\n```\n'
    const under = (heading: string) => convertMyst(`${heading}\n\n\`\`\`{autodoc2-object} wetterdienst.x\n\`\`\`\n`, { ...base, generated }).body
    expect(under('# Core')).toContain('## wetterdienst.x\n\n### wetterdienst.x.f\n')
    expect(under('### Observation')).toContain('\n#### wetterdienst.x\n\n##### wetterdienst.x.f\n')
    expect(under('##### Deep')).toContain('\n###### wetterdienst.x\n\n###### wetterdienst.x.f\n')
    expect(under('### Observation')).toContain('## a comment')
    expect(shiftHeadings('## a\n', 0)).toBe('## a\n')
  })

  it('says how many headings of the body come before each label, the title not counted, and takes the marks out', () => {
    const result = convertMyst('# Title\n\n## One\n\n(first)=\n## Two\n\n```bash\n# not a heading\n```\n\n(second)=\n### Three\n', base)
    expect(result.labels).toEqual([{ name: 'first', before: 1 }, { name: 'second', before: 2 }])
    expect(result.body).toBe('## One\n\n## Two\n\n```bash\n# not a heading\n```\n\n### Three\n')
  })

  it('resolves a {ref} through the label that stands before a heading', () => {
    const labels = new Map([['the-label', { file: 'usage/restapi.md', anchor: 'errors' }]])
    const result = convertMyst('see {ref}`text <the-label>` and\n\n(the-label)=\n', { ...base, labels })
    expect(result.body).toContain('see [text](/docs/usage/restapi#errors) and')
    expect(result.body).not.toContain('(the-label)=')
  })

  it('describes a page by its first paragraph before the first section, not by a callout', () => {
    expect(convertMyst('# T\n\nThe [first](restapi.md) `one`.\nStill it.\n\nSecond.\n\n## S\n\nNo.\n', base).description).toBe('The first one. Still it.')
    expect(convertMyst('# T\n\n```{warning}\nCareful.\n```\n\nThe text.\n', base).description).toBe('The text.')
    expect(convertMyst('# T\n\n## S\n\nNo.\n', base).description).toBe('')
  })

  it('keeps the underscores and asterisks of names in a description, and drops the marks of code and emphasis (GH-5056)', () => {
    const describe = (paragraph: string) => convertMyst(`# T\n\n${paragraph}\n`, base).description
    expect(describe('Filter by `station_id` or station_id, see [the `wmo_id`](restapi.md).')).toBe('Filter by station_id or station_id, see the wmo_id.')
    expect(describe('Both **bold** and *this*, __that__ and _the other_, ***both***.')).toBe('Both bold and this, that and the other, both.')
    expect(describe('Say **a `raw:*` token** and 2 * 3 \\_kept\\_.')).toBe('Say a raw:* token and 2 * 3 _kept_.')
  })
})

describe('the variants of an example (`<!-- tabs -->`, GH-5029)', () => {
  const PYTHON = '**Python**\n\nNo server.\n\n```python\nrequest\n```'
  const REST = '**REST**\n\n```bash\ncurl x\n```'
  const block = (...variants: string[]) => `# T\n\n<!-- tabs -->\n\n${variants.join('\n\n')}\n\n<!-- /tabs -->\n`

  it('are tabs of the app, each with its label, and one after the other in the `.md`', () => {
    const made = convertMyst(block(PYTHON, REST), base)
    expect(made.problems).toEqual([])
    expect(made.body).toBe(`::docs-tabs{tabs="python rest" block="1"}\n:::docs-tab{name="python"}\n${PYTHON}\n:::\n:::docs-tab{name="rest"}\n${REST}\n:::\n::\n`)
    expect(convertMyst(block(PYTHON, REST), { ...base, target: 'gfm' }).body).toBe(`${PYTHON}\n\n${REST}\n`)
  })

  it('nest one level deeper inside a part of a page', () => {
    const made = convertMyst(`# T\n\n<!-- example -->\n\n<!-- tabs -->\n\n${PYTHON}\n\n${REST}\n\n<!-- /tabs -->\n\n<!-- /example -->\n`, base)
    expect(made.problems).toEqual([])
    expect(made.body).toContain('::div{.docs-example}\n')
    expect(made.body).toContain(':::docs-tabs{tabs="python rest" block="1"}\n::::docs-tab{name="python"}\n')
  })

  it('hide no heading after them from a label, inside a part of a page too', () => {
    const made = convertMyst(`# T\n\n<!-- example -->\n\n## Example\n\n<!-- tabs -->\n\n${PYTHON}\n\n${REST}\n\n<!-- /tabs -->\n\n<!-- /example -->\n\n## Second\n\n(here)=\n## Third\n`, base)
    expect(made.labels).toEqual([{ name: 'here', before: 2 }])
  })

  it('take a `{code-cell}`, with its recorded output', () => {
    const cell = '**Python**\n\n```{code-cell}\n1\n```'
    const made = convertMyst(block(cell, REST), { ...base, cellOutput: () => 'one' })
    expect(made.problems).toEqual([])
    expect(made.body).toContain('```python\n1\n```\n\n```text [Output]\none\n```')
  })

  it.each([
    ['is not closed', `# T\n\n<!-- tabs -->\n\n${PYTHON}\n`],
    ['is closed and not open', `# T\n\n${PYTHON}\n\n<!-- /tabs -->\n`],
    ['has one variant', block(PYTHON)],
    ['has a label there is not', block(PYTHON, '**Ruby**\n\n```ruby\nx\n```')],
    ['has a label twice', block(PYTHON, PYTHON)],
    ['has text before its first label', block('Text', PYTHON, REST)],
    ['has a variant without code', block(PYTHON, '**REST**\n\nAsk the server.')],
    ['has a heading', block(PYTHON, `${REST}\n\n## Inside`)],
    ['has a note', block(PYTHON, `${REST}\n\n\`\`\`{note}\nx\n\`\`\``)],
    ['has a GitHub alert', block(PYTHON, `${REST}\n\n> [!NOTE]\n> x`)],
    ['has HTML', block(PYTHON, `${REST}\n\n<details>`)],
    ['holds tabs', block(PYTHON, `${REST}\n\n<!-- tabs -->`)],
    ['has indented marks', `# T\n\n  <!-- tabs -->\n\n${PYTHON}\n\n${REST}\n\n  <!-- /tabs -->\n`],
    ['has marks without spaces', `# T\n\n<!--tabs-->\n\n${PYTHON}\n\n${REST}\n\n<!--/tabs-->\n`],
    ['has an indented label', block(PYTHON, REST, ' **MCP**\n\n```json\n{}\n```')],
    ['has an indented heading', block(PYTHON, `${REST}\n\n ## Inside`)],
    ['has an underlined heading', block(PYTHON, `${REST}\n\nInside\n------`)],
  ])('are a problem where the block %s', (_what, source) => {
    expect(convertMyst(source, base).problems).not.toEqual([])
  })

  it('leave a mark inside a code block alone', () => {
    const shown = '**MCP**\n\n````markdown\n<!-- /tabs -->\n**Ruby**\n````'
    expect(convertMyst(block(PYTHON, shown), base).problems).toEqual([])
    expect(convertMyst('# T\n\n```markdown\n<!-- tabs -->\n```\n', base).problems).toEqual([])
  })

  it('are no paragraph that describes the page, as the introduction of the home is', () => {
    expect(convertMyst(`${block(PYTHON, REST)}\nThe page.\n`, base).description).toBe('The page.')
    expect(convertMyst('# T\n\n<!-- intro -->\n\nThe home.\n\n<!-- /intro -->\n', base).description).toBe('The home.')
  })

  it('say so where a note stands in a part of a page', () => {
    expect(convertMyst('# T\n\n<!-- example -->\n\n```{note}\nx\n```\n\n<!-- /example -->\n', base).problems).toHaveLength(1)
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

describe('cellHash', () => {
  it('ignores the space at the ends of the lines and around the code', () => {
    expect(cellHash(['', 'a = 1  ', 'b = 2', ''])).toBe(cellHash(['a = 1', 'b = 2']))
    expect(cellHash(['a = 1', 'b = 2'])).not.toBe(cellHash(['a = 1', 'b = 3']))
  })

  it('is the hash tests/test_docs_samples.py makes of the same code', () => {
    expect(cellHash(['print(1)'])).toBe('d287bb7f9d15abdc')
  })
})
