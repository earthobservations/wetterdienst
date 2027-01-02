// The head and a text for a client that runs no script (GH-3497, GH-4668). The pages are rendered on the server, so the HTML that a crawler or a link
// preview (Slack, Mastodon, a messenger) fetches holds the page's text. What the server writes into it here is the head of the path from the lists it
// holds (`server/plugins/seo-head.ts`) and a `<noscript>` summary of the page. These tags are the head's authority: where the page's own render has a tag
// of the same name (`app/app.vue` writes the same ones, for the page the script goes on to show in the visitor's language), the server's replaces it, so
// that each tag is in the page once.
//
// The head is written in the language of the URL (GH-4106, GH-4669): `/de/about` is German and `/about` English, whoever asks and with whatever
// `Accept-Language` or cookie, which is what the app renders for the URL as well (`shared/utils/locales.ts` and the catalogs are the same
// for both), so the shell and the page agree about the language of one URL, and a crawler is always told the page it asked for. The tags
// that name the page's other languages (`hreflang`) are written here too.
import type { SeoDocsPage } from '../../shared/utils/docs-pages'
import type { Crumb } from '../../shared/utils/json-ld'
import type { LocaleCode } from '../../shared/utils/locales'
import type { SeoProvider } from '../../shared/utils/seo'
import cs from '../../i18n/locales/cs.json'
import da from '../../i18n/locales/da.json'
import deHh from '../../i18n/locales/de-hh.json'
import de from '../../i18n/locales/de.json'
import en from '../../i18n/locales/en.json'
import es from '../../i18n/locales/es.json'
import fr from '../../i18n/locales/fr.json'
import it from '../../i18n/locales/it.json'
import lb from '../../i18n/locales/lb.json'
import nl from '../../i18n/locales/nl.json'
import pl from '../../i18n/locales/pl.json'
import { breadcrumbLd, graphLd, jsonLdScript, siteLd } from '../../shared/utils/json-ld'
import { languageMoveScript } from '../../shared/utils/language-move'
import { DEFAULT_LOCALE, isLocalizedPath, localeOf, localizedPath, splitLocalePath } from '../../shared/utils/locales'
import { alternateLinks, canonicalUrl, docsTrail, findDocsPage, findProvider, findSeoRoute, HOME_TITLE_KEY, isNotIndexed, normalizePath, notIndexedTitleKey, OG_IMAGE, OG_IMAGE_ALT_KEY, providerIdOfPath, providerPath, providerSeoText, siteOrigin } from '../../shared/utils/seo'

export type SeoLocale = LocaleCode

const MESSAGES: Record<SeoLocale, unknown> = { 'de': de, 'en': en, 'fr': fr, 'es': es, 'it': it, 'pl': pl, 'nl': nl, 'cs': cs, 'da': da, 'lb': lb, 'de-hh': deHh }
const SITE_NAME = 'Wetterdienst'

/** The text under a dotted key (`seo.pages.api`) of a catalog, or the key if there is none: a hole shows. */
export function message(locale: SeoLocale, key: string): string {
  let node: unknown = MESSAGES[locale]
  for (const part of key.split('.')) {
    if (node === null || typeof node !== 'object')
      return key
    node = (node as Record<string, unknown>)[part]
  }
  return typeof node === 'string' ? node : key
}

/** A text of a catalog with its `{slots}` filled in, as vue-i18n does for the script's. */
function translate(locale: SeoLocale, key: string, values: Record<string, string> = {}): string {
  return message(locale, key).replace(/\{(\w+)\}/g, (slot, name: string) => values[name] ?? slot)
}

/** `og:locale` takes a language and a territory with an underscore (`de_DE`, `nds_DE` for Low German), as the table of the locales has it (`app/app.vue`) */
function ogLocale(locale: SeoLocale): string {
  return localeOf(locale).ogLocale
}

/**
 * The language and the page a request path is (GH-4669): the prefix says the language and is not part of the page's path.
 *
 * @param requestPath The path of the request, `/de/about`
 * @returns The language, the path of the page without the prefix, and whether the URL is a page at all: the documentation and the widget have no URL of
 * another language than English (`/de/docs/usage` is no page, and is told as one the server does not know)
 */
export function pageOfRequestPath(requestPath: string): { locale: SeoLocale, path: string, page: boolean } {
  const split = splitLocalePath(normalizePath(requestPath))
  if (!isLocalizedPath(split.path) && split.path !== normalizePath(requestPath))
    return { locale: split.locale, path: normalizePath(requestPath), page: false }
  return { ...split, page: true }
}

/** Text as it may stand in HTML, in an attribute as well. */
export function escapeHtml(text: string): string {
  return text
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
}

