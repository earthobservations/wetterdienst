// What the server worked out once and keeps for the next request (GH-4668): the text of a tool's About, parsed from a file that does not change while
// the process runs. One map for the process, in the memory of the server; the browser has none (it has the page's payload, and works out what it needs
// itself). A failure is nobody's answer: it is not kept, and the next request tries again.
const kept = new Map<string, Promise<unknown>>()

/**
 * The value of `make` for a key, worked out once per process on the server and every time in the browser.
 *
 * @param key What the value is of: the same key must mean the same value
 * @param make Works the value out
 * @returns The value, or what `make` rejects with
 */
export function memoOnServer<T>(key: string, make: () => Promise<T>): Promise<T> {
  // the browser has no memory of it, and neither has the development server: a file edited is read again
  if (!import.meta.server || import.meta.dev)
    return make()
  let held = kept.get(key) as Promise<T> | undefined
  if (!held) {
    held = make()
    held.catch(() => kept.delete(key))
    kept.set(key, held)
  }
  return held
}
