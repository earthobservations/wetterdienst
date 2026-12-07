// The navigation of the documentation (GH-3419): the tree of the pages as `queryCollectionNavigation` gives it, shown without the
// addresses the server answers and with the documentation's home first. Pure: the tree is handed to it.

export interface DocsNavigationNode {
  title: string
  path: string
  children?: DocsNavigationNode[]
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

/**
 * The nodes the navigation shows. The content tree has one root, `/docs`, whose children are the pages and the folders of the
 * toctrees in their order, the home (`docs/index.md`, as a folder's own page is the first of the folder) first: those are the
 * nodes. The home is put first where the tree does not have it, so that it is an entry of the navigation whatever the tree is.
 */
export function docsNavigation<T extends DocsNavigationNode>(roots: readonly T[] | null | undefined): Array<DocsNavigationNode | T> {
  const list = roots ?? []
  const root = list.length === 1 && list[0]!.path === DOCS_HOME ? list[0]! : undefined
  const nodes = (root ? (root.children ?? []) as T[] : [...list]).filter(node => !SERVER_ROUTES.includes(node.path))
  if (root && !nodes.some(node => node.path === DOCS_HOME))
    return [{ title: root.title, path: DOCS_HOME }, ...nodes]
  return nodes
}
