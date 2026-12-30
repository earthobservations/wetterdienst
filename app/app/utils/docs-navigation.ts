// The navigation of the documentation (GH-3419): the toctrees of `docs/`, as `modules/docs/navigation.ts` wrote them into
// `/docs-navigation.json` (the captions of the root's toctrees are the groups, a page's own toctree its children), and what the
// pages make of them: the four parts of the header, the side menu, the path above a title and the neighbours of a page. Pure: the
// groups are handed to it.

/** A page of the navigation: its title there (the toctree entry's, else the page's own), its route, and the pages of its own toctree */
export interface DocsNavNode {
  title: string
  path: string
  children?: DocsNavNode[]
  /** The page is the own page of the group it stands first in (a caption of one page that has a toctree: `Data`), which the menu names "Overview" */
  own?: true
}

/** A caption of a root toctree and the pages under it */
export interface DocsNavGroup {
  caption: string
  /** The part of the documentation the group belongs to (`Web app`, `Library & API`), and the groups after it that name the same (GH-4672); none for the home's own group */
  section?: string
  children: DocsNavNode[]
}

/** Where the navigation is published: a file of the server, like the `.md` of the pages */
export const DOCS_NAVIGATION_URL = '/docs-navigation.json'

/**
 * What the navigation file holds, whatever the server answered: the groups if it is an array of them, else none. A missing file is
 * answered by the app's own page, as a 200 or an error, which is no list; a page then has no sidebar and still reads.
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
 * The group that holds the page at `path` and the chain down to it: the index of its group and the
 * routes of the pages above it. The home of the documentation, which is no entry of a toctree, is in the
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

/** The four parts of the documentation in its header (GH-5029), in the order of the header */
export const DOCS_SECTIONS = [
  { key: 'guides', label: 'Guides', to: '/docs/usage/quickstart' },
  { key: 'data', label: 'Data', to: '/docs/data' },
  { key: 'api', label: 'API reference', to: '/docs/usage/python-api' },
  { key: 'web-app', label: 'Web app', to: '/docs/web-app' },
] as const

export type DocsSection = typeof DOCS_SECTIONS[number]

/** The caption of the root's toctree that is the API reference, within the toctrees' section `Library & API` (`docs/index.md`) */
export const API_CAPTION = 'Reference'

/**
 * The part of the header a group of the navigation belongs to: the toctrees of the sections `Web app` and `Data` are theirs, of the rest the
 * one captioned `Reference` is the API reference and every other is the guides. The home's own group, in no section, belongs to none.
 */
export function sectionOfGroup(group: DocsNavGroup): DocsSection | null {
  if (!group.section)
    return null
  const key = group.section === 'Web app' ? 'web-app' : group.section === 'Data' ? 'data' : group.caption === API_CAPTION ? 'api' : 'guides'
  return DOCS_SECTIONS.find(section => section.key === key)!
}

/** The part of the header the page at `path` is in: null for the home and for a path the navigation does not have */
export function sectionOfPath(groups: readonly DocsNavGroup[], path: string): DocsSection | null {
  const open = openChain(groups, path)
  return open ? sectionOfGroup(groups[open.group]!) : null
}

/**
 * The parts the header offers: those whose first page the navigation has, so that a build without `docs/`, which has the home alone, offers no
 * page it has not. All four where there is no navigation to say (the file is not there, or not yet): the pages are.
 */
export function sectionsOffered(groups: readonly DocsNavGroup[]): DocsSection[] {
  return DOCS_SECTIONS.filter(section => !groups.length || openChain(groups, section.to))
}

/** A link of the side menu, with the pages below it where the current page is it or below it */
export interface DocsMenuItem {
  title: string
  path: string
  /** The link's name where its text ("Overview") does not say of what; it contains the visible text (WCAG 2.5.3) */
  name?: string
  children?: DocsMenuItem[]
}

/** A part of the side menu: links under a heading, or with none */
export interface DocsMenuGroup {
  heading?: string
  items: DocsMenuItem[]
}

/**
 * What a page that is the overview of a part is called where its title "Overview" would not say of what: the link in the menu's name for
 * assistive technology and the previous and next links ("Overview of the web app"). Any other page is its title.
 */
function overviewName(group: DocsNavGroup): string {
  const node = group.children[0]!
  return group.children.length === 1 && node.title === 'Overview' && group.section ? `Overview of the ${group.section.toLowerCase()}` : node.title
}

/** A page whose pages have pages that have pages (`Providers`): the menu does not nest that deep, it changes to the one the reader is in */
function isCatalogue(node: DocsNavNode): boolean {
  return !!node.children?.some(child => child.children?.some(below => below.children?.length))
}

function overviewItem(node: DocsNavNode): DocsMenuItem {
  return { title: 'Overview', path: node.path, name: `Overview of ${node.title}` }
}

/** A page as a link, with its own pages where the current page is it or below it (`on`): the second and last level */
function menuItem(node: DocsNavNode, on: ReadonlySet<string>): DocsMenuItem {
  const item: DocsMenuItem = node.own ? overviewItem(node) : { title: node.title, path: node.path }
  if (on.has(node.path) && node.children?.length)
    item.children = node.children.map(child => ({ title: child.title, path: child.path }))
  return item
}

