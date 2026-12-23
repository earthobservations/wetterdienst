import { describe, expect, it } from 'vitest'
import { codePieces, LONGEST_WORD, LONGEST_WORD_IN_TABLE } from '../../app/utils/docs-code-words'

const texts = (code: string) => codePieces(code).map(piece => piece.text)

describe('the words of inline code (GH-5029)', () => {
  it.each([
    ['--pretty', ['-', '-', 'pretty']],
    ['Retry-After', ['Retry-', 'After']],
    ['name=Dresden', ['name=', 'Dresden']],
  ])('cuts %s after each sign', (code, pieces) => {
    expect(texts(code)).toEqual(pieces)
  })

  it('leaves the spaces to break at, and the text as it is written', () => {
    const code = 'values ... --with-metadata | jq'
    expect(texts(code)).toEqual(['values ... -', '-', 'with-', 'metadata | jq'])
    expect(texts(code).join('')).toBe(code)
  })

  it('cuts no word a browser would not break', () => {
    expect(texts('wetterdienst.metadata.parameter_table')).toEqual(['wetterdienst.metadata.parameter_table'])
  })

  const word = (length: number) => `a-${'b'.repeat(length - 2)}`

  it('marks the cuts of a word that a table cell is to break', () => {
    expect(codePieces(word(LONGEST_WORD_IN_TABLE))[1]!.long).toBe(false)
    expect(codePieces(word(LONGEST_WORD_IN_TABLE + 1))[1]!.long).toBe(true)
  })

  it('holds the signs a long option starts with to its name, in a table cell too', () => {
    expect(codePieces('--plausibility-relations').map(piece => piece.long)).toEqual([false, false, false, true])
  })

  it('leaves a word that is wider than the measure to the browser', () => {
    expect(codePieces(word(LONGEST_WORD))).toHaveLength(2)
    expect(codePieces(word(LONGEST_WORD + 1))).toHaveLength(1)
  })
})
