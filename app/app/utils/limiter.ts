/**
 * A limit on how many pieces of work run at once, for the requests a page makes for what it is shown (GH-4938): `run(work)` starts
 * `work` at once while fewer than `limit` are under way, and else when one of them is done, in the order they came. The limit is
 * shared by everything that is run through the same limiter, so a catalogue read by several callers at once (the suggestions, the run of
 * a query) is bounded as a whole, not caller by caller. A piece of work that fails or throws gives its place back and passes its
 * failure on.
 *
 * @param limit The most pieces of work under way at once (at least 1)
 * @returns The function to run work through
 */
export function createLimiter(limit: number): <T>(work: () => Promise<T>) => Promise<T> {
  const places = Math.max(1, Math.floor(limit))
  let running = 0
  const waiting: Array<() => void> = []
  return async function run<T>(work: () => Promise<T>): Promise<T> {
    // a place that is given up goes to the next in line without being free in between, so that a new caller cannot take it first
    if (running < places)
      running++
    else
      await new Promise<void>(resolve => waiting.push(resolve))
    try {
      return await work()
    }
    finally {
      const next = waiting.shift()
      if (next)
        next()
      else
        running--
    }
  }
}