/**
 * The title of a page: its name and the app's, as `app/app.vue` writes it; the home page's is the sentence that says
 * what the site is.
 *
 * @param locale The language
 * @param path The path of the page
 * @param providers The providers of the backend, whose pages are named by their provider
 * @param docs The pages of the documentation, each titled by its own title (told from the others', GH-4667)
 * @returns The text of `<title>`
 */
export function pageTitle(locale: SeoLocale, path: string, providers: readonly SeoProvider[] = [], docs: readonly SeoDocsPage[] = []): string {
  const page = findDocsPage(path, docs)
  if (page)
    return `${page.seoTitle} - ${SITE_NAME}`
  const provider = findProvider(path, providers)
  if (provider)
    return providerSeoText(provider, locale, (key, values) => translate(locale, key, values)).title
  const route = findSeoRoute(path)
  // a page out of the index names itself as it does in the browser (GH-4777), not as the site
  const ownTitle = route ? undefined : notIndexedTitleKey(path)
  if (ownTitle)
    return `${message(locale, ownTitle)} - ${SITE_NAME}`
  if (!route || route.title === HOME_TITLE_KEY)
    return message(locale, HOME_TITLE_KEY)
  return `${message(locale, route.title)} - ${SITE_NAME}`
}

/** The pages whose tool runs in the browser alone (GH-4668): a visitor with no script has the page's text and is told that the tool needs one */
const TOOL_PATHS: ReadonlySet<string> = new Set(['/', '/explorer', '/meteogram', '/stripes', '/climate', '/compare', '/history', '/map', '/radar', '/kostra', '/query', '/settings', '/places', '/widget'])

const NOSCRIPT_STYLE = '.app-nav-pending{visibility:visible}.noscript-summary{max-width:80rem;margin:0 auto;padding:.5rem 1rem;font-size:.875rem;line-height:1.4;color:#475569;font-family:sans-serif}.noscript-summary p{margin:.25rem 0}'

function needsScript(path: string): boolean {
  return TOOL_PATHS.has(normalizePath(path).toLowerCase())
}

export interface SeoHead {
  /** The `lang` of `<html>`: the language tag of the page (`de`, and `nds` for `de-hh`) */
  lang: string
  /** The `<title>` text, not escaped */
  title: string
  /** The tags to put in `<head>` (not the title) */
  tags: string
  /** The structured data (`<script type="application/ld+json">`) of the page, or an empty text where the page has none */
  jsonLd: string
  /** The `<noscript>` block to put in `<body>` */
  noscript: string
  /** Whether the page asks to be left out of the index */
  noindex: boolean
  /** The script that takes a visitor who picked a language to the page in it (`shared/utils/language-move.ts`), put first in `<head>`; empty for a page that has no URL of another language, an address that has a prefix and one that is no page */
  earlyScript: string
  /** Whether the server knows what the path is: false for a provider's or a documentation page its lists do not name, where the page's own head is kept and the site's only fills what it lacks */
  known: boolean
}

/**
 * What the shell of a path says about the page.
 *
 * @param path The path of the page, without the prefix of its language (`pageOfRequestPath` takes it off a request's)
 * @param locale The language of the page
 * @param siteUrl The `siteUrl` of the runtime configuration
 * @param providers The providers of the backend (`server/utils/seoProviders.ts`), none if its list is not known
 * @param docs The pages of the documentation (`server/utils/seoDocs.ts`), none if the build has none: such a path is then told as the site
 * @returns The title, the tags and the text. The page of a provider of the list is told by its provider (GH-4119). A
 * path that is no page of the index (the page of an id the list does not have, a path the router does not know) is
 * told as the site: its own page tells more once the script has run, and a canonical link that named the home page
 * for a path that is not would be wrong.
 */
