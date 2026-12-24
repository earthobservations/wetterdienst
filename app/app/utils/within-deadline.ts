/**
 * How long the browser waits for a read of the catalogue (the providers, the coverage of a network, a station list, the glossary) before it
 * gives it up (GH-5050). These reads are shared and kept for the visit, so one that neither answered nor failed held whatever asked for it
 * until the page was reloaded. Past the 60 s the REST API takes by default before it answers that it could not (`restapi_timeout`), with
 * room for a large station list to arrive, so that nothing the server still answers is cut off.
 */
export const CATALOGUE_TIMEOUT_MS = 90_000

/** A read that was given up: a request nothing answered, as ofetch's own failure for one is named, so that it is told and retried as such */
class UnansweredError extends Error {
  override name = 'FetchError'
  constructor() {
    super('No answer came in time')
  }
}

/**
 * The answer of a read, or its failure after `timeoutMs`. The request is aborted then, and the wait ends also where it does not heed the signal.
 *
 * @param read Makes the request, with the signal that gives it up
 * @param timeoutMs How long the answer is waited for
 */
export async function withinDeadline<T>(read: (signal: AbortSignal) => Promise<T>, timeoutMs = CATALOGUE_TIMEOUT_MS): Promise<T> {
  const controller = new AbortController()
  let timer: ReturnType<typeof setTimeout> | undefined
  const expired = new Promise<never>((_, reject) => {
    timer = setTimeout(() => {
      reject(new UnansweredError())
      controller.abort()
    }, timeoutMs)
  })
  try {
    return await Promise.race([read(controller.signal), expired])
  }
  finally {
    clearTimeout(timer)
  }
}
