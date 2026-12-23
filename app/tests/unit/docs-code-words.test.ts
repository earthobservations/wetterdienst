import { describe, expect, it } from 'vitest'
import { codePieces, LONGEST_SHORT_WORD, LONGEST_WORD } from '../../app/utils/docs-code-words'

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

  it('leaves a word a browser would not break as it is', () => {
    expect(codePieces('wetterdienst.metadata.parameter_table')).toEqual([{ text: 'wetterdienst.metadata.parameter_table' }])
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
})
