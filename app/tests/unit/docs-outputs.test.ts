import { mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { convertMyst } from '../../modules/docs/convert'
import { outputLookup, readOutputs } from '../../modules/docs/outputs'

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
      '┌───┐',
      '│ a │',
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
