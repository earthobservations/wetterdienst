/**
 * Reads the files of DuckDB-wasm before the engine is started from them (GH-4869). A start whose worker or module cannot be
 * loaded never answers, so a connection that drops during the 5 MB of the first use would leave the run waiting for ever; read
 * here first, the drop is an error that the panel tells. The engine then takes both from the browser's cache: the files of the
 * build are immutable.
 */
export async function readEngineFiles(urls: readonly string[]): Promise<void> {
  await Promise.all(urls.map(async (url) => {
    const answer = await fetch(url)
    if (!answer.ok)
      throw new Error(`${url} answered ${answer.status}`)
    // the body to its end, so that the whole file is in the cache
    await answer.arrayBuffer()
  }))
}
