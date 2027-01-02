import type { MaybeRefOrGetter, Ref } from 'vue'

/** The keys that move the highlight of a menu's list, as its search box answers them (it has no page keys): the reader's own choice of a row */
const MOVING_KEYS = new Set(['ArrowDown', 'ArrowUp', 'Home', 'End'])

/** What of the menu this needs: Reka's viewport of the open list (`viewportRef` of `USelectMenu`), none where it is not open */
export type HighlightMenu = { viewportRef?: HTMLElement | { $el: HTMLElement } | null } | null | undefined

/**
 * The highlight of a menu whose answers arrive one after the other (GH-4821, GH-4815): the place field and the station picker, which list places (Photon's, slow)
 * before stations. One rule for both, whatever the speed of the typing:
 *
 * - **The reader's own highlight is never taken away.** What the reader moved (an arrow key, Home or End, or the pointer over a row that is a choice) is kept while the
 *   answers of the text arrive, whichever row comes in front of it: where the list is drawn again (the headings come with the places) or its rows are reused by
 *   place, the row is found again by what it says and highlighted by the pointer's own event. A new text (any key that changes it, a space too) starts over, as the
 *   palette's does: the list is another one.
 * - **Otherwise the first row that is a choice of the best group is highlighted** once there is one (`highlightFirst`: the key that does it, Home, which the search
 *   box of the menu answers by highlighting the first row that is not disabled, public behaviour of the menu), where Reka itself would leave it on a station or on none;
 *   also where the group that was awaited is gone with nothing to put in its place (the list is drawn again, and nothing is highlighted).
 * - **Enter takes the only row of a list** where the menu has highlighted none (GH-5482).
 * - **Enter takes nothing while the group that ranks first is still awaited** (`awaiting`: its rows of the text before are listed, greyed) **unless the reader
 *   moved the highlight**: with the old places disabled, the menu moves the highlight to the first current station, and Enter would take it where the reader
 *   expected the first place. The reader presses it again once the places are there, as in the palette (GH-4775).
 *
 * Whether the reader moved the highlight is told by the keys and the pointer, never by comparing what a row says: a reader who arrowed away and back, or onto a row
 * that says what another does, is not fooled. (What the row said is kept only to find it again after a redraw.) The highlight the composable sends itself is not the reader's.
 */
