import { readdirSync, readFileSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'

// Every read of the catalogue (the providers, a network's coverage, the glossary, the version) asks a failed GET once more under the rule of the other reads and not by ofetch's
// own default (GH-4981): it spreads `API_FETCH`, or `API_FETCH_FOR_PAGE` where a page is drawn from it, and not `API_ANSWER` alone, whose retry is ofetch's (one at once on 500 and 504).
// The behaviour of the options is `tests/nuxt/utils/catalogue-retry.test.ts`'s; this holds each read to them.
const APP = join(__dirname, '../../app')

function sourcesIn(directory: string): string[] {
  return readdirSync(directory).flatMap((name) => {
    const path = join(directory, name)
    return statSync(path).isDirectory() ? sourcesIn(path) : /\.(?:vue|ts)$/.test(name) ? [path] : []
  })
}

const READ = /(?:useFetch|\$fetch)(?:<[^(]*>)?\(\s*'(\/api\/(?:providers|coverage|glossary|version))'/g

describe('the reads of the catalogue', () => {
  const reads = sourcesIn(APP).flatMap((file) => {
    const source = readFileSync(file, 'utf8')
    return [...source.matchAll(READ)].map(match => ({
      where: `${file.slice(APP.length + 1)}: ${match[1]}`,
      // the statement: its options follow within a few lines
      statement: source.slice(match.index, match.index + 500),
    }))
  })

  it('are found, so that this holds something', () => {
    expect(reads.length).toBeGreaterThanOrEqual(9)
  })

  it.each(reads.map(read => [read.where, read.statement]))('%s asks again under the rule of the other reads', (_where, statement) => {
    expect(statement).toMatch(/\.\.\.API_FETCH(?:_FOR_PAGE)?\b|,\s*API_FETCH\)/)
  })
})
