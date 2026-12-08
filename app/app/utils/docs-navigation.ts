// The navigation of the documentation (GH-3419): the toctrees of `docs/`, as `modules/docs/navigation.ts` wrote them into
// `/docs-navigation.json` (the captions of the root's toctrees are the groups, a page's own toctree its children), and what the
// page makes of them: which groups are open for the current page, the items `UContentNavigation` shows, and the neighbours of a page
// in the order of the walk. Pure: the groups are handed to it.

/** A page of the navigation: its title there (the toctree entry's, else the page's own), its route, and the pages of its own toctree */
export interface DocsNavNode {
  title: string
  path: string
  children?: DocsNavNode[]
  /** The page is the own page of the group it stands first in (a caption of one page that has a toctree: `Data`), which the sidebar names "Overview" */
  own?: true
}

/** A caption of a root toctree and the pages under it */
export interface DocsNavGroup {
  caption: string
  /** The part of the documentation the group belongs to (`Web app`, `Library & API`), which the sidebar puts as a heading over it and the groups after it that name the same (GH-4672); none for the home's own group */
  section?: string
  children: DocsNavNode[]
}

/** Where the navigation is published: a file of the server, like the `.md` of the pages */
export const DOCS_NAVIGATION_URL = '/docs-navigation.json'

/**
 * What the navigation file holds, whatever the server answered: the groups if it is an array of them, else none. A missing file is
 * answered by the app's own shell with a 200 (a single-page app), which is HTML, not a list; a page then has no sidebar and still reads.
 */
export function asNavigation(value: unknown): DocsNavGroup[] {
  if (!Array.isArray(value))
    return []
  return value.filter((group): group is DocsNavGroup => typeof group?.caption === 'string' && Array.isArray(group.children))
}

/** Swagger UI is a route of the server, not a page of this app (the home page links it; it is not listed in the tree) */
export const REST_REFERENCE = '/docs/rest-api/reference'
export const SERVER_ROUTES = [REST_REFERENCE]

/** The home of the documentation, which is `docs/index.md` */
export const DOCS_HOME = '/docs'

/**
 * Where an old link to Swagger UI leads: Swagger UI was at `/docs`, and its deep links (`/docs#/default/values_api_values_get`) name an
 * operation by a hash that starts with `#/`. The home of the documentation has no such heading, so that link is the reference's, with its
 * hash. Null for any other path or hash (an anchor of the home page is an id, which never starts with a slash).
 */
export function swaggerDeepLink(path: string, hash: string): string | null {
  return path.replace(/\/$/, '') === DOCS_HOME && hash.startsWith('#/') ? `${REST_REFERENCE}${hash}` : null
}

/** The nodes from a group down to the page at `path`: [the group's page, ..., the page], or null where the navigation does not have it */
function trail(nodes: readonly DocsNavNode[], path: string): DocsNavNode[] | null {
  for (const node of nodes) {
    if (node.path === path)
      return [node]
    const below = node.children ? trail(node.children, path) : null
    if (below)
      return [node, ...below]
  }
  return null
}

/**
 * The groups that hold the page at `path` and the chain down to it, as the keys of what is open: the index of its group and the
 * routes of the pages above it that have pages below them. The home of the documentation, which is no entry of a toctree, is in the
 * first group (the group of its own where the toctrees name sections, else that of the first toctree), which is one link and opens nothing;
 * a path the navigation does not have is none.
 */
export function openChain(groups: readonly DocsNavGroup[], path: string): { group: number, ancestors: string[] } | null {
  for (const [group, { children }] of groups.entries()) {
    const found = trail(children, path)
    if (found)
      return { group, ancestors: found.slice(0, -1).map(node => node.path) }
  }
  return null
}

/** What `UContentNavigation` shows: the caption of a group, and a page with pages below it, as an item that opens; the page itself is the first entry below it */
export interface DocsNavItem {
  'title': string
  'path': string
  /** `false` for a group or page that is closed on the first rendering; `UContentNavigation` opens every other one */
  'defaultOpen'?: boolean
  'children'?: DocsNavItem[]
  /** A link of the page itself: only the page at this very route is the current one (`aria-current="page"`), not the pages below it */
  'exact'?: boolean
  /** The name of a link whose visible text ("Overview") does not say of what; it contains the visible text (WCAG 2.5.3) */
  'aria-label'?: string
}

/** The entry of a group's own page, which the group's button already names: "Overview", named in full for assistive technology */
function ownEntry(node: DocsNavNode, group: string): DocsNavItem {
  return { 'title': 'Overview', 'path': node.path, 'exact': true, 'aria-label': `Overview of ${group}` }
}