export function useReaderHighlight(menu: Ref<HighlightMenu>, options: {
  /** The text typed, as typed: another one starts the highlight over */
  text: MaybeRefOrGetter<string>
  /** Whether the group that ranks first is still awaited: its greyed rows of the text before are listed */
  awaiting: MaybeRefOrGetter<boolean>
  /** Whether the menu is open: closed, it starts over */
  open?: MaybeRefOrGetter<boolean>
}) {
  const moved = ref(false)
  /** What the row said that the reader moved to, to find it again where the list is drawn again */
  let movedTo = ''
  /** Where that row was in the list, from its top (not from what is in sight: the list may have been scrolled by the reader) */
  let movedAt = 0
  /** That row's element: another one is a list drawn again */
  let movedElement: Element | null = null
  /** The events sent by the composable are not the reader's */
  let sending = false
  /** The keys of the reader that move the highlight, whose row is still being read, and the last of them */
  let readingMoves = 0
  /** The text the key being read was pressed for: a move for the text before is none for this one */
  let readingFor = ''
  let reading: Promise<void> | null = null

  /** The list that scrolls: the menu's viewport */
  function viewport(): HTMLElement | null {
    const element = menu.value?.viewportRef
    return (element && '$el' in element ? element.$el : element) ?? null
  }
  /** Where the row is in the list, whatever the list is scrolled to: it changes where rows came in front of it, or it was drawn again, and not where the reader scrolled */
  function positionOf(row: Element): number {
    const list = viewport()
    return list ? row.getBoundingClientRect().top - list.getBoundingClientRect().top + list.scrollTop : 0
  }

  function content(): Element | null {
    const viewport = menu.value?.viewportRef
    const element = viewport && '$el' in viewport ? viewport.$el : viewport
    return element?.closest('[data-slot="content"]') ?? null
  }
  const searchInput = () => content()?.querySelector('input') ?? null
  const said = (row: Element | null | undefined) => (row?.textContent ?? '').replace(/\s+/g, ' ').trim()
  const isChoice = (row: Element) => !row.hasAttribute('data-disabled') && row.getAttribute('aria-disabled') !== 'true'
  const highlightedRow = () => content()?.querySelector('[role="option"][data-highlighted]') ?? null

  function startOver() {
    moved.value = false
    movedTo = ''
  }
  watch(() => toValue(options.text), startOver)
  if (options.open)
    watch(() => toValue(options.open!), startOver)

  /** The reader moved the highlight to this row */
  function movedToRow(row: Element) {
    moved.value = true
    movedTo = said(row)
    movedAt = positionOf(row)
    movedElement = row
  }

  if (import.meta.client) {
    useEventListener(document, 'keydown', (event: KeyboardEvent) => {
      if (sending || event.isComposing)
        return
      const input = searchInput()
      if (!input || event.target !== input)
        return
      if (event.key === 'Enter') {
        // a move that is still being read is the reader's (the menu has run its own handler for it: the row it took is a choice or Enter takes nothing)
        if (!moved.value && !(readingMoves && readingFor === toValue(options.text)) && toValue(options.awaiting)) {
          // before the menu's own handler, which would take the highlighted row
          event.preventDefault()
          event.stopPropagation()
          return
        }
        // the only row of the list is what Enter takes, highlighted or not: where the rows are drawn after the text is typed, the menu finds its chosen row not yet drawn
        // and leaves the highlight on none
        const rows = content()?.querySelectorAll('[role="option"]')
        const only = rows?.length === 1 ? rows[0] : null
        // (not with a modifier, which the menu's own Enter passes over too)
        if (only && isChoice(only) && !highlightedRow() && !event.ctrlKey && !event.metaKey && !event.altKey) {
          event.preventDefault()
          event.stopPropagation()
          ;(only as HTMLElement).click()
        }
        return
      }
      if (!MOVING_KEYS.has(event.key))
        return
      // a key that has nothing to move to (the rows are greyed) moves nothing: the highlight is the reader's only once it is on a row. Asked after the menu's own handler
      // has run (this one is before it, and a micro task would run between the two listeners of a real key) and after the frame in which a long list scrolls to the row
      // that End or Home asks for (it highlights the row at the edge of what is drawn first): a frame and a task of their own, noted at once (`reading`), so that the
      // places that answer in the meantime, or Enter, wait for it. A text typed meanwhile is another list.
      const typed = toValue(options.text)
      readingFor = typed
      readingMoves++
      reading = (async () => {
        await new Promise<void>(resolve => requestAnimationFrame(() => setTimeout(resolve)))
        if (typed !== toValue(options.text))
          return
        const row = highlightedRow()
        if (row && isChoice(row))
          movedToRow(row)
      })().finally(() => {
        readingMoves--
      })
    }, { capture: true })

    useEventListener(document, 'pointermove', (event: PointerEvent) => {
      if (sending)
        return
      const row = event.target instanceof Element ? event.target.closest('[role="option"]') : null
      if (row && content()?.contains(row) && isChoice(row))
        movedToRow(row)
    }, { capture: true, passive: true })
  }

  function send(target: Element, event: Event) {
    sending = true
    try {
      target.dispatchEvent(event)
    }
    finally {
      sending = false
    }
  }

  /**
   * Settles the highlight where the rows have changed: the reader's row is kept (or found again, where the list was drawn again, and highlighted by the pointer's event
   * on it), brought into sight only where the list changed under it (rows in front of it, or drawn again), never for a scroll of the reader's; and where there is none the
   * first row that is a choice is highlighted
   */
  async function highlightFirst() {
    await nextTick()
    // a key of the reader that moves the highlight is not read yet: it decides, and the row it moved to has been noted after rows may have come in front of it
    const waited = readingMoves > 0
    await reading
    const input = searchInput()
    if (!input)
      return
    if (moved.value) {
      const current = highlightedRow()
      if (current && isChoice(current) && said(current) === movedTo) {
        // rows that came in front of it have pushed it down, and out of sight of a short list: it is brought back. Never where the list was only scrolled by the reader, or
        // rows came behind it: it is where it was in the list
        const now = positionOf(current)
        if (waited || Math.abs(now - movedAt) > 1) {
          current.scrollIntoView?.({ block: 'nearest' })
          movedAt = now
        }
        movedElement = current
        return
      }
      const mine = [...(content()?.querySelectorAll('[role="option"]') ?? [])].find(row => isChoice(row) && said(row) === movedTo)
      if (mine) {
        // the list was drawn again under the reader's row (the headings came with the places): the new element is highlighted by the pointer's event, which does not scroll
        send(mine, new PointerEvent('pointermove', { bubbles: true, pointerType: 'mouse' }))
        // in sight only where it is another element (the list was drawn again) or has another place: the highlight may be off the row while the row is where it was (the pointer
        // is on a row that is no choice, or the menu cleared it)
        if (mine !== movedElement || waited || Math.abs(positionOf(mine) - movedAt) > 1)
          mine.scrollIntoView?.({ block: 'nearest' })
        movedAt = positionOf(mine)
        movedElement = mine
        return
      }
      // the row is gone, or is not drawn (a long list draws the rows that are in sight, and one that was drawn with headings and is not any more may not draw it): another
      // choice that is highlighted is left as it is, and with none the first choice is, as the reader's row cannot be found
      if (current && isChoice(current))
        return
      startOver()
    }
    send(input, new KeyboardEvent('keydown', { key: 'Home', bubbles: true }))
  }

  // the group that was awaited is no more (its answer failed, or the text has none): the list is drawn again with no rows of it, and nothing may be highlighted
  watch(() => toValue(options.awaiting), (now, was) => {
    if (was && !now)
      void highlightFirst()
  }, { flush: 'post' })

  return { highlightFirst, startOver }
}
