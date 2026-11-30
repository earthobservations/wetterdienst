// How the Query page's DuckDB is shut (GH-4554), in the order it is run, before anything of the reader's reaches it.
//
// The page runs the reader's SQL in the browser, on rows the page fetched. Nothing else is to be reachable from it:
//
// - No extension is installed or loaded from the network. DuckDB-wasm fetches an extension (`parquet`, `icu`, `httpfs`...) from
//   `extensions.duckdb.org` when a query asks for one it does not have, which would be a request the app does not make and a file
//   the app does not ship. `autoinstall_known_extensions` and `autoload_known_extensions` are off and community extensions are
//   refused, and none is loaded: not even `json`, whose `json_serialize_sql` would read a query for the page, since this build does
//   not link it and DuckDB-wasm fetches it from there (so the page reads the query itself, `query-sql.ts`). Parquet is an extension
//   as well, so the page writes no Parquet; a CSV is core.
// - No file and no address is read or written, so a query cannot `read_csv('https://...')` a request out or read what a file
//   holds: external access is off. The one exception is the file the page writes a result to, which is named, never a pattern.
// - What is set cannot be set again: the configuration is locked.
//
// The Content-Security-Policy of the app (`connect-src 'self'`) stops the same requests a second time, in the browser.

/** The one file the page writes (the CSV of a result) and reads back to hand it to the reader */
export const EXPORT_FILE = 'wetterdienst-query.csv'

/** The file DuckDB writes first where the one above is there already, and renames: it needs the same leave */
const EXPORT_TEMPORARY = `tmp_${EXPORT_FILE}`

/** The statements that shut a fresh database, in this order */
export const HARDENING: readonly string[] = [
  'SET autoinstall_known_extensions=false',
  'SET autoload_known_extensions=false',
  'SET allow_community_extensions=false',
  `SET allowed_paths=['${EXPORT_FILE}', '${EXPORT_TEMPORARY}']`,
  'SET enable_external_access=false',
  'SET lock_configuration=true',
]
