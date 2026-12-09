// The images of the app's own site in a page of the documentation (GH-4586): the home shows the live climate stripes by the hosted instance's
// address (`https://wetterdienst.eobs.org/stripes.svg?...`), which is how the Markdown is read on GitHub and what "Copy page" and llms.txt hand
// out (the served `.md` keeps it). The app draws the page under `img-src 'self'`, so where it runs on another origin (`pnpm dev`, a preview, a
// self-hosted instance) the picture would be refused; drawn from the origin the page is on, every instance shows its own. This is the rendering's
// step: the page's tree is handed to the renderer with those addresses made origin-relative, and nothing else of it is touched. Only the canonical
// spelling of the address (`https://wetterdienst.eobs.org/...`, as `docs/` writes it) in the `src` of an `img` is taken: the pages have no other.

import { DEFAULT_SITE_URL } from './seo'

/** The address of an image of the app's own site as a path of the origin the page is on, or the address unchanged where it is another host's */
export function ownImageSrc(src: string): string {
  // (a tab or a line break is dropped by the browser's parser, so `/<tab>/host` would be `//host`: such an address is left alone)
  if (!src.startsWith(DEFAULT_SITE_URL) || /[\t\n\r]/.test(src))
    return src
  const rest = src.slice(DEFAULT_SITE_URL.length)
  // `https://wetterdienst.eobs.org.example/x` is another host's: the site's own address ends at a path, a query or a fragment
  // (and `//` after the host would be another host's protocol-relative address, so that is left alone as well)
  if (rest === '' || /^[?#]/.test(rest))
    return `/${rest}`
  return /^\/(?![/\\])/.test(rest) ? rest : src
}

type Node = unknown

function rewritten(node: Node): Node {
  if (!Array.isArray(node))
    return node
  const [tag, props, ...children] = node as [unknown, Record<string, unknown> | undefined, ...Node[]]
  const src = typeof props?.src === 'string' ? props.src : undefined
  const own = tag === 'img' && src !== undefined && ownImageSrc(src) !== src
  // a copy is made once something below has changed, never for a page that has nothing to change
  let next: Node[] | undefined
  for (const [at, child] of children.entries()) {
    const changed = rewritten(child)
    if (changed !== child) {
      next ??= [...children]
      next[at] = changed
    }
  }
  if (!own && !next)
    return node
  return [tag, own ? { ...props, src: ownImageSrc(src!) } : props, ...(next ?? children)]
}

/**
 * The page with the images of the app's own site drawn from the origin it is on. The page is the one `queryCollection('docs')` gives, whose
 * `body` is a minimark tree (`['img', { src, alt }]` among the nodes); the same object comes back where there is nothing to change, and a copy
 * where there is, so the page the data store holds stays as it is.
 */
export function withOwnImages<T extends object>(page: T): T {
  const body = (page as { body?: { value?: unknown } }).body
  if (!body || !Array.isArray(body.value))
    return page
  let value: Node[] | undefined
  for (const [at, node] of (body.value as Node[]).entries()) {
    const changed = rewritten(node)
    if (changed !== node) {
      value ??= [...(body.value as Node[])]
      value[at] = changed
    }
  }
  if (!value)
    return page
  return { ...page, body: { ...body, value } }
}
