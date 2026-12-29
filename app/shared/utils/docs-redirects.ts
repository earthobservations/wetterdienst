// The addresses the documentation had at Read the Docs, answered with a redirect (GH-3419). After the cut-over Read the Docs sends
// `/en/latest/<path>` and `/en/stable/<path>` to `https://<app>/docs/<path>`, the path as Sphinx published it: `.html` kept. The app's pages
// have no ending, so each of those paths is one of three things, and the table below says which:
//
//   a page             `usage/restapi.html` is `/docs/usage/restapi`, `usage/index.html` is `/docs/usage`, `index.html` is `/docs`
//   a file of Sphinx   the index of the words (`genindex.html`), its search (`search.html`), the sources of the pages (`_sources/`), the
//                      theme's files (`_static/`), the list of the objects another project's Sphinx reads (`objects.inv`): the app has none of
//                      them, so they lead to the documentation's home, which is where a reader of the old address can find the page
//   an image           `_images/<name>` and `_static/icon.svg`: the two charts lead to the page whose live example replaced them, the icon to the
//                      app's own
//
// The images the app itself served at `/_doc-assets/<name>` (`docs/assets`, until GH-5175) lead on the same way.
//
// What Sphinx published is what a build of `docs/` writes (the `html` builder of the `docs/conf.py` that was removed with Sphinx: `sphinx_book_theme`, `autodoc2` with `apidocs`
// excluded, `html_logo`, MyST-NB): the `.html` of every page, `genindex.html`, `search.html`, `searchindex.js`, `objects.inv`, `_sources/<page>.md`,
// `_static/**` and `_images/*`. `py-modindex.html` and `apidocs/**` are what an `autodoc2` or Python-domain build adds, which earlier builds of
// the project published, so they are here as well. A fragment (`#heading`) is not sent to the server: the browser keeps it across the redirect when
// `Location` has none (RFC 9110, 10.2.2), and the page follows the ids Sphinx gave the headings (`aliases`).
//
// A path that is a page of Sphinx's and none of the app's (a page that was never there) gets the app's own 404 page at its address.
//
// A page that was divided among others (`docs-moved.ts`, GH-4672: `usage/app`) leads to the page that stands for it, with or without `.html`, and its `.md` to
// that page's `.md`; the anchors it had are led on from there by the page of the documentation, since the server never sees them.

import { MOVED_PAGES } from './docs-moved'

/** Where the images that Sphinx published (`_images/` and `_static/`) lead */
export const SPHINX_IMAGES: Readonly<Record<string, string>> = {
  'interpolation.png': '/docs/usage/interpolation',
  'summary.png': '/docs/usage/interpolation/method',
  'icon.svg': '/icon.svg',
}

/** Where the files the app served at `/_doc-assets/` lead: the logo's variants, which are files of the repository alone now, to the app's own */
export const ASSET_IMAGES: Readonly<Record<string, string>> = {
  ...SPHINX_IMAGES,
  'icon-avatar.svg': '/icon.svg',
  'icon-avatar-500.png': '/icon.svg',
  'logo.png': '/icon.svg',
  'social-preview.png': '/og-image.png',
}

const lookUp = (table: Readonly<Record<string, string>>, name: string) => Object.hasOwn(table, name) ? table[name]! : null

const HOME = '/docs'

interface Rule {
  /** What the path of the request is matched against: the whole of it, below `/docs/` */
  pattern: RegExp
  /** Where it leads, from the groups of the match */
  to: (match: RegExpExecArray) => string
}

/** The pages that were divided among others: the page's address, `.html` and `.md` alike, is the page that stands for it */
const MOVED_RULES: readonly Rule[] = MOVED_PAGES.flatMap((moved) => {
  const below = moved.from.slice('/docs/'.length).replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  return [
    { pattern: new RegExp(`^${below}(?:\\.html)?$`), to: () => moved.to },
    { pattern: new RegExp(`^${below}\\.md$`), to: () => `${moved.to}.md` },
  ]
})

// The pages of the river networks, removed in 0.212.0 (GH-5282): their folders, and their pages of the time reference
const RIVER_PAGES = '(?:data/provider/(?:wsv|eaufrance|ea|imgw/hydrology)|data/time_reference/(?:wsv|eaufrance|ea))(?:/.*)?'

/** The passage that stands for them; the server cannot see an anchor an old link had, and needs none */
export const RIVER_DATA = `${HOME}/data/overview#river-data`

const REMOVED_RULES: readonly Rule[] = [
  { pattern: new RegExp(`^${RIVER_PAGES}\\.md$`), to: () => `${HOME}/data/overview.md` },
  { pattern: new RegExp(`^${RIVER_PAGES}(?:\\.html)?$`), to: () => RIVER_DATA },
]

/** In order: the first rule that matches decides */
const RULES: readonly Rule[] = [
  ...MOVED_RULES,
  ...REMOVED_RULES,
  // files of Sphinx with no counterpart
  { pattern: /^(?:genindex|search|py-modindex|404)\.html$/, to: () => HOME },
  { pattern: /^(?:objects\.inv|searchindex\.js|\.buildinfo)$/, to: () => HOME },
  { pattern: /^(?:_sources|apidocs)(?:\/.*)?$/, to: () => HOME },
  // an image or a file of the theme: where the image leads, else the home
  { pattern: /^(?:_images|_static)\/([\w.-]+)$/, to: match => lookUp(SPHINX_IMAGES, match[1]!) ?? HOME },
  { pattern: /^_static(?:\/.*)?$/, to: () => HOME },
  // pages
  { pattern: /^index\.html$/, to: () => HOME },
  { pattern: /^(.+)\/index\.html$/, to: match => `${HOME}/${match[1]}` },
  { pattern: /^(.+)\.html$/, to: match => `${HOME}/${match[1]}` },
]

/**
 * Where an old address leads: the path to redirect to, or null for one that is not an old address (a page of the app, a file it serves). The path is the
 * request's, without its query (which is dropped: a Sphinx search's `?q=` and `?highlight=` mean nothing here), still encoded, so what it leads to is
 * encoded as well and holds nothing a header could not.
 */
export function docsRedirect(path: string): string | null {
  const [pathname = ''] = path.split('?', 1)
  if (pathname.startsWith('/_doc-assets/'))
    return lookUp(ASSET_IMAGES, pathname.slice('/_doc-assets/'.length))
  if (!pathname.startsWith('/docs/'))
    return null
  const below = pathname.slice('/docs/'.length)
  for (const rule of RULES) {
    const match = rule.pattern.exec(below)
    if (match)
      return rule.to(match)
  }
  return null
}
