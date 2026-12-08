// A page of the documentation that was divided among others (GH-4672): where its address and each of its anchors lead now. The server
// sends the page's address (`/docs/usage/app`, and `/docs/usage/app.html` that Read the Docs had) to `to` (`docs-redirects.ts`), and a
// fragment never reaches the server, so the browser keeps it across that redirect and arrives at `to` with an anchor that page does not
// have. The page of the documentation (`pages/docs/[...slug].vue`) asks `docsMovedAddress` first, which leads the anchor on to the page
// that has the heading now: the same on a client-side navigation to the old address, which no server has seen.
//
// The anchors are those of the headings the old page had; `tests/unit/docs-moved.test.ts` holds each to a heading of the page it leads to.
// An anchor the new first page has itself is not in the table: it stays there.

export interface MovedPage {
  /** The route of the page that is gone */
  from: string
  /** The page that stands for it: where the address leads, and where an anchor that is not in `anchors` stays */
  to: string
  /** The anchor of the old page, to the address it is at now (a route, with its own `#anchor` where a heading is meant) */
  anchors: Readonly<Record<string, string>>
}

/** `docs/usage/app.md`, the one page of the web app, which the Web app section divided among its pages */
export const MOVED_PAGES: readonly MovedPage[] = [
  {
    from: '/docs/usage/app',
    to: '/docs/web-app',
    anchors: {
      'weather-warnings': '/docs/web-app/map#weather-warnings',
      'large-selections': '/docs/web-app/explorer#large-selections',
      'embed-the-forecast-on-another-site': '/docs/web-app/embedding#embed-the-forecast-on-another-site',
      'the-forecast-in-a-frame': '/docs/web-app/embedding#the-forecast-in-a-frame',
      'the-forecast-as-an-image': '/docs/web-app/embedding#the-forecast-as-an-image',
      'run-your-own': '/docs/web-app/run-your-own',
      'search-engines': '/docs/web-app/run-your-own#search-engines',
      'rate-limit': '/docs/web-app/run-your-own#rate-limit',
      'who-the-client-is': '/docs/web-app/run-your-own#who-the-client-is',
      'other-origins-cors': '/docs/web-app/run-your-own#other-origins-cors',
      'what-the-app-serves-itself': '/docs/web-app/run-your-own#what-the-app-serves-itself',
    },
  },
]

/**
 * Where an address that was a page is now, with the anchor it carries: the new address for the old page's route (its anchor led to the
 * heading that has it now, else to `to` with the anchor kept) and for `to` itself where it has an anchor of the old page that it does not
 * have; null for every other address. The path is the page's, without a trailing slash; the hash has its `#` or is empty.
 */
export function docsMovedAddress(path: string, hash: string): string | null {
  const route = path.replace(/\/$/, '')
  for (const moved of MOVED_PAGES) {
    if (route !== moved.from && route !== moved.to)
      continue
    let id = hash.replace(/^#/, '')
    try {
      id = decodeURIComponent(id)
    }
    catch {
      return route === moved.from ? moved.to : null
    }
    // an own property only: `__proto__` and `constructor` are no anchors of the old page
    const target = id && Object.hasOwn(moved.anchors, id) ? moved.anchors[id] : undefined
    if (target)
      return target
    return route === moved.from ? `${moved.to}${hash}` : null
  }
  return null
}
