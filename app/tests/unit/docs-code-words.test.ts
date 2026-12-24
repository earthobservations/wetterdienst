import { describe, expect, it } from 'vitest'
import { CODE_ADVANCE, codePieces, codeWordCss, LONGEST_SHORT_WORD, LONGEST_WORD } from '../../app/utils/docs-code-words'

const text = (code: string) => codePieces(code).map(piece => piece.text).join('')
const word = (length: number) => `a-${'b'.repeat(length - 2)}`

describe('the words of inline code (GH-5029)', () => {
  it.each(['--pretty', 'Retry-After', 'station-without-rows', 'name=Dresden'])('does not wrap %s', (code) => {
    expect(codePieces(code)).toEqual([{ text: code, nowrap: true }])
  })

  it('leaves the spaces to break at, and the text as it is written', () => {
    const code = 'values ... --with-metadata=true | jq'
    expect(codePieces(code)).toEqual([{ text: 'values ... ' }, { text: '--with-metadata=true', nowrap: true }, { text: ' | jq' }])
    expect(text(code)).toBe(code)
  })

  it('leaves a short word a browser would not break as it is', () => {
    expect(codePieces('parameter_table.py')).toEqual([{ text: 'parameter_table.py' }])
  })

  it('splits a long word after `_` and `.` too, where it may break on a narrow line (GH-5054)', () => {
    const code = 'metadata.parameter_table'
    expect(codePieces(code).map(piece => [piece.text, piece.length])).toEqual([['metadata.', undefined], ['parameter_', code.length], ['table', code.length]])
  })

  it('joins the parts of a longer word after each sign, outside tables', () => {
    const code = 'X-Wetterdienst-Forecast-From-Now'
    expect(codePieces(code).map(piece => [piece.text, piece.join])).toEqual([['X-', undefined], ['Wetterdienst-', 'outside-tables'], ['Forecast-', 'outside-tables'], ['From-', 'outside-tables'], ['Now', 'outside-tables']])
  })

  it('holds the signs a long option starts with to its name, in a table cell too', () => {
    expect(codePieces('--plausibility-relations').map(piece => piece.join)).toEqual([undefined, 'always', 'always', 'outside-tables'])
  })

  it('wraps a word up to the longest short one not at all, and one wider than the measure as the browser does', () => {
    expect(codePieces(word(LONGEST_SHORT_WORD))[0]!.nowrap).toBe(true)
    expect(codePieces(word(LONGEST_SHORT_WORD + 1))[0]!.nowrap).toBeUndefined()
    expect(codePieces(word(LONGEST_WORD))).toHaveLength(2)
    expect(codePieces(word(LONGEST_WORD + 1))).toHaveLength(1)
  })

  it('says the length of a joined word on the pieces whose joiners a narrow line replaces (GH-5054)', () => {
    const code = 'daily/climate_summary/temperature_air_mean_2m'
    expect(codePieces(code).map(piece => piece.length)).toEqual([undefined, ...Array.from({ length: 6 }).fill(code.length)])
    expect(codePieces('--plausibility-relations').map(piece => piece.length)).toEqual([undefined, undefined, undefined, 24])
  })
})

describe('where a long word of inline code may break (GH-5054)', () => {
  const rules = codeWordCss().trim().split('\n')

  it('has a rule for every length a word is joined at, in every place', () => {
    const of = (length: number) => rules.filter(rule => rule.includes(`.docs-join-len-${length}::after`)).length
    expect(of(LONGEST_SHORT_WORD)).toBe(0)
    expect(of(LONGEST_SHORT_WORD + 1)).toBeGreaterThan(1)
    expect(of(LONGEST_WORD)).toBe(of(LONGEST_SHORT_WORD + 1))
    expect(of(LONGEST_WORD + 1)).toBe(0)
  })

  it('puts a place to break where the text is narrower than the word, and its padding', () => {
    const width = (45 * CODE_ADVANCE + 0.625).toFixed(3)
    expect(rules).toContain(`@container docs-prose (width < ${width}em) { .docs-prose .docs-join-len-45::after { content: '\\200B' } }`)
  })
})
