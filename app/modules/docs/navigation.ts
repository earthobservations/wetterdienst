// The navigation of the documentation (GH-3419): the toctrees of `docs/` as the groups of the sidebar, as Sphinx reads them. The
// toctrees of the root, `docs/index.md`, are the groups, each with its `:caption:`; the entries of one are its pages, in the order
// written; a page's own toctrees are the pages below it. A toctree's `:section:` (GH-4672) names the part of the documentation its group
// belongs to (`Web app`, `Library & API`): it holds for the toctrees after it until another names one, and the sidebar puts it as a heading
// over its groups. Where any toctree names a section the home stands in a group of its own above them (it belongs to none). A page's title is its toctree entry's (`Title <path>`) where it has one, else
// its own. The routes stay the file paths. Pure: the pages and their toctrees are handed to it.
//
// The home, which no toctree names, is the first page of the first group. A caption with one page that has a toctree of its own is
// that page's group (`Data`: `data/index.md` and what it names), not a group of one folder of pages. A page that two toctrees name stands
// where the first does and is a problem (Sphinx lists it twice); one that none names is put in a last group and is a problem too.

import type { DocsNavGroup, DocsNavNode } from '../../app/utils/docs-navigation'
import type { Toctree } from './convert'
import { entryTarget, entryTitle } from './tree'

/** The page of a resolution of a provider's network */
const RESOLUTION_PAGE = /^data\/provider\/[^/]+\/[^/]+\/(\d+_(?:minutes?|hours?)|hourly|subdaily|daily|monthly|annual)\.md$/

/** The menu says a resolution in words (`10 minutes`, `Daily`), whatever the page's title or its toctree entry says (GH-5029) */
function resolutionWords(file: string): string | undefined {
  const name = RESOLUTION_PAGE.exec(file)?.[1]?.replace('_', ' ')
  return name && name[0]!.toUpperCase() + name.slice(1)
}

export interface NavigationPage {
  title: string
  toctrees: readonly Toctree[]
}

export interface NavigationResult {
  groups: DocsNavGroup[]
  problems: string[]
}

export function buildNavigation(
  pages: ReadonlyMap<string, NavigationPage>,
  routeOf: (file: string) => string,
): NavigationResult {
  const problems: string[] = []
  const placed = new Set<string>(['index.md'])

  function nodeOf(file: string, title: string | null): DocsNavNode {
    const page = pages.get(file)!
    const node: DocsNavNode = { title: resolutionWords(file) ?? title ?? page.title, path: routeOf(file) }
    const below = entriesOf(file, page.toctrees.flatMap(toctree => toctree.entries))
    if (below.length)
      node.children = below
    return node
  }
  // the nodes of a list of entries: a page placed already stands where it was first (and is said), a link to another site or a page
  // that does not exist is not a node (`planTree` says that one)
  function entriesOf(from: string, entries: readonly string[]): DocsNavNode[] {
    const nodes: DocsNavNode[] = []
    for (const entry of entries) {
      const file = entryTarget(from, entry)
      if (file === null || !pages.has(file))
        continue
      if (placed.has(file)) {
        problems.push(`${from}: ${file} is named by a second toctree, so the navigation lists it where the first names it`)
        continue
      }
      placed.add(file)
      nodes.push(nodeOf(file, entryTitle(entry)))
    }
    return nodes
  }

  const home = pages.get('index.md')
  const groups: DocsNavGroup[] = []
  const sectioned = (home?.toctrees ?? []).some(toctree => toctree.section)
  let section: string | undefined
  for (const toctree of home?.toctrees ?? []) {
    section = toctree.section ?? section
    if (!toctree.caption)
      problems.push('index.md: a toctree of the root has no :caption:, which the navigation shows as the name of its group')
    const children = entriesOf('index.md', toctree.entries)
    if (!children.length)
      continue
    const only = children.length === 1 ? children[0]! : undefined
    // a group of one page that has pages of its own is that page's group: the page first (marked `own`, as the sidebar names it), then what it names
    groups.push({
      caption: toctree.caption ?? home!.title,
      ...(section ? { section } : {}),
      children: only?.children?.length ? [{ title: only.title, path: only.path, own: true }, ...only.children] : children,
    })
  }

  const left = [...pages.keys()].filter(file => !placed.has(file)).sort()
  if (left.length) {
    // `planTree` reports these as a problem too; they are still in the navigation, so that no page is lost
    groups.push({ caption: 'Not in a toctree', children: left.map(file => ({ title: pages.get(file)!.title, path: routeOf(file) })) })
  }
  if (home && sectioned)
    groups.unshift({ caption: home.title, children: [{ title: home.title, path: routeOf('index.md') }] })
  else if (home && groups.length)
    groups[0]!.children.unshift({ title: home.title, path: routeOf('index.md') })
  else if (home)
    groups.push({ caption: home.title, children: [{ title: home.title, path: routeOf('index.md') }] })
  return { groups, problems }
}
