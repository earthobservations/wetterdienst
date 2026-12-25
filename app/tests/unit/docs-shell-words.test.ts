import { describe, expect, it } from 'vitest'
import { shellTokens, shellWordCss } from '../../app/utils/docs-shell-words'

/** The parts of each word, as written */
function parts(...texts: string[]) {
  return shellTokens(texts.map((text, from) => ({ text, from })))
    .flatMap(token => 'word' in token ? [token.word.map(part => part.map(piece => piece.text).join(''))] : [])
}

/** The same without the indentation the first word of a line takes */
function words(...texts: string[]) {
  return parts(...texts).map(word => word.map(part => part.trimStart()))
}

describe('the words of a shell sample', () => {
  it('keeps an option whole with its hyphens, and may break its value after a sign', () => {
    expect(words('wetterdienst', ' values', ' --parameters=daily/kl')).toEqual([['wetterdienst'], ['values'], ['--parameters=', 'daily/', 'kl']])
    expect(words(' --timestamp=2020-01-01/2020-01-03')).toEqual([['--timestamp=', '2020-01-01/', '2020-01-03']])
  })

  it('cuts a name longer than a phone\'s line after a hyphen inside it, never after the two it starts with', () => {
    expect(words(' --interpolation-station-distance-heterogeneous')).toEqual([['--interpolation-', 'station-', 'distance-', 'heterogeneous']])
    expect(words(' --use-nearby-station-distance')).toEqual([['--use-', 'nearby-', 'station-', 'distance']])
    expect(words(' --station-distance')).toEqual([['--station-distance']])
  })

  it('cuts a name longer than a phone\'s line after a `[` or a `.` too', () => {
    expect(words('"wetterdienst[interpolation]"')).toEqual([['"wetterdienst[', 'interpolation]"']])
  })

  it('makes one word of the pieces the highlighter colours apart', () => {
    expect(words(' --filter=', '\'value<0\'')).toEqual([['--filter=', '\'value<0\'']])
    expect(words(' --stations', '=01048', ',04411')).toEqual([['--stations=', '01048,', '04411']])
  })

  it('gives the indentation of a line to its first word, and the `\\` that continues it to its last', () => {
    expect(parts('  --a-b', ' ', 'c=d', ' \\')).toEqual([['  --a-b'], ['c=', 'd \\']])
    expect(shellTokens([{ text: '  --ab \\', from: 0 }]).map(token => 'word' in token && token.length)).toEqual([8])
  })

  it('takes the `\\` along where the line ends with its newline', () => {
    expect(words('ab', ' \\', '\n')).toEqual([['ab \\']])
  })

  it('writes a rule for each length of a word, which wraps it where the line is narrower', () => {
    expect(shellWordCss()).toContain('@container docs-shell (width < 24ch) { .docs-word.docs-word-24, .docs-word > .docs-nowrap.docs-part-24 { white-space: pre-wrap }')
  })

  it('loses and adds no character, and says which element each comes from', () => {
    const line = [{ text: '  --a-b=', from: 0 }, { text: '"x y" \\', from: 1 }]
    const pieces = shellTokens(line).flatMap(token => 'space' in token ? token.space : token.word.flat())
    expect(pieces.map(piece => piece.text).join('')).toBe(line.map(piece => piece.text).join(''))
    expect(pieces.find(piece => piece.text === '"x')!.from).toBe(1)
  })
})
