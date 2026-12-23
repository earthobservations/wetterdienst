// Where inline code of the documentation may break (GH-5029). A browser breaks a line after a hyphen (`--` | `pretty`,
// `Retry-` | `After`) and after some other signs, where code is to break at its spaces, and inside a word only where the
// word alone is wider than the line. So DocsInlineCode.vue holds each such word together, in one of two ways, and the
// text stays as it is written.

/** A word up to this long is not wrapped at all: it fits a line of a phone, and every browser sizes a table's column by it */
export const LONGEST_SHORT_WORD = 20

/** A word longer than this can be wider than a line of a narrow phone, where it breaks at its signs, not inside a part of it (`main.css`) */
export const LONGEST_PHONE_WORD = 30

/** A word longer than this is wider than the measure: it keeps the browser's own places to break, which read better than a cut anywhere */
export const LONGEST_WORD = 72

/**
 * A piece of inline code. `nowrap`: a short word. `join`: a word joiner, as generated content, goes before the piece, which
 * holds a longer word together and lets it wrap where the line cannot hold it (`overflow-wrap` of the body). Not in a table
 * cell (`outside-tables`): kept whole, the word widens the column until the text beside it is cut off, and Firefox sizes the
 * column as if it could still break there and cuts it anywhere.
 */
export interface CodePiece {
  text: string
  nowrap?: true
  join?: 'always' | 'outside-tables'
  /** The word is longer than `LONGEST_PHONE_WORD` */
  long?: true
}

export function codePieces(code: string): CodePiece[] {
  const pieces: CodePiece[] = []
  const plain = (text: string) => {
    const last = pieces.at(-1)
    if (last && !last.nowrap)
      last.text += text
    else if (text)
      pieces.push({ text })
  }
  for (const word of code.split(/(\s+)/)) {
    // letters, digits, `_` and `.` give a browser no place to break
    const [first = '', ...rest] = word.split(/(?<=[^\p{L}\p{N}_.\s])/u)
    if (!rest.length || word.length > LONGEST_WORD) {
      plain(word)
    }
    else if (word.length <= LONGEST_SHORT_WORD) {
      pieces.push({ text: word, nowrap: true })
    }
    else {
      plain(first)
      let before = first
      for (const text of rest) {
        // the signs a word starts with (`--`) stay with it in a table cell as well
        const join = /[\p{L}\p{N}]/u.test(before) ? 'outside-tables' : 'always'
        pieces.push({ text, join, ...(join === 'outside-tables' && word.length > LONGEST_PHONE_WORD ? { long: true as const } : {}) })
        before += text
      }
    }
  }
  return pieces
}
