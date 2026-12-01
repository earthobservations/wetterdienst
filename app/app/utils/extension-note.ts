// The note DuckDB's own error needs where a function lives in an extension (GH-4554, GH-4560). Its words ("it exists in the parquet
// extension, INSTALL it") are advice no reader can follow here: the app's DuckDB is shut (`query-hardening.ts`) and loads none, so
// the Query page and the Explorer's query panel both say so, in a paragraph of their own under DuckDB's message, which is shown as
// it is: a note run on after the advice would read as part of it.

/**
 * DuckDB's own words for an extension it does not have, which are the only sign of one: the text of its message names a
 * function's extension ("it exists in the json extension"), an autoload that failed ("Extension Autoloading Error") or a load
 * that is off ("Loading external extensions is disabled through configuration").
 */
const EXTENSION_PHRASES = [
  /\bexists in the [\w.-]+ extension\b/i,
  /\bExtension \w+ Error\b/,
  /\bexternal extensions\b/i,
]

/**
 * Whether DuckDB's message is about an extension. Only the message itself is read, not what it quotes of the query ("LINE 1: ...")
 * or of the catalog ("Candidate bindings: ..."), where the word can be the reader's own: a string, a comment, a column.
 */
export function mentionsExtension(message: string): boolean {
  const own = message.split(/\n\s*LINE \d+:/)[0]!.split(/\n\s*Candidate bindings:/)[0]!
  return EXTENSION_PHRASES.some(phrase => phrase.test(own))
}

/**
 * The line that says no extension is loaded, where DuckDB's `message` is about one.
 *
 * @param message - DuckDB's own message
 * @param t - Translates a key of the catalogs
 * @returns The note, or null where the message is about no extension
 */
export function extensionNote(message: string | null | undefined, t: (key: string) => string): string | null {
  return message && mentionsExtension(message) ? t('queryPage.extensionNote') : null
}
