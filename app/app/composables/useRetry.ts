/**
 * A Retry that cannot be pressed twice into two requests (GH-4964): `retry` runs `action` unless one is under way, and `busy` is true
 * until it has settled. The button of the notice stays in the page while it is busy (it keeps the focus, and a failure that follows is
 * announced by the notice mounted anew), so the guard is here and not in a disabled button.
 *
 * A Retry that a later action has overtaken (`current` says so) is still under way, but is no longer the page's: its busy state does not hold back
 * the next one, and what it settles does not end the next one's.
 *
 * @param action what the Retry repeats; what it returns settles the busy state
 * @param current whether the Retry under way is still the latest action of the page (always, by default)
 */
export function useRetry(action: () => Promise<unknown> | void, current: () => boolean = () => true) {
  const busy = ref(false)
  let run = 0
  async function retry() {
    if (busy.value && current())
      return
    const mine = ++run
    busy.value = true
    try {
      await action()
    }
    finally {
      // the page takes in what the action ended with (a failure that comes back) before the Retry is over
      await nextTick()
      if (mine === run)
        busy.value = false
    }
  }
  return { busy, retry }
}