export function seoHead(path: string, locale: SeoLocale, siteUrl: unknown, providers: readonly SeoProvider[] = [], docs: readonly SeoDocsPage[] = []): SeoHead {
  const provider = findProvider(path, providers)
  const route = findSeoRoute(path)
  const docsPage = findDocsPage(path, docs)
  const noindex = isNotIndexed(path)
  const providerText = provider ? providerSeoText(provider, locale, (key, values) => translate(locale, key, values)) : undefined
  const description = docsPage?.description ?? providerText?.description ?? message(locale, route?.description ?? 'seo.description')
  const title = docsPage ? pageTitle(locale, path, [], docs) : (providerText?.title ?? pageTitle(locale, path))
  const canonicalPath = docsPage?.route ?? (provider ? providerPath(provider.provider) : route?.path)
  const origin = siteOrigin(siteUrl)
  // the page's versions in every language, which each of them names (itself included), with `x-default` for the English one (GH-4669)
  const alternates = canonicalPath ? alternateLinks(siteUrl, canonicalPath) : []
  const image = `${origin}${OG_IMAGE.path}`
  const meta = (attribute: 'name' | 'property', name: string, content: string) =>
    `<meta ${attribute}="${name}" content="${escapeHtml(content)}">`

  const tags = [
    meta('name', 'description', description),
    ...(noindex ? [meta('name', 'robots', 'noindex')] : []),
    ...(canonicalPath ? [`<link rel="canonical" href="${escapeHtml(canonicalUrl(siteUrl, canonicalPath, locale))}">`] : []),
    ...alternates.map(link => `<link rel="alternate" hreflang="${link.hreflang}" href="${escapeHtml(link.href)}">`),
    meta('property', 'og:type', 'website'),
    meta('property', 'og:site_name', SITE_NAME),
    meta('property', 'og:title', title),
    meta('property', 'og:description', description),
    ...(canonicalPath ? [meta('property', 'og:url', canonicalUrl(siteUrl, canonicalPath, locale))] : []),
    meta('property', 'og:locale', ogLocale(locale)),
    meta('property', 'og:image', image),
    meta('property', 'og:image:type', 'image/png'),
    meta('property', 'og:image:width', String(OG_IMAGE.width)),
    meta('property', 'og:image:height', String(OG_IMAGE.height)),
    meta('property', 'og:image:alt', message(locale, OG_IMAGE_ALT_KEY)),
    meta('name', 'twitter:card', 'summary_large_image'),
    meta('name', 'twitter:title', title),
    meta('name', 'twitter:description', description),
    meta('name', 'twitter:image', image),
    meta('name', 'twitter:image:alt', message(locale, OG_IMAGE_ALT_KEY)),
  ].join('')

  // the structured data: what the site is on the home page, and the place in the site of every other page that is in the index
  const crumb = (name: string, canonical: string): Crumb => ({ name, url: canonicalUrl(siteUrl, canonical, locale) })
  const home = crumb(message(locale, 'nav.home'), '/')
  let nodes: unknown[] = []
  if (!noindex && docsPage) {
    nodes = [breadcrumbLd([home, ...docsTrail(docsPage, docs).map(page => crumb(page.title, page.route))])]
  }
  else if (!noindex && provider) {
    nodes = [breadcrumbLd([home, crumb(message(locale, 'providers.title'), '/providers'), crumb(provider.name_english, providerPath(provider.provider))])]
  }
  else if (!noindex && route) {
    nodes = route.path === '/'
      ? siteLd({ origin, name: SITE_NAME, description: message(locale, 'seo.description'), language: localeOf(locale).tag, url: canonicalUrl(siteUrl, '/', locale) })
      : [breadcrumbLd([home, crumb(message(locale, route.title), route.path)])]
  }
  const jsonLd = nodes.length > 0 ? jsonLdScript(graphLd(nodes), requestPathOf(path, locale)) : ''

  // What a visitor with no script is told (GH-4668): the summary of the page, which is its description, and, for a page with a tool in it, that the tool
  // needs the script. The page's text, its headings and its links are in the page itself, which the server sends whole.
  // The header's tabs are hidden until the script has measured them (`app-nav-pending`): with no script they stay, so they are shown; and the summary has the
  // measure of the page's frame above the header, not the browser's unstyled text.
  const noscript = `<noscript><style>${NOSCRIPT_STYLE}</style><div class="noscript-summary"><p>${escapeHtml(description)}</p>`
    + `${needsScript(path) ? `<p>${escapeHtml(message(locale, 'seo.noscript'))}</p>` : ''}</div></noscript>`

  const known = (providerIdOfPath(path) === undefined || provider !== undefined) && (!/^\/docs(?:\/|$)/.test(normalizePath(path)) || docsPage !== undefined)
  // the page of an address with no prefix that is a page with a URL for each language: the index's pages, a provider's, and the settings. A provider's
  // whether or not the list has it: right after a start the server may have no list yet, and the visitor's language is not the list's to decide (GH-4909)
  const moves = locale === DEFAULT_LOCALE && isLocalizedPath(normalizePath(path)) && (route !== undefined || providerIdOfPath(path) !== undefined || noindex)
  return { lang: localeOf(locale).tag, title, tags, jsonLd, noscript, noindex, earlyScript: moves ? languageMoveScript() : '', known }
}