/**
 * The menu of a group that holds a catalogue (`Data`): the group's own pages and those of the catalogue that have none below them; then the
 * catalogue's entries (the providers), or, on a page of one of them, that one with its networks and the current network's pages, and the
 * other providers after it. Two levels at most, however deep the page.
 */
function catalogueMenu(group: DocsNavGroup, catalogue: DocsNavNode, on: ReadonlySet<string>): DocsMenuGroup[] {
  const entries = catalogue.children!.filter(node => node.children?.length)
  const loose = catalogue.children!.filter(node => !node.children?.length)
  const own = [...group.children.filter(node => node !== catalogue), ...loose]
  const first: DocsMenuGroup = { heading: group.caption, items: own.map(node => menuItem(node, on)) }
  const chosen = entries.find(node => on.has(node.path))
  if (!chosen)
    return [first, { heading: catalogue.title, items: [overviewItem(catalogue), ...entries.map(node => ({ title: node.title, path: node.path }))] }]
  const name = catalogue.title.toLowerCase()
  return [
    first,
    { heading: chosen.title, items: [overviewItem(chosen), ...chosen.children!.map(node => menuItem(node, on))] },
    { heading: `Other ${name}`, items: [{ title: `All ${name}`, path: catalogue.path }, ...entries.filter(node => node !== chosen).map(node => ({ title: node.title, path: node.path }))] },
  ]
}

/**
 * The side menu of the page at `path` (GH-5029): only the part of the documentation the page is in, and at most two levels of links. The home,
 * which is in no part, has the four parts; a path the navigation does not have (or no navigation) has no menu.
 */
export function docsMenu(groups: readonly DocsNavGroup[], path: string): DocsMenuGroup[] {
  const open = openChain(groups, path)
  if (!open)
    return []
  const section = sectionOfGroup(groups[open.group]!)
  if (!section) {
    const items = sectionsOffered(groups).map(({ label, to }) => ({ title: label, path: to }))
    return items.length ? [{ items }] : []
  }
  const on = new Set([...open.ancestors, path])
  return groups.filter(group => sectionOfGroup(group) === section).flatMap((group) => {
    const catalogue = group.children.find(isCatalogue)
    if (catalogue)
      return catalogueMenu(group, catalogue, on)
    // a group of one page that has the group's name is that page's link (`Overview` and `Run your own` of the Web app)
    const only = group.children.length === 1 && !group.children[0]!.children?.length && group.children[0]!.title === group.caption
    if (only) {
      const name = overviewName(group)
      return [{ items: [{ title: group.caption, path: group.children[0]!.path, ...(name === group.caption ? {} : { name }) }] }]
    }
    return [{ heading: group.caption, items: group.children.map(node => menuItem(node, on)) }]
  })
}

/** The name of the side menu's landmark: after the part of the documentation it lists, or "Sections" on the home, which lists the four */
export function docsMenuLabel(groups: readonly DocsNavGroup[], path: string): string {
  const section = sectionOfPath(groups, path)
  return section ? `${section.label} pages` : 'Sections'
}

/**
 * The path above the title of the page at `path`: its part of the documentation, then the pages above it, each a link. None on the home, on the
 * first page of a part (the path would name the page itself) and on a path the navigation does not have.
 */
export function docsCrumbs(groups: readonly DocsNavGroup[], path: string): Array<{ title: string, path: string }> {
  const open = openChain(groups, path)
  const section = open && sectionOfGroup(groups[open.group]!)
  if (!open || !section || section.to === path)
    return []
  const titles = new Map(walkOrder(groups).map(page => [page.path, page.title]))
  return [
    { title: section.label, path: section.to },
    ...open.ancestors.map(ancestor => ({ title: titles.get(ancestor)!, path: ancestor })),
  ]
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

/** The page of one resolution of a provider's network */
const RESOLUTION_PAGE = /\/data\/provider\/[^/]+\/[^/]+\/(?:\d+_minutes?|\d+_hours|hourly|subdaily|daily|monthly|annual)$/

/**
 * The page before and the page after the one at `path` in the walk: null at either end, both null for a path the navigation does not have, and no
 * page before that is in another part: the last page of a part would be named by its own title alone ("hourly"). The home is in no part.
 */
export function neighbours(groups: readonly DocsNavGroup[], path: string): [{ title: string, path: string } | null, { title: string, path: string } | null] {
  // one part of the documentation after another, in the order of the header, so that "Next" leaves a part only at its end
  const rank = (group: DocsNavGroup) => DOCS_SECTIONS.findIndex(section => section === sectionOfGroup(group))
  const sorted = [...groups].sort((a, b) => rank(a) - rank(b))
  const order = walkOrder(sorted)
  const at = order.findIndex(page => page.path === path)
  if (at < 0)
    return [null, null]
  // a resolution's title alone ("Hourly") is the same under every network: its links name the network too
  const named = (page: { title: string, path: string } | null) => {
    if (!page || !RESOLUTION_PAGE.test(page.path))
      return page
    const network = order.find(other => other.path === page.path.slice(0, page.path.lastIndexOf('/')))
    return network ? { title: `${network.title}, ${page.title.toLowerCase()}`, path: page.path } : page
  }
  const before = order[at - 1]
  const from = before ? sectionOfPath(sorted, before.path) : null
  return [from && from !== sectionOfPath(sorted, path) ? null : named(before ?? null), named(order[at + 1] ?? null)]
}
