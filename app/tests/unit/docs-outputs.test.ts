import { mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { buildDocs } from '../../modules/docs/build'
import { cellHash, convertMyst } from '../../modules/docs/convert'
import { MAX_FILE_BYTES, MAX_IMAGE_CHARS, MAX_OUTPUT_CHARS, MAX_OUTPUT_LINES, outputLookup, readOutputs, shownOutput } from '../../modules/docs/outputs'

// The recorded outputs of the code cells and their splicing into the pages (GH-3419). The recording is held by
// tests/test_docs_samples.py with cells that call no provider; this holds the reading, with a fixture of what it writes.

const FIXTURE = new URL('../fixtures/docs-outputs.json', import.meta.url).pathname

const PAGE = [
  '# Page',
  '',
  '```{code-cell}',
  'print(1)',
  '```',
  '',
  '```{code-cell}',
  'edited = True',
  '```',
  '',
  '```{code-cell} ipython3',
  'print(1)',
  '```',
  '',
  '```{code-cell} bash',
  'print(1)',
  '```',
  '',
  '```{code-cell}',
  'unrecorded = 1',
  '```',
  '',
].join('\n')

describe('readOutputs', () => {
  it('reads the document the recording writes', () => {
    const { document, problem } = readOutputs(FIXTURE)
    expect(problem).toBeUndefined()
    expect(document?.version).toBe(1)
    expect(document?.pages['usage/page.md']).toHaveLength(4)
  })

  it('says nothing of a file that is not there (the build has no recording yet), and names one that is no recording', () => {
    expect(readOutputs('/no/such/outputs.json')).toEqual({})
    const dir = mkdtempSync(join(tmpdir(), 'docs-outputs-'))
    try {
      writeFileSync(join(dir, 'a.json'), '{"version": 2, "pages": {}}')
      writeFileSync(join(dir, 'b.json'), 'not json')
      expect(readOutputs(join(dir, 'a.json')).problem).toContain('no document of version 1')
      expect(readOutputs(join(dir, 'b.json')).problem).toContain('cannot be read')
    }
    finally {
      rmSync(dir, { recursive: true, force: true })
    }
  })
})

describe('splicing the outputs into the cells', () => {
  const base = { file: 'usage/page.md', routeOf: () => undefined }
  const lookup = () => outputLookup(readOutputs(FIXTURE).document)

  it('puts the recorded output after the cell whose code it was recorded for', () => {
    const outputs = lookup()
    const body = convertMyst(PAGE, { ...base, cellOutput: outputs }).body
    // the first cell: its output; the second: edited since (stale) and the third: recorded as failed, so code alone;
    // the fourth is a bash cell with the number the recording gave it, and its output has a fence in it, so the block has four backticks
    expect(body).toBe([
      '```python',
      'print(1)',
      '```',
      '',
      '```text [Output]',
      '1',
      '```',
      '',
      '```python',
      'edited = True',
      '```',
      '',
      '```python',
      'print(1)',
      '```',
      '',
      '```bash',
      'print(1)',
      '```',
      '',
      '````text [Output]',
      '+---+',
      '| a |',
      '```',
      'fenced',
      '```',
      '````',
      '',
      '```python',
      'unrecorded = 1',
      '```',
      '',
    ].join('\n'))
    expect(outputs.stats).toEqual({ shown: 2, stale: 1, failed: 1 })
  })

  it('shows no output where there is no recording, and the same code in the .md', () => {
    const none = convertMyst(PAGE, { ...base, cellOutput: outputLookup(undefined) }).body
    expect(none).not.toContain('[Output]')
    expect(none).toContain('```python\nprint(1)\n```')
    expect(convertMyst(PAGE, { ...base, target: 'gfm', cellOutput: lookup() }).body).toContain('```text [Output]\n1\n```')
  })

  it('counts the cells of a page whatever their language, so that a cell is found by its number', () => {
    const lookupOf = (hash: string) => outputLookup({ version: 1, pages: { 'usage/page.md': [{ index: 1, line: 1, hash, output: 'second', error: null }] } })
    const page = '```{code-cell} bash\nls\n```\n\n```{code-cell}\nprint(1)\n```\n'
    expect(convertMyst(page, { ...base, cellOutput: lookupOf('d287bb7f9d15abdc') }).body).toContain('second')
    expect(convertMyst(page, { ...base, cellOutput: lookupOf('0000000000000000') }).body).not.toContain('second')
  })
})

describe('the charts a cell wrote', () => {
  const base = { file: 'usage/page.md', routeOf: () => undefined }
  const page = '```{code-cell}\nprint(1)\n```\n'
  const chart = { name: 'chart.svg', svg: '<svg xmlns="http://www.w3.org/2000/svg"><g clip-path="url(#a)"><path d="M0 0" aria-label="t &lt; 1"/><text>a &amp; b</text></g></svg>' }
  const lookupOf = (images: unknown, hash = 'd287bb7f9d15abdc') =>
    outputLookup({ version: 1, pages: { 'usage/page.md': [{ index: 0, line: 1, hash, output: '', error: null, images: images as never }] } })

  it('puts a chart after the cell that wrote it, and none after a cell that was edited since', () => {
    const cellImages = (lookup: ReturnType<typeof outputLookup>) => (file: string, index: number, hash: string) =>
      lookup.images(file, index, hash).map(image => ({ name: image.name, src: `/docs-outputs/${image.name}` }))
    expect(convertMyst(page, { ...base, cellImages: cellImages(lookupOf([chart])) }).body)
      .toBe('```python\nprint(1)\n```\n\n![Chart chart.svg, drawn by the code above](/docs-outputs/chart.svg)\n')
    expect(convertMyst(page, { ...base, cellImages: cellImages(lookupOf([chart], '0000000000000000')) }).body).not.toContain('![')
  })

  it('takes only a plain SVG: nothing that runs or loads where the file is opened by itself', () => {
    const images = (entry: unknown) => lookupOf([entry]).images('usage/page.md', 0, 'd287bb7f9d15abdc')
    expect(images(chart)).toEqual([chart])
    for (const svg of ['<svg><script>x()</script></svg>', '<svg onload="x()"/>', '<svg><a href="https://example.org"/></svg>', '<svg><image xlink:href="//example.org/x"/></svg>', '<svg><foreignObject/></svg>', '<html/>', '<svg xmlns:x="http://www.w3.org/2000/svg"><x:script>x()</x:script></svg>', '<svg><a><set attributeName="href" to="java&#115;cript:x()"/></a></svg>', '<svg><style>@import url(//example.org/x.css);</style></svg>', '<svg><path style="fill:red"/></svg>', '<svg><path fill="url(//example.org/x)"/></svg>', '<svg><!-- c --></svg>', '<svg><rect mask="x"/></svg>', '<svg><rect fill="\\75rl(http://example.org/x)"/></svg>', '<svg><rect fill="image-set(\'//example.org/x\' 1x)"/></svg>', '<svg><![CDATA[x]]></svg>', '<svg><path d=x onload=y></svg>', `<svg>${'x'.repeat(MAX_IMAGE_CHARS)}</svg>`])
      expect(images({ name: 'chart.svg', svg })).toEqual([])
    expect(images({ name: '../chart.svg', svg: chart.svg })).toEqual([])
    expect(images(null)).toEqual([])
  })
})

describe('the file as data another job wrote', () => {
  const read = (text: string) => {
    const dir = mkdtempSync(join(tmpdir(), 'docs-outputs-'))
    try {
      writeFileSync(join(dir, 'a.json'), text)
      return readOutputs(join(dir, 'a.json'))
    }
    finally {
      rmSync(dir, { recursive: true, force: true })
    }
  }

  it('is not read above the size limit', () => {
    expect(read(`{"version": 1, "pages": {}, "x": "${'x'.repeat(MAX_FILE_BYTES)}"}`).problem).toContain('larger than')
  })

  it('leaves out what is not a cell, and keeps the others', () => {
    const cells = [null, 'text', { index: '0', hash: 'h', output: 'o', error: null }, { index: 0, hash: 'h', output: 5, error: null }, { index: 1, hash: 'h', output: 'o', error: {} }, { index: 2, hash: 'h', output: 'o', error: null }]
    const { document } = read(JSON.stringify({ version: 1, pages: { 'a.md': cells, 'b.md': 'no list' } }))
    expect(document?.pages).toEqual({ 'a.md': [cells[5]], 'b.md': [] })
    expect(read('null').problem).toContain('no document')
    // a page named like a property of every object is none
    expect(outputLookup(document)('constructor', 0, 'h')).toBeUndefined()
  })

  it('takes the control characters out and cuts a long output, saying so', () => {
    expect(shownOutput('a\r\nb\rc\u001B[31md\u0000')).toBe('a\nb\ncd')
    const many = Array.from({ length: MAX_OUTPUT_LINES + 3 }, (_, i) => `${i}`).join('\n')
    expect(shownOutput(many).split('\n')).toHaveLength(MAX_OUTPUT_LINES + 1)
    expect(shownOutput(many).endsWith('… (3 more lines)')).toBe(true)
    expect(shownOutput('x'.repeat(MAX_OUTPUT_CHARS + 1))).toBe(`${'x'.repeat(MAX_OUTPUT_CHARS)}\n… (output cut)`)
    // a table is cut between two of its rows
    const row = 'r'.repeat(300)
    const table = shownOutput(Array.from({ length: 40 }).fill(row).join('\n')).split('\n')
    expect(table.at(-1)).toBe('… (output cut)')
    expect(table.slice(0, -1).every(line => line === row)).toBe(true)
  })
})

describe('the outputs in a build', () => {
  it('are on the page and in its Markdown, and neither searched nor its description', async () => {
    const root = mkdtempSync(join(tmpdir(), 'docs-outputs-build-'))
    try {
      const docs = join(root, 'docs')
      mkdirSync(docs)
      writeFileSync(join(docs, 'index.md'), '# Home\n\n## Section\n\n```{code-cell}\nprint("x")\n```\n')
      const outputs = join(root, 'outputs.json')
      writeFileSync(outputs, JSON.stringify({ version: 1, pages: { 'index.md': [{ index: 0, hash: cellHash(['print("x")']), output: 'zzyzx <script>', error: null }] } }))
      const { stats } = await buildDocs({ root, env: { WD_DOCS_DIR: docs, WD_DOCS_GENERATED: join(root, 'none'), WD_DOCS_OUTPUTS: outputs } })
      expect(stats.cellsShown).toBe(1)
      const read = (...parts: string[]) => readFileSync(join(root, '.docs-build', ...parts), 'utf8')
      expect(read('public', 'docs.md')).toContain('```text [Output]\nzzyzx <script>\n```')
      expect(readdirSync(join(root, '.docs-build', 'content'), { recursive: true }).map(String).filter(name => name.endsWith('.md')).map(name => read('content', name)).join('')).toContain('zzyzx')
      expect(read('public', 'docs-search.json')).not.toContain('zzyzx')
      expect(read('llms', 'docs-pages.json')).not.toContain('zzyzx')
    }
    finally {
      rmSync(root, { recursive: true, force: true })
    }
  }, 60_000)
})
