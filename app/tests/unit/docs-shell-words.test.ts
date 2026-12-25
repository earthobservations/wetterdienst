import { describe, expect, it } from 'vitest'
import { shellTokens } from '../../app/utils/docs-shell-words'

function words(...texts: string[]) {
  return shellTokens(texts.map((text, from) => ({ text, from })))
    .flatMap(token => 'word' in token ? [token.word.map(part => part.map(piece => piece.text).join(''))] : [])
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

  it('makes one word of the pieces the highlighter colours apart', () => {
    expect(words(' --filter=', '\'value<0\'')).toEqual([['--filter=', '\'value<0\'']])
    expect(words(' --stations', '=01048', ',04411')).toEqual([['--stations=', '01048,', '04411']])
  })

  it('loses and adds no character, and says which element each comes from', () => {
    const line = [{ text: '  --a-b=', from: 0 }, { text: '"x y" \\', from: 1 }]
    const pieces = shellTokens(line).flatMap(token => 'space' in token ? token.space : token.word.flat())
    expect(pieces.map(piece => piece.text).join('')).toBe(line.map(piece => piece.text).join(''))
    expect(pieces.find(piece => piece.text === '"x')!.from).toBe(1)
  })
})
