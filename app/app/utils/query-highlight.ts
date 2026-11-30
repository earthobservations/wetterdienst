import { NAME_ROOT } from './query-catalog'

// What the Query page's editor marks as the name of a table (GH-4554): `wetterdienst.dwd.observation.10_minutes.precipitation`. The SQL
// grammar of CodeMirror reads such a name by its own rules (`.10` is a number, `_minutes` a name, and the `_` between them is an error
// node it draws no differently), so the editor marks the whole name, in one colour, over what the grammar made of it. The grammar says
// where a string or a comment is, which is no name; this finds the names in the text between.

/** A name of a table: the first word, then parts after dots, each a quoted name or letters, digits and underscores (so one may begin with a digit) */
export const TABLE_NAME = new RegExp(`(?<![\\w$."])${NAME_ROOT}(?:\\s*\\.\\s*(?:"(?:[^"]|"")*"|\\w+))+`, 'gi')

/** Where the names of tables are in a text, as offsets (strings and comments are for the caller to leave out) */
export function tableNameSpans(text: string): { from: number, to: number }[] {
  return [...text.matchAll(TABLE_NAME)].map(match => ({ from: match.index!, to: match.index! + match[0].length }))
}
