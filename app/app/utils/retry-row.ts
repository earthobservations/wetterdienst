/**
 * The Retry of a failure inside the list of a search field (GH-4829): a row of the menu, which the arrow keys and Enter reach as they reach any other, where a
 * button under the list would be out of reach (the menu closes on Tab). Choosing it repeats what failed and keeps the menu open; while that is under way the
 * row turns, as `RetryButton` does.
 */
export function retryRow(label: string, busy: boolean, retry: () => unknown, chosen: () => void) {
  return {
    label,
    value: 'retry-search',
    icon: busy ? 'i-ph-circle-notch' : 'i-ph-arrow-clockwise',
    ui: busy ? { itemLeadingIcon: 'animate-spin' } : undefined,
    description: '',
    disabled: false,
    onSelect: (event: Event) => {
      event.preventDefault()
      // the highlight starts over: the rows that a Retry that works brings are another list, and the row's element is reused for one of them
      chosen()
      void retry()
    },
  }
}
