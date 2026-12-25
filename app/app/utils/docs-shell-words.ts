// Where a line of a shell sample of the documentation may break (GH-5104). A browser breaks a line after a hyphen, so a narrow
// screen cut a command inside or right after `--` (`--` | `parameters=daily/kl`). A sample is to break at its spaces, and inside a
// word only where the word alone is wider than the line, after `/`, `_`, `=` or `,`. DocsInlineCode.vue wraps each word
// (`.docs-word`) and each part of it (`.docs-nowrap`) by these pieces: only elements are added, so the text a reader copies is
// the sample's own. A part that is itself longer than a phone's line, such as `--interpolation-station-distance-heterogeneous`,
// may be broken after a hyphen inside its name as well, never after the two it starts with.

/** The characters a line of a sample holds on a screen of 320 px */
export const LONGEST_PART = 24

/** A run of the sample that is coloured alike: its text and the number of the highlighter's element it comes from */
export interface ShellPiece {
  text: string
  from: number
}

/** The space between two words, or a word as the parts it may be broken between */
export type ShellToken = { space: ShellPiece[] } | { word: ShellPiece[][] }

function cut(pieces: ShellPiece[], at: RegExp): ShellPiece[] {
  return pieces.flatMap(({ text, from }) => text.split(at).filter(Boolean).map(part => ({ text: part, from })))
}

/** The words of one line of a shell sample, whose pieces are the highlighter's: a word may be made of several of them */
export function shellTokens(line: ShellPiece[]): ShellToken[] {
  const tokens: ShellToken[] = []
  // whether the next piece starts a part of the word it belongs to
  let part = true
  for (const piece of cut(line, /(\s+)|(?<=[/_=,])/).flatMap(piece => piece.text.length > LONGEST_PART ? cut([piece], /(?<=[^-]-)/) : [piece])) {
    const last = tokens.at(-1)
    if (/^\s/.test(piece.text)) {
      if (last && 'space' in last)
        last.space.push(piece)
      else
        tokens.push({ space: [piece] })
      part = true
      continue
    }
    if (!last || !('word' in last))
      tokens.push({ word: [[piece]] })
    else if (part)
      last.word.push([piece])
    else
      last.word.at(-1)!.push(piece)
    // a piece that ends in a hyphen was cut there, or is not: the hyphens an option starts with never end a part
    part = /(?:[/_=,]|[^-]-)$/.test(piece.text)
  }
  return tokens
}