/** A `<meta>` or `<link>` tag: its attributes are read as quoted values, so a `>` inside one (a description that says `a -> b`) does not end the tag */
const HEAD_TAG = /<(?:meta|link)(?:\s+[^\s=>/]+(?:="[^"]*")?)*\s*\/?>/g

/** The identity of a head tag: `name:description`, `property:og:title` or `canonical`, or undefined for one the server never writes */
function tagKey(tag: string): string | undefined {
  const attributes = new Map([...tag.matchAll(/\s([^\s=>/]+)="([^"]*)"/g)].map(match => [match[1]!, match[2]!] as const))
  if (tag.startsWith('<link')) {
    if (attributes.get('rel') === 'alternate' && attributes.has('hreflang'))
      return `alternate:${attributes.get('hreflang')}`
    return attributes.get('rel') === 'canonical' ? 'canonical' : undefined
  }
  const name = attributes.get('name')
  const property = attributes.get('property')
  return name === undefined ? (property === undefined ? undefined : `property:${property}`) : `name:${name}`
}

/**
 * The part of the head without the tags that `written` has as well (same `name`, `property` or canonical link).
 *
 * @param part A part of the head the page's render wrote
 * @param written The tags the server writes
 * @returns The part, with the tags of the same identity left out
 */
export function withoutTagsOf(part: string, written: string): string {
  const keys = new Set([...written.matchAll(HEAD_TAG)].map(match => tagKey(match[0])).filter((key): key is string => key !== undefined))
  return part.replace(HEAD_TAG, (tag) => {
    const key = tagKey(tag)
    return key !== undefined && keys.has(key) ? '' : tag
  })
}

/**
 * The HTML sections of the shell with the head of a path put into them.
 *
 * @param sections The `head`, `bodyPrepend` and `htmlAttrs` sections of Nitro's `render:html`, which the call changes
 * @param sections.head The strings of `<head>`: the app's own `<title>` is replaced and the tags are added
 * @param sections.bodyPrepend The strings put at the start of `<body>`: the `<noscript>` is added
 * @param sections.htmlAttrs The attributes of `<html>`: `lang` is added where there is none
 * @param head The result of `seoHead`
 */
export function applySeoHead(
  sections: { head: string[], bodyPrepend: string[], htmlAttrs: string[] },
  head: SeoHead,
): void {
  const title = `<title>${escapeHtml(head.title)}</title>`
  if (!head.known) {
    // the site's head for a path the lists do not name (they are empty: the backend was slow for the server, or down): the page's own render may know better, as it asked
    // the backend itself, so what it wrote stays and the site's fills in what it did not
    const page = sections.head.join('')
    const present = new Set([...page.matchAll(HEAD_TAG)].map(match => tagKey(match[0])).filter((key): key is string => key !== undefined))
    if (!/<title>/.test(page))
      sections.head.push(title)
    sections.head.push([...head.tags.matchAll(HEAD_TAG)].map(match => match[0]).filter((tag) => {
      const key = tagKey(tag)
      return key === undefined || !present.has(key)
    }).join(''))
    // a provider's page that the empty list does not name moves to the visitor's language all the same (GH-4909)
    if (head.earlyScript)
      sections.head.unshift(`<script>${head.earlyScript}</script>`)
    sections.bodyPrepend.push(head.noscript)
    if (!sections.htmlAttrs.some(part => /\blang=/.test(part)))
      sections.htmlAttrs.push(`lang="${head.lang}"`)
    return
  }
  // the page's own render writes the same tags (GH-4668): the ones this writes replace them, so that each is in the page once
  const replaced = sections.head.map(part => withoutTagsOf(part.replace(/<title>[\s\S]*?<\/title>/, () => title), head.tags))
  sections.head.splice(0, sections.head.length, ...replaced)
  if (!replaced.some(part => part.includes(title)))
    sections.head.push(title)
  // the first thing of the head: where the visitor picked a language, the page is replaced by the one in it before anything else is read (the element gets the nonce of the response, as the structured data's does)
  if (head.earlyScript)
    sections.head.unshift(`<script>${head.earlyScript}</script>`)
  sections.head.push(head.tags)
  // a head element of its own: nuxt-security reads each element for its tags to put the nonce on, which stays out of the page's tags
  if (head.jsonLd)
    sections.head.push(head.jsonLd)
  sections.bodyPrepend.push(head.noscript)
  if (!sections.htmlAttrs.some(part => /\blang=/.test(part)))
    sections.htmlAttrs.push(`lang="${head.lang}"`)
}

/** The path of a page as it is requested in its language (`/about` is `/de/about` for German; the documentation has no prefix): what the browser's `route.path` is, which the page compares the structured data's path with */
function requestPathOf(path: string, locale: SeoLocale): string {
  const bare = normalizePath(path)
  return isLocalizedPath(bare) ? normalizePath(localizedPath(locale, bare)) : bare
}
