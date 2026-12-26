import type { ResponseWarning } from '#shared/types/api'
import { readdirSync, readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'
import { CONTROL_LABELS, EXPLORER_HINTS, warningLines, WORDED_CODES } from '../../app/utils/response-warning'

const localesDir = new URL('../../i18n/locales/', import.meta.url)
const locales = readdirSync(localesDir).filter(file => file.endsWith('.json')).map(file => file.slice(0, -'.json'.length))
const catalogues = Object.fromEntries(locales.map(locale => [locale, JSON.parse(readFileSync(fileURLToPath(new URL(`${locale}.json`, localesDir)), 'utf8'))]))

/** The codes the backend documents, which `tests/test_warning_codes_documented.py` holds to the code */
const backendCodes = [...readFileSync(fileURLToPath(new URL('../../../src/wetterdienst/util/warning_codes.py', import.meta.url)), 'utf8')
  .matchAll(/WarningCode\(\s*"([a-z-]+)",/g)].map(match => match[1])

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
  it('words only codes the backend has', () => {
    expect(backendCodes.length).toBeGreaterThan(40)
    expect(WORDED_CODES.filter(code => !backendCodes.includes(code))).toEqual([])
  })

  it.each(locales)('%s has words for each code, and for no other', (locale) => {
    const block = catalogues[locale].serverWarnings
    const codes = Object.keys(block).filter(key => !['stations', 'stationsNotRead'].includes(key))
    expect(codes.sort()).toEqual([...WORDED_CODES].sort())
    for (const code of WORDED_CODES) {
      const expected = ['text', ...(EXPLORER_HINTS.has(code) ? ['explorer'] : []), ...(code === 'parameter-not-estimated' ? ['general'] : [])]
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
