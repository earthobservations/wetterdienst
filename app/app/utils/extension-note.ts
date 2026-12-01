// The note DuckDB's own error needs where a function lives in an extension (GH-4554, GH-4560). Its words ("it exists in the parquet
// extension, INSTALL it") are advice no reader can follow here: the app's DuckDB is shut (`query-hardening.ts`) and loads none, so
// the Query page and the Explorer's query panel both say so, in a paragraph of their own under DuckDB's message, which is shown as
// it is: a note run on after the advice would read as part of it.

/** Whether DuckDB's message is about an extension */
export function mentionsExtension(message: string): boolean {
  return /extension/i.test(message)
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
