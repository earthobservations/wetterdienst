// The note DuckDB's own error needs where a function lives in an extension (GH-4554, GH-4560). Its words ("it exists in the parquet
// extension, INSTALL it") are advice no reader can follow here: the app's DuckDB is shut (`query-hardening.ts`) and loads none, so
// the Query page and the Explorer's query panel both add the same line.

/** Whether DuckDB's message is about an extension */
export function mentionsExtension(message: string): boolean {
  return /extension/i.test(message)
}

/**
 * The text of a failure, with the line that says no extension is loaded after it where DuckDB's `message` is about one.
 *
 * @param text - The failure as it is shown
 * @param message - DuckDB's own message, which it was made from
 * @param t - Translates a key of the catalogs
 * @returns The text, with the note where it applies
 */
export function withExtensionNote(text: string, message: string, t: (key: string) => string): string {
  return mentionsExtension(message) ? `${text} ${t('queryPage.extensionNote')}` : text
}
