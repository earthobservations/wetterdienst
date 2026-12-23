// Where inline code of the documentation may break (GH-5029). A browser breaks a line after a hyphen (`--` | `pretty`,
// `Retry-` | `After`) and after some other signs, where code is to break at its spaces, and inside a word only where the
// word alone is wider than the line (`overflow-wrap` of the body does that). So the code is cut after each such sign, and
// DocsInlineCode.vue puts a word joiner between the pieces, as generated content: what is copied and searched is the code
// as it is written.

/** A word longer than this is wider than the measure: it keeps the browser's own places to break, which read better than a cut anywhere */
export const LONGEST_WORD = 72

/** A word longer than this breaks at its signs in a table cell: kept whole, it widens the column until the text beside it is cut off */
export const LONGEST_WORD_IN_TABLE = 20

export interface CodePiece {
  text: string
  /** whether a table cell is to break before this piece: in a long word, but never after the signs a word starts with (`--`) */
  long: boolean
}

/** The pieces of inline code, to be joined: letters, digits, `_` and `.` give a browser no place to break */
export function codePieces(code: string): CodePiece[] {
  const pieces: CodePiece[] = [{ text: '', long: false }]
  for (const word of code.split(/(\s+)/)) {
    const [first, ...rest] = word.length > LONGEST_WORD ? [word] : word.split(/(?<=[^\p{L}\p{N}_.\s])/u)
    pieces.at(-1)!.text += first ?? ''
    let before = first ?? ''
    for (const text of rest) {
      pieces.push({ text, long: word.length > LONGEST_WORD_IN_TABLE && /[\p{L}\p{N}]/u.test(before) })
      before += text
    }
  }
  return pieces
}
