// Where a line of a shell sample of the documentation may break (GH-5104). A browser breaks a line after a hyphen, so a narrow
// screen cut a command inside or right after `--` (`--` | `parameters=daily/kl`). A sample is to break at its spaces, and inside a
// word only where the word is wider than the line, after `/`, `_`, `=` or `,`. DocsCodeBlock.vue holds each word together
// (`.docs-word`) and each part of it (`.docs-nowrap`) by these pieces, with a place to break between two parts
// (`.docs-break`). Only elements are added, so the text a reader copies or searches is the sample's own. A part that is itself
// longer than a phone's line, such as `--interpolation-station-distance-heterogeneous`, may be broken after a hyphen inside
// its name as well, never after the two it starts with, and after a `.` or `[`.

/** The characters of a part that a line of a sample holds on a screen of 320 px, beside an indentation */
export const LONGEST_PART = 22

/** A word longer than this is wider than any line of the text: it breaks between its parts on every screen */
export const LONGEST_SHELL_WORD = 100

/** A run of the sample that is coloured alike: its text and the number of the highlighter's element it comes from */
export interface ShellPiece {
  text: string
  from: number
}

/** The space between two words, or a word as the parts it may be broken between, with its length in characters */
export type ShellToken = { space: ShellPiece[] } | { word: ShellPiece[][], length: number }

function cut(pieces: ShellPiece[], at: RegExp): ShellPiece[] {
  return pieces.flatMap(({ text, from }) => text.split(at).filter(Boolean).map(part => ({ text: part, from })))
}

/**
 * The words of one line of a shell sample, whose pieces are the highlighter's: a word may be made of several of them. The
 * line's indentation is part of its first word, and a `\` that continues the line part of its last: a word that does not fit
 * takes them along, and leaves neither alone on a line
 */
export function shellTokens(line: ShellPiece[]): ShellToken[] {
  const words: { word: ShellPiece[][] }[] = []
  const tokens: ({ space: ShellPiece[] } | { word: ShellPiece[][] })[] = []
  // whether the next piece starts a part of the word it belongs to
  let part = true
  for (const piece of cut(line, /(\s+)|(?<=[/_=,])/).flatMap(piece => piece.text.length > LONGEST_PART ? cut([piece], /(?<=[^-]-|[.[])/) : [piece])) {
    const last = tokens.at(-1)
    if (/^\s/.test(piece.text)) {
      if (last && 'space' in last)
        last.space.push(piece)
      else
        tokens.push({ space: [piece] })
      part = true
      continue
    }
    if (!last || !('word' in last)) {
      const word = { word: [[piece]] }
      words.push(word)
      tokens.push(word)
    }
    else if (part) {
      last.word.push([piece])
    }
    else {
      last.word.at(-1)!.push(piece)
    }
    // a hyphen ends a part only inside a name: the two an option starts with never do
    part = /(?:[/_=,.[]|[^-]-)$/.test(piece.text)
  }

  const [first] = tokens
  if (first && 'space' in first && words.length) {
    words[0]!.word[0]!.unshift(...first.space)
    tokens.shift()
  }
  // the highlighter's line ends with its newline, which is a space of its own here
  const last = tokens.length - (tokens.at(-1) && 'space' in tokens.at(-1)! ? 2 : 1)
  const [before, space, end] = [tokens[last - 2], tokens[last - 1], tokens[last]]
  if (end && 'word' in end && end.word.flat().map(piece => piece.text).join('') === '\\' && space && 'space' in space && before && 'word' in before) {
    before.word.at(-1)!.push(...space.space, ...end.word.flat())
    tokens.splice(last - 1, 2)
  }
  return tokens.map(token => 'space' in token
    ? token
    : { word: token.word, length: token.word.flat().reduce((sum, piece) => sum + piece.text.length, 0) })
}

// Whether a word is wider than its line, CSS cannot ask; but the face of a sample is monospaced, so a word of n characters is
// n `ch` wide, and a container query of the sample says how wide its lines are. One rule for each length, which the docs
// module writes into a stylesheet at build time: there the word wraps, and a zero-width space, as generated content, so
// neither copied nor found, stands between its parts. A part that is wider than the line by itself (large text) wraps too
export function shellWordCss(): string {
  const rules: string[] = []
  for (let length = 2; length <= LONGEST_SHELL_WORD; length++)
    rules.push(`@container docs-shell (width < ${length}ch) { .docs-word.docs-word-${length}, .docs-word > .docs-nowrap.docs-part-${length} { white-space: pre-wrap } .docs-word-${length} > .docs-break::after { content: '\\200B' } }`)
  return `${rules.join('\n')}\n`
}
