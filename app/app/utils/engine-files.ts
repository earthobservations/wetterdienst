/** How long a file of the engine may bring nothing before its download is given up: a slow line goes on bringing something */
export const ENGINE_STALL_MS = 30_000

/**
 * Reads the files of DuckDB-wasm before the engine is started from them (GH-4869). A start whose worker or module cannot be
 * loaded never answers, so a connection that drops during the 5 MB of the first use would leave the run waiting for ever; read
 * here first, the drop is an error that the page tells. So is a download that stops moving (`stallMs` without the answer or a
 * further piece of it), however long one that moves takes. The engine then takes both from the browser's cache: the files of
 * the build are immutable.
 */
export async function readEngineFiles(urls: readonly string[], stallMs = ENGINE_STALL_MS): Promise<void> {
  await Promise.all(urls.map(url => readFile(url, stallMs)))
}

async function readFile(url: string, stallMs: number): Promise<void> {
  const controller = new AbortController()
  let timer: ReturnType<typeof setTimeout> | undefined
  const moved = () => {
    clearTimeout(timer)
    timer = setTimeout(() => controller.abort(new Error(`${url} stopped arriving`)), stallMs)
  }
  try {
    moved()
    const answer = await fetch(url, { signal: controller.signal })
    if (!answer.ok)
      throw new Error(`${url} answered ${answer.status}`)
    // the body to its end, so that the whole file is in the cache
    const reader = answer.body?.getReader()
    let done = !reader
    while (!done) {
      moved()
      done = (await reader!.read()).done
    }
  }
  finally {
    clearTimeout(timer)
  }
}
