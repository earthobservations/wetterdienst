// Where inline code of the documentation may break (GH-5029). A browser breaks a line after a hyphen (`--` | `pretty`,
// `Retry-` | `After`) and after some other signs, where code is to break at its spaces, and inside a word only where the
// word alone is wider than the line. So DocsInlineCode.vue holds each such word together, in one of two ways, and the
// text stays as it is written.

/** A word up to this long is not wrapped at all: it fits a line of a phone, and every browser sizes a table's column by it */
export const LONGEST_SHORT_WORD = 20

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
  /**
   * The characters that are held together here: the word's, or, after a `_` or `.`, the part's that has it. On a line too
   * narrow for them the word may break here (`codeWordCss`)
   */
  length?: number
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
    // letters, digits, `_` and `.` give a browser no place to break. A part of them that is too long for a short word is
    // split after `_` and `.` and before a capital that follows a small letter as well, for the lines too narrow for the
    // part (`codeWordCss`): `NoStationsWithElevation` `Error`, not `Erro` `r`
    const parts = word.split(/(?<=[^\p{L}\p{N}_.\s])/u).flatMap((part) => {
      const [head = '', ...tails] = part.length > LONGEST_SHORT_WORD ? part.split(/(?<=[_.])|(?<=\p{Ll})(?=\p{Lu})/u) : [part]
      return [{ text: head, holds: word.length }, ...tails.map(text => ({ text, holds: part.length }))]
    })
    const [first, ...rest] = parts
    if (!rest.length || word.length > LONGEST_WORD) {
      plain(word)
    }
    else if (word.length <= LONGEST_SHORT_WORD) {
      pieces.push({ text: word, nowrap: true })
    }
    else {
      plain(first!.text)
      let before = first!.text
      for (const { text, holds } of rest) {
        // the signs a word starts with (`--`) stay with it in a table cell as well
        const join = /[\p{L}\p{N}]/u.test(before) ? 'outside-tables' : 'always'
        pieces.push({ text, join, ...(join === 'outside-tables' ? { length: holds } : {}) })
        before += text
      }
    }
  }
  return pieces
}

// A joined word that is wider than its line would be cut wherever the line ends, inside a part of it. So on a line too
// narrow for the word a zero-width space stands in each joiner's place, and the word breaks at its signs (GH-5054):
// without one the browser has no place to break after a `_`, a `.`, a `=` or, in some, a `/`. CSS cannot compare a word with its line,
// but the code's font is monospaced: a word of n characters is n advances wide, and a container query of the page's
// text (`.docs-prose`, `main.css`) says how wide that is, in the text size of the reader. One rule for each length and
// place, which the docs module writes into a stylesheet at build time.

/** The advance of a character of inline code, in `em` of the text around it: the mono face's, at the code's 0.92em (`main.css`) */
export const CODE_ADVANCE = 0.5814

/**
 * The places a line of text can be in, each with what it takes off the text's width (the code's own padding included)
 * and the size of its text, in `em` of the page's text
 */
export const CODE_PLACES: ReadonlyArray<{ within: string, taken: number, size: number }> = [
  { within: '', taken: 0.625, size: 1 },
  // a list indents each level; the entries of an endpoint's parameters are not indented
  { within: 'li:not(.docs-parameters > ul > li)', taken: 2.5, size: 1 },
  { within: 'li:not(.docs-parameters > ul > li) li', taken: 4.375, size: 1 },
  { within: 'li li li', taken: 6.25, size: 1 },
  // a callout has its own padding and smaller text
  { within: '.docs-callout', taken: 2.75, size: 0.875 },
  { within: '.docs-callout li', taken: 4.375, size: 0.875 },
  // the headings of the API reference are names of code, in larger text
  { within: 'h2', taken: 0.625, size: 1.6 },
  { within: 'h3', taken: 0.625, size: 1.125 },
]

export function codeWordCss(): string {
  const rules: string[] = []
  for (const { within, taken, size } of CODE_PLACES) {
    for (let length = LONGEST_SHORT_WORD + 1; length <= LONGEST_WORD; length++) {
      const width = (length * CODE_ADVANCE * size + taken).toFixed(3)
      const selector = ['.docs-prose', within, `.docs-join-len-${length}::after`].filter(Boolean).join(' ')
      // generated content, as the joiner is, so it is not copied
      rules.push(`@container docs-prose (width < ${width}em) { ${selector} { content: '\\200B' } }`)
    }
  }
  return `${rules.join('\n')}\n`
}
