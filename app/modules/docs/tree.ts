// The tree of the pages, from the `{toctree}` blocks of `docs/` (GH-3419): what Sphinx reads as the order and the hierarchy of the
// navigation is here the numbers in the names of the content files (Nuxt Content sorts a folder by them and strips them from the
// routes), so that the navigation of the app is the table of contents of the documentation, and the toctrees stay the one place that
// says it. Pure: the entries of each page's toctree are handed to it.
//
// The pages are visited depth first from `index.md`, the entries of each toctree in the order written, so a page that two toctrees
// name stands where the first does. A folder takes the place of its first page, and its `index.md` stands first in it (as Sphinx's
// `usage/index.md` heads its pages). A page that no toctree names is a problem (Sphinx warns "document isn't included in any toctree")
// and is put last, so that the build still has it.

import { resolvePath } from './convert'

export interface PagePlan {
  /** The page below `docs/`, `usage/restapi.md` */
  file: string
  /** The numbered path of the content file, `002.usage/003.restapi.md`; `index.md` is `000.index.md` */
  tree: string
  /** The route of the page: the path without the numbers and without `index` (`/docs/usage/restapi`, `/docs/usage`, `/docs`) */
  route: string
}

export interface TreePlan {
  pages: PagePlan[]
  problems: string[]
}

/** How wide the numbers are: Content orders by the name as text, so `010` stands after `009` */
const WIDTH = 3

/** The route of a numbered tree path (`002.usage/000.index.md` is `/docs/usage`) */
export function routeOfTree(tree: string): string {
  const parts = tree.replace(/\.md$/, '').split('/').map(part => part.replace(/^\d+\./, ''))
  if (parts[parts.length - 1] === 'index')
    parts.pop()
  return parts.length ? `/docs/${parts.join('/')}` : '/docs'
}

/** The page a toctree entry names, from the folder of the page that has it (`Title <path>` and `path` with or without `.md`), or null for a link to another site */
export function entryTarget(from: string, entry: string): string | null {
  const named = /<([^>]+)>$/.exec(entry)
  const path = (named ? named[1]! : entry).trim()
  if (/^[a-z][a-z0-9+.-]*:/i.test(path))
    return null
  return resolvePath(from, path.endsWith('.md') ? path : `${path}.md`)
}

/** The title a toctree entry gives its page (`Title <path>`), or null for an entry that is only a path */
export function entryTitle(entry: string): string | null {
  const open = entry.endsWith('>') ? entry.lastIndexOf('<') : -1
  return open > 0 ? entry.slice(0, open).trim() || null : null
}

function pad(n: number): string {
  return String(n).padStart(WIDTH, '0')
}

export function planTree(files: readonly string[], toctreeOf: (file: string) => readonly string[]): TreePlan {
  const known = new Set(files)
  const problems: string[] = []
  const order: string[] = []
  const seen = new Set<string>()
  const visit = (file: string, from: string) => {
    if (!known.has(file)) {
      problems.push(`${from}: the toctree names ${file}, which is not a page`)
      return
    }
    if (seen.has(file))
      return
    seen.add(file)
    order.push(file)
    for (const entry of toctreeOf(file)) {
      const target = entryTarget(file, entry)
      if (target !== null)
        visit(target, file)
    }
  }
  visit('index.md', 'docs')
  for (const file of [...files].sort()) {
    if (!seen.has(file)) {
      problems.push(`${file}: no toctree names the page`)
      seen.add(file)
      order.push(file)
    }
  }

  // the number of each name in its folder: the rank of the first page (in the visit's order) that is in it, the folder's `index.md` first
  const rank = new Map<string, number>()
  order.forEach((file, at) => {
    const parts = file.split('/')
    for (let depth = 1; depth <= parts.length; depth++) {
      const key = parts.slice(0, depth).join('/')
      if (!rank.has(key))
        rank.set(key, at)
    }
  })
  const siblings = new Map<string, string[]>()
  for (const key of rank.keys()) {
    // the `index.md` of a folder is not numbered with the pages (it is 000), so that they count from 1
    if (key === 'index.md' || key.endsWith('/index.md'))
      continue
    const parent = key.includes('/') ? key.slice(0, key.lastIndexOf('/')) : ''
    siblings.set(parent, [...siblings.get(parent) ?? [], key])
  }
  const number = new Map<string, number>()
  for (const keys of siblings.values()) {
    keys.sort((a, b) => rank.get(a)! - rank.get(b)!)
    keys.forEach((key, at) => number.set(key, at + 1))
  }

  const pages = order.map((file) => {
    const parts = file.split('/')
    const tree = parts.map((part, at) => {
      const key = parts.slice(0, at + 1).join('/')
      return `${part === 'index.md' ? pad(0) : pad(number.get(key)!)}.${part}`
    }).join('/')
    return { file, tree, route: routeOfTree(tree) }
  })
  return { pages, problems }
}
