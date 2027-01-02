import type { ResponseWarning } from '#shared/types/api'
import { readdirSync, readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'
import { CONTROL_LABELS, DATASET_CODES, EXPLORER_HINTS, PERIOD_CODES, warningLines, WORDED_CODES } from '../../app/utils/response-warning'

const localesDir = new URL('../../i18n/locales/', import.meta.url)
const locales = readdirSync(localesDir).filter(file => file.endsWith('.json')).map(file => file.slice(0, -'.json'.length))
const catalogues = Object.fromEntries(locales.map(locale => [locale, JSON.parse(readFileSync(fileURLToPath(new URL(`${locale}.json`, localesDir)), 'utf8'))]))

/** The codes the backend documents, which `tests/test_warning_codes_documented.py` holds to the code */
const backendCodes = [...readFileSync(fileURLToPath(new URL('../../../src/wetterdienst/util/warning_codes.py', import.meta.url)), 'utf8')
  .matchAll(/WarningCode\(\s*"([a-z-]+)",/g)].map(match => match[1])

/** The codes no answer to what the Explorer and the Query page ask for can carry, by why not */
const NOT_MET = [
  // stations are asked for by id, and no `periods`, `max_rows` or `sort` is sent
  'stations-outside-window',
  'period-not-published',
  'period-not-narrowing',
  // the pages send the options by their names of today
  'deprecated-option',
  'rows-capped',
  'extreme-flagged',
  // an MCP tool's answers
  'answer-truncated',
  'forecast-from-now',
  'no-area-matched',
  // `statistics`
  'incomplete-groups',
  'gaps-allowed',
  'no-values-in-groups',
  'completeness-unknown',
  'ties-not-shown',
  'source-flags-unknown',
  // no page asks for a `reference`
  'reference-incomplete',
  // no page asks for a `trend`
  'trend-not-homogenised',
  'trend-unavailable',
  'trend-autocorrelated',
  'trend-zero-slope',
  // other routes: `station-ids`, `providers`, `alerts`, `storm_cells`, the radar's frames
  'network-failed',
  'network-rate-limited',
  'network-not-configured',
  'station-file-unchecked',
  'network-not-importable',
  // `glossary` with `parameter`: the app asks with a name from the list it has
  'unknown-parameter',
  'no-alerts-for-place',
  'no-storm-cells-for-place',
  'scan-stale',
  'radar-stale',
]

function wordsIn(locale: string, page: 'explorer' | 'query' = 'explorer') {
  // the named slots of a message filled in, which is all these messages use of vue-i18n
  const t = (key: string, named?: Record<string, string>) => {
    const message = key.split('.').reduce((node, part) => node?.[part], catalogues[locale])
    expect(message, `${locale}: ${key}`).toBeTypeOf('string')
    return (message as string).replace(/\{(\w+)\}/g, (slot, name) => named?.[name] ?? slot)
  }
  return { t, page, subject: (path: string) => `<${path}>`, station: (id: string) => `[${id}]` }
}

const warning = (code: string, members: Partial<ResponseWarning> = {}): ResponseWarning => ({ code, message: `the server's \`option\` of ${code}`, ...members })

describe('the words of the server\'s warnings (GH-5066)', () => {
  // a code added to the backend fails here until it has words, or is listed as one the pages cannot get
  it('words or rules out each code the backend has, and no other', () => {
    expect([...WORDED_CODES, ...NOT_MET].sort()).toEqual([...backendCodes].sort())
  })

  it.each(locales)('%s has words for each code, and for no other', (locale) => {
    const block = catalogues[locale].serverWarnings
    const codes = Object.keys(block).filter(key => !['stations', 'stationsNotRead'].includes(key))
    expect(codes.sort()).toEqual([...WORDED_CODES].sort())
    for (const code of WORDED_CODES) {
      const expected = [
        'text',
        ...(EXPLORER_HINTS.has(code) ? ['explorer'] : []),
        ...(DATASET_CODES.has(code) ? ['dataset'] : []),
        ...(code === 'parameter-not-estimated' ? ['general'] : []),
        ...(PERIOD_CODES.has(code) ? ['unwindowed'] : []),
      ]
      expect(Object.keys(block[code]).sort(), code).toEqual(expected.sort())
    }
  })

  it.each(locales)('%s writes each code with its members, without markup, a code or a gap', (locale) => {
    const words = wordsIn(locale)
    for (const code of WORDED_CODES) {
      const lines = warningLines([warning(code, { parameter: 'daily/kl/x', stations: ['00001'] }), warning(code)], words)
      for (const line of lines) {
        expect(line.lang, code).toBeUndefined()
        expect(line.text, code).not.toMatch(/[`{}_]|serverWarnings|undefined/)
        expect(line.text, code).not.toContain(code)
      }
      expect(lines[0]!.text, code).toContain('<daily/kl/x>')
      expect(lines[0]!.text, code).toContain('[00001]')
    }
  })

  it('names the controls of the Explorer as the page labels them, and none of them on the Query page', () => {
    const explorer = warningLines([warning('station-skipped')], wordsIn('en'))[0]!.text
    for (const label of [CONTROL_LABELS.skipEmpty, CONTROL_LABELS.threshold, CONTROL_LABELS.valuesOptions]) {
      const [group, key] = label.split('.') as [string, string]
      expect(explorer).toContain(catalogues.en[group][key])
    }
    const query = warningLines([warning('station-skipped')], wordsIn('en', 'query'))[0]!.text
    expect(query).toBe(catalogues.en.serverWarnings['station-skipped'].text)
  })

  it('gives each hint only where the control does something', () => {
    const [, key] = CONTROL_LABELS.dropNulls.split('.') as [string, string]
    const dropNulls = catalogues.en.explorer[key]
    expect(warningLines([warning('missing-value-marker')], wordsIn('en'))[0]!.text).toContain(dropNulls)
    expect(warningLines([warning('missing-value-marker')], { ...wordsIn('en'), wide: true })[0]!.text).not.toContain(dropNulls)
    // a summary covers some parameters an interpolation does not, but not all of them, and no field says which: it is not offered
    expect(warningLines([warning('parameter-not-estimated')], wordsIn('en'))[0]!.text).not.toContain(catalogues.en.explorer.modeSummary)
  })

  it('says of a dataset that some of its parameters have no values, not that it has none', () => {
    for (const code of DATASET_CODES) {
      const [line] = warningLines([warning(code, { parameter: 'daily/kl' })], wordsIn('en', 'query'))
      expect(line!.text).toBe(`<daily/kl>: ${catalogues.en.serverWarnings[code].dataset}`)
    }
  })

  it.each(locales)('%s speaks of no period where the request had none', (locale) => {
    const block = catalogues[locale].serverWarnings
    for (const code of PERIOD_CODES) {
      const [line] = warningLines([warning(code)], { ...wordsIn(locale), unwindowed: true })
      expect(line!.text, code).toBe(block[code].unwindowed)
    }
    expect(warningLines([warning('station-without-rows')], wordsIn(locale))[0]!.text).not.toContain(block['station-without-rows'].unwindowed)
  })

  it('shows a code it does not know by the server\'s text, without its markup and marked as English', () => {
    expect(warningLines([warning('from-a-newer-server')], wordsIn('de'))).toEqual([{ text: 'the server\'s option of from-a-newer-server', lang: 'en' }])
  })

  it('tells warnings that come to the same words once', () => {
    const lines = warningLines([warning('station-skipped'), { ...warning('station-skipped'), message: 'another station' }], wordsIn('en'))
    expect(lines).toHaveLength(1)
  })

  it('names the first stations and never counts them', () => {
    const stations = ['1', '2', '3', '4', '5', '6', '7']
    const text = warningLines([warning('file-skipped', { stations })], wordsIn('en'))[0]!.text
    expect(text).toContain('Stations concerned include [1]; [2]; [3]; [4]; [5].')
    expect(warningLines([warning('timeout-partial', { stations: ['1'] })], wordsIn('en'))[0]!.text).toContain('Stations not read include [1].')
  })

  it('has a sentence for several parameters that names none', () => {
    const [one] = warningLines([warning('parameter-not-estimated', { parameter: 'daily/kl/x' })], wordsIn('en', 'query'))
    const [several] = warningLines([warning('parameter-not-estimated')], wordsIn('en', 'query'))
    expect(one!.text).toBe(`<daily/kl/x>: ${catalogues.en.serverWarnings['parameter-not-estimated'].text}`)
    expect(several!.text).toBe(catalogues.en.serverWarnings['parameter-not-estimated'].general)
  })
})
