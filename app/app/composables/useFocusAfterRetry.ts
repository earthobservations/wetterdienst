import type { MaybeRefOrGetter, Ref, WatchSource } from 'vue'

/**
 * Hands the focus on from a failure's notice, with its Retry, to what the Retry was for.
 *
 * A Retry that works takes the notice away, and the button with it: the focus the button held fell
 * to the page's body, sending a keyboard or screen reader user back to the top. Taken away while
 * the focus is in it, the notice moves the focus to `target` once the page has updated -- a target
 * that is no control of its own needs a `tabindex` of -1 to take it. Focus that had moved elsewhere
 * stays where it is. A Retry that fails too keeps the notice, and its button the focus.
 *
 * @param shown whether the notice is shown
 * @param notice the notice, holding its Retry
 * @param target what the Retry was for
 * @param options the options
 * @param options.retrying says whether a Retry is under way (`useRetry`'s `busy`): for a notice that leaves the page while its Retry is under way (a loading line stands in for it), so that the focus has been
 * moved to `target` by the time a Retry that fails too brings the notice back: the focus goes on to the new notice's Retry, if it is still on `target`
 */
export function useFocusAfterRetry(
  shown: WatchSource<boolean>,
  notice: Readonly<Ref<HTMLElement | null>>,
  target: MaybeRefOrGetter<HTMLElement | null | undefined>,
  options: { retrying?: () => boolean } = {},
) {
  /** The focus is on its way from the notice that went to `target`, or has got there: the notice that comes back takes it from the target */
  let moving = false
  let movedTo: HTMLElement | null = null
  let isBack = false
  watch(shown, async (isShown, wasShown) => {
    isBack = isShown
    if (isShown) {
      const held = movedTo
      const wasMoving = moving
      moving = false
      movedTo = null
      // the notice that is back is in the page after the update, which the update of what made it come may need a second turn for
      await nextTick()
      if (!notice.value)
        await nextTick()
      // where the focus is on the target, or fell to the page (the notice went before the focus was moved), it goes to the Retry that is back
      const active = document.activeElement
      if (options.retrying?.() && wasMoving && (active === document.body || (held && active === held)))
        notice.value?.querySelector('button')?.focus()
      return
    }
    // read before the page updates, while the notice, and the focus in it, are still there
    if (!wasShown || !notice.value?.contains(document.activeElement))
      return
    moving = true
    await nextTick()
    // a notice that is back already (a Retry that failed at once) has the focus moved to its button instead
    if (isBack && options.retrying)
      return
    const element = toValue(target) ?? null
    movedTo = element
    element?.focus()
  }, { flush: 'pre' })
}
