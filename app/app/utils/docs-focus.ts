// Where the focus goes when a page of the documentation is chosen (GH-4653, WCAG 2.4.3): a keyboard user who chooses a page in the
// sidebar would otherwise be left on a link that is no longer there (or, with the sidebar kept, on a link of the page before), and a screen
// reader would read on from the old page. The new page's `h1` takes the focus, as it does for an anchor (`useRevealHash`). Pure: the router's
// two locations are handed to it.

/** What of a router location the rules need */
interface Location {
  path: string
  /** The route records the location matched: none for the router's start location, which the first load comes from */
  matched: readonly unknown[]
}

function withoutSlash(path: string): string {
  return path.replace(/\/$/, '') || '/'
}

/**
 * Whether a navigation arrives at another page, which is where the focus is moved to its heading: not the first load of a page (the router's
 * start location has matched no route: the focus is the browser's, as on any page), not a change of the anchor within a page (the anchor's
 * target is revealed and takes the focus, `useRevealHash`), and not a navigation that the router ended where it began.
 */
export function arrivesAtAnotherPage(from: Location, to: Location): boolean {
  return from.matched.length > 0 && withoutSlash(from.path) !== withoutSlash(to.path)
}
