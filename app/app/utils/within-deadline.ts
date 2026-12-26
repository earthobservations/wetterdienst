/**
 * How long the browser waits for a read of the catalogue (the providers, the coverage of a network, a station list, the glossary) before it
 * gives it up (GH-5050). These reads are shared and kept for the visit, so one that neither answered nor failed held whatever asked for it
 * until the page was reloaded. It is past the 60 s the REST API takes by default before it answers that it could not (`restapi_timeout`), with
 * room for a large station list to arrive. It covers the whole read, a second try included, so a server with a longer timeout, or one
 * that answers only the second time and late, can be cut off: the Retry asks again.
 */
export const CATALOGUE_TIMEOUT_MS = 90_000

/**
 * The limits of the two lists of GHCN daily that the app's own server makes (GH-5094). Each is past what that server waits for the
 * backend, so that the list it is still making is not given up, and its own 502 arrives: the map's one list is waited for 90 s there,
 * with its 8 MB to arrive after; the stripes' three lists are read one after another, 90 s each.
 */
export const GHCN_MAP_LIST_TIMEOUT_MS = 120_000
export const GHCN_STRIPES_LIST_TIMEOUT_MS = 300_000

/** Whether a read's error is that it was given up, by `useFetch`'s `timeout` or by `withinDeadline`: its message is in English, and is not one to show */
export function gaveUpWaiting(error: unknown): boolean {
  return (error as { cause?: { name?: string } } | null | undefined)?.cause?.name === 'TimeoutError'
}

/** A read that was given up: a request nothing answered, as ofetch's own failure for one is named, so that it is told and retried as such */
class UnansweredError extends Error {
  override name = 'FetchError'
  // as `useFetch`'s own `timeout` leaves it, so that `gaveUpWaiting` knows both
  override cause = { name: 'TimeoutError' }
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