function itemOf(node: DocsNavNode, path: string, group: string): DocsNavItem {
  if (!node.children?.length)
    return node.own ? ownEntry(node, group) : { title: node.title, path: node.path, exact: true }
  return {
    title: node.title,
    path: `${node.path}#group`,
    defaultOpen: trail([node], path) !== null,
    children: [ownEntry(node, node.title), ...node.children.map(child => itemOf(child, path, node.title))],
  }
}

/** The items of the navigation for the page at `path`: only the group that holds it, and the pages on the way to it, are open */
export function navigationItems(groups: readonly DocsNavGroup[], path: string): DocsNavItem[] {
  const open = openChain(groups, path)?.group
  return groups.map((group, index) => ({
    title: group.caption,
    path: `#${group.caption}`,
    defaultOpen: index === open,
    children: group.children.map(node => itemOf(node, path, group.caption)),
  }))
}

/**
 * What a page that is the overview of a part is called where its title "Overview" would not say of what: the link in the sidebar's name for
 * assistive technology and the previous and next links ("Overview of the web app", as Data's own page is "Overview of Data"). Any other page is its title.
 */
function overviewName(group: DocsNavGroup): string {
  const node = group.children[0]!
  return group.children.length === 1 && node.title === 'Overview' && group.section ? `Overview of the ${group.section.toLowerCase()}` : node.title
}

/**
 * A part of the sidebar (GH-4672): the groups of one `section` under its heading, as a navigation of their own, a group of one page of its own name as that page's link. The home, which belongs to
 * no section, is a block of one link; a section that is one group of its own name (`Data`) has no heading above that name.
 */
export interface DocsNavBlock {
  /** The heading over the block, which names it for assistive technology as well; none for a block that names itself */
  heading?: string
  /** The name of a block with no heading, for the same */
  label: string
  items: DocsNavItem[]
}

/**
 * The blocks of the sidebar for the page at `path`: the runs of consecutive groups of one section, each as `navigationItems` makes them
 * (only the group that holds the page is open, in its own block). Groups with no section at all are one block with no heading, as the
 * sidebar was before there were sections.
 */
export function navigationBlocks(groups: readonly DocsNavGroup[], path: string): DocsNavBlock[] {
  const runs: DocsNavGroup[][] = []
  for (const group of groups) {
    const last = runs[runs.length - 1]
    if (last && last[0]!.section === group.section)
      last.push(group)
    else
      runs.push([group])
  }
  return runs.map((run) => {
    const section = run[0]!.section
    const [only] = run
    // a group of one page that has the group's name is that page's link, not a group that opens (the home, `Overview` and `Run your own` of the Web app)
    const isLink = (group: DocsNavGroup) => group.children.length === 1 && !group.children[0]!.children?.length && group.children[0]!.title === group.caption
    const alone = run.length === 1 && isLink(only!)
    const grouped = navigationItems(run, path)
    const items = grouped.map((item, at) => {
      const group = run[at]!
      if (!isLink(group))
        return item
      const name = overviewName(group)
      return { title: group.caption, path: group.children[0]!.path, exact: true as const, ...(name === group.caption ? {} : { 'aria-label': name }) }
    })
    const named = section !== undefined && !(run.length === 1 && only!.caption === section)
    return { ...(named ? { heading: section } : {}), label: section ?? (alone ? only!.caption : 'Documentation'), items }
  })
}

/** The pages in the order of the walk: a page, then the pages of its toctree, group after group (the order of the previous and next links) */
export function walkOrder(groups: readonly DocsNavGroup[]): Array<{ title: string, path: string }> {
  const out: Array<{ title: string, path: string }> = []
  const visit = (nodes: readonly DocsNavNode[]) => {
    for (const node of nodes) {
      out.push({ title: node.title, path: node.path })
      if (node.children)
        visit(node.children)
    }
  }
  for (const group of groups) {
    visit(group.children)
    // (the overview of a part is named of what, as its link in the sidebar is: "Overview" alone would say nothing in a "Previous" or "Next")
    if (group.children.length === 1 && group.children[0]!.title === 'Overview')
      out[out.length - 1]!.title = overviewName(group)
  }
  return out
}

/** The page before and the page after the one at `path` in the walk: null at either end, and both null for a path the navigation does not have */
export function neighbours(groups: readonly DocsNavGroup[], path: string): [{ title: string, path: string } | null, { title: string, path: string } | null] {
  const order = walkOrder(groups)
  const at = order.findIndex(page => page.path === path)
  if (at < 0)
    return [null, null]
  return [order[at - 1] ?? null, order[at + 1] ?? null]
}
