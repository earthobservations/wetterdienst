/**
 * What a tool adds to the link its Share control copies (GH-4786). The link is the address of the page, which every tool keeps in step with its view;
 * a tool whose address leaves something out on purpose says here what the reader's press adds. The Heavy rainfall's point is such a thing: the
 * position of "Use my location" is never written into the address that is bookmarked and kept in a history, and goes into a link only when the reader
 * presses Share. Registered by the tool and gone with it.
 */
export interface ShareAddition {
  /** The query keys the link has beside the address's own, or none where the tool has nothing to add now */
  query?: () => Record<string, string>
  /** Whether what it adds is the reader's own position, which the control says on the press, so that nobody sends it without knowing */
  ownPosition?: () => boolean
  /** Whether what it adds is a place the tool shows of its own accord, which the address does not hold: the notice of the copy says the link has it */
  holdsPlace?: () => boolean
}

// the addition is kept as the object it is: Nuxt's state wraps what it holds in a proxy, which is never the object that was put in, and the tool
// that leaves would not be found to be the one to remove (its addition, the reader's own position, would stay in the links of every other tool)
function additionState() {
  return useState<ShareAddition | null>('share-addition', () => null)
}

/** The addition the tool on the page registered, for the Share control */
export function useShareAddition() {
  return additionState()
}

/** Registers `addition` for as long as the calling tool lives */
export function provideShareAddition(addition: ShareAddition) {
  const state = additionState()
  state.value = markRaw(addition)
  onScopeDispose(() => {
    if (state.value === addition)
      state.value = null
  })
}
