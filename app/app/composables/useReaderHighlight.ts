import type { MaybeRefOrGetter, Ref } from 'vue'

/** The keys that move the highlight of a menu's list: the reader's own choice of a row */
const MOVING_KEYS = new Set(['ArrowDown', 'ArrowUp', 'PageDown', 'PageUp', 'Home', 'End'])

/** What of the menu this needs: Reka's viewport of the open list (`viewportRef` of `USelectMenu`), none where it is not open */
export type HighlightMenu = { viewportRef?: HTMLElement | { $el: HTMLElement } | null } | null | undefined

/**
 * The highlight of a menu whose answers arrive one after the other (GH-4821, GH-4815): the place field and the station picker, which list places (Photon's, slow)
 * before stations. One rule for both, whatever the speed of the typing:
 *
 * - **The reader's own highlight is never taken away.** What the reader moved (an arrow or page key, or the pointer over a row that is a choice) is kept while the
 *   answers of the text arrive, whichever row comes in front of it. A new text starts over (as the palette's does): the list is another one.
 * - **Otherwise the first row that is a choice of the best group is highlighted** once there is one (`highlightFirst`: the key that does it, Home, which the search
 *   box of the menu answers by highlighting the first row that is not disabled, public behaviour of the menu), where Reka itself would leave it on a station or on none.
 * - **Enter takes nothing while the group that ranks first is still awaited** (`awaiting`: its rows of the text before are listed, greyed) **unless the reader
 *   moved the highlight**: with the old places disabled, the menu moves the highlight to the first current station, and Enter would take it where the reader
 *   expected the first place. The reader presses it again once the places are there, as in the palette (GH-4775).
 *
 * Whether the reader moved the highlight is told by the keys and the pointer, never by comparing what a row says: a row that says what another does, or a reader who
 * arrowed away and back, do not fool it. The highlight the composable sends itself is not the reader's.
 */
export function useReaderHighlight(menu: Ref<HighlightMenu>, options: {
  /** The text typed: another one starts the highlight over */
  text: MaybeRefOrGetter<string>
  /** Whether the group that ranks first is still awaited: its greyed rows of the text before are listed */
  awaiting: MaybeRefOrGetter<boolean>
  /** Whether the menu is open: closed, it starts over */
  open?: MaybeRefOrGetter<boolean>
}) {
  const moved = ref(false)
  /** The key sent by `highlightFirst` is not the reader's */
  let sending = false

  function content(): Element | null {
    const viewport = menu.value?.viewportRef
    const element = viewport && '$el' in viewport ? viewport.$el : viewport
    return element?.closest('[data-slot="content"]') ?? null
  }
  const searchInput = () => content()?.querySelector('input') ?? null

  watch(() => toValue(options.text).trim(), () => {
    moved.value = false
  })
  if (options.open) {
    watch(() => toValue(options.open!), () => {
      moved.value = false
    })
  }

  /** The row the menu has highlighted, where it is a choice */
  const choiceHighlighted = () => !!content()?.querySelector('[role="option"][data-highlighted]:not([data-disabled]):not([aria-disabled="true"])')

  useEventListener(document, 'keydown', async (event: KeyboardEvent) => {
    if (sending || event.isComposing)
      return
    const input = searchInput()
    if (!input || event.target !== input)
      return
    if (event.key === 'Enter') {
      if (!moved.value && toValue(options.awaiting)) {
        // before the menu's own handler, which would take the highlighted row
        event.preventDefault()
        event.stopPropagation()
      }
      return
    }
    if (!MOVING_KEYS.has(event.key))
      return
    // a key that has nothing to move to (the rows are greyed) moves nothing: the highlight is the reader's only once it is on a row
    await nextTick()
    if (choiceHighlighted())
      moved.value = true
  }, { capture: true })

  useEventListener(document, 'pointermove', (event: PointerEvent) => {
    const row = event.target instanceof Element ? event.target.closest('[role="option"]') : null
    if (row && content()?.contains(row) && !row.hasAttribute('data-disabled') && row.getAttribute('aria-disabled') !== 'true')
      moved.value = true
  }, { capture: true, passive: true })

  /** Highlights the first row that is a choice, unless the reader has put the highlight somewhere */
  async function highlightFirst() {
    if (moved.value)
      return
    await nextTick()
    const input = searchInput()
    // the reader may have moved on while the list was drawn
    if (!input || moved.value)
      return
    sending = true
    try {
      input.dispatchEvent(new KeyboardEvent('keydown', { key: 'Home', bubbles: true }))
    }
    finally {
      sending = false
    }
  }

  return { moved, highlightFirst }
}
