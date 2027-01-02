// What a search engine and a link preview are told about the app (GH-3497): which pages are public, what each is
// called and described as, which one stays out of the index, and the sitemap and robots.txt that follow from that.
// One list for the browser (`app/app.vue`, the tags of the page the visitor is on), the server (`server/plugins/
// seo-head.ts`, the tags of the HTML a crawler that runs no script gets, and the two files), and the tests.
import type { SeoDocsPage } from './docs-pages'
import type { LocaleCode } from './locales'
import { DEFAULT_LOCALE, isLocalizedPath, LOCALES, localizedPath } from './locales'

/**
 * The origin the hosted instance answers on. It is the default of `runtimeConfig.public.siteUrl`
 * (`NUXT_PUBLIC_SITE_URL`): an instance of its own sets its address there, so its canonical links, its sitemap and
 * its robots.txt name itself and not the hosted one.
 */
export const DEFAULT_SITE_URL = 'https://wetterdienst.eobs.org'

/**
 * The profiles of the software elsewhere, which the structured data of the home page names as the `sameAs` of its
 * `SoftwareApplication` (GH-4667). Each must be an address of the software's own, not a page that mentions it. The organisation's
 * profiles are `ORGANIZATION_SAME_AS`; the tests pin both lists.
 */
export const SAME_AS: readonly string[] = [
  'https://github.com/earthobservations/wetterdienst',
  'https://pypi.org/project/wetterdienst/',
]

/** The people behind the software, as its licence names them: `Copyright (c) 2018 - 2024 earthobservations` */
export const ORGANIZATION = { name: 'earthobservations', url: 'https://github.com/earthobservations' } as const

/** The profiles of the organisation elsewhere, which the structured data of the home page names as the `sameAs` of its `Organization` (GH-4667) */
export const ORGANIZATION_SAME_AS: readonly string[] = [
  'https://www.linkedin.com/company/75559454/',
]

/** The licence of the software, as the repository states it (`LICENSE.md`, MIT; the app's licence is the library's) */
export const LICENSE_URL = 'https://github.com/earthobservations/wetterdienst/blob/main/LICENSE.md'

/**
 * The image a link preview shows (GH-4667): `public/og-image.png`, 1200 x 630 px (the 1.91:1 that Facebook, LinkedIn, Slack and the
 * large card of X show whole), drawn from the app's icon by `scripts/gen-og-image.mjs`. `tests/unit/head-icons.test.ts` holds the file
 * to this size.
 */
export const OG_IMAGE = { path: '/og-image.png', width: 1200, height: 630 } as const

/** The key of the catalog of the image's alternative text */
export const OG_IMAGE_ALT_KEY = 'seo.imageAlt'

export interface SeoRoute {
  /** The path of the page, which is also the path of its canonical link and of its entry in the sitemap */
  path: string
  /** Other paths that show the same page; they name `path` as their canonical link */
  aliases?: readonly string[]
  /** The key of the catalog (`i18n/locales`) of the page's title; the home page is `seo.title` */
  title: string
  /** The key of the catalog of the page's description */
  description: string
}

/**
 * The pages that are in the index and in the sitemap. A page of `app/pages` is either here or in `NOT_INDEXED`
 * (or is `/providers/[provider]`, whose paths the backend's list of providers makes, `providerIds` below):
 * `tests/unit/seo.test.ts` holds the pages to that, so a new page cannot forget to say what it is.
 */
export const SEO_ROUTES: readonly SeoRoute[] = [
  { path: '/', title: 'seo.title', description: 'seo.description' },
  { path: '/explorer', title: 'explorer.title', description: 'seo.pages.explorer' },
  { path: '/meteogram', title: 'meteogram.title', description: 'seo.pages.meteogram' },
  { path: '/stripes', title: 'stripes.title', description: 'seo.pages.stripes' },
  { path: '/climate', title: 'climate.title', description: 'seo.pages.climate' },
  { path: '/compare', title: 'compare.title', description: 'seo.pages.compare' },
  { path: '/history', title: 'history.title', description: 'seo.pages.history' },
  { path: '/map', title: 'mapTool.title', description: 'seo.pages.map' },
  { path: '/radar', title: 'radar.title', description: 'seo.pages.radar' },
  { path: '/kostra', title: 'kostra.title', description: 'seo.pages.kostra' },
  { path: '/query', title: 'queryPage.title', description: 'seo.pages.query' },
  { path: '/api', title: 'api.title', description: 'seo.pages.api' },
  { path: '/providers', title: 'providers.title', description: 'seo.pages.providers' },
  { path: '/glossary', title: 'glossary.title', description: 'seo.pages.glossary' },
  { path: '/measurement', title: 'measurement.title', description: 'seo.pages.measurement' },
  { path: '/methods', title: 'methods.title', description: 'seo.pages.methods' },
  { path: '/about', title: 'about.title', description: 'seo.pages.about' },
  { path: '/support', title: 'support.title', description: 'seo.pages.support' },
  { path: '/impressum', title: 'impressum.title', description: 'seo.description' },
  { path: '/datenschutz', aliases: ['/privacy'], title: 'footer.privacy', description: 'seo.description' },
]

/** The pages that exist and are left out of the index, each with the reason. They are not in the sitemap. */
export const NOT_INDEXED: Readonly<Record<string, string>> = {
  '/widget': 'the forecast of /meteogram without the page around it, for other sites to frame; not a page to find',
  '/settings': 'the visitor\'s own settings, kept in their browser; nothing a search could show',
  '/places': 'the visitor\'s own saved places, kept in their browser; nothing a search could show',
}

/**
 * The key of the catalog of the title of each page of `NOT_INDEXED` (GH-4777), the one the page names itself by (`useHead({ title })` in
 * `app/pages`), so that the HTML the server sends carries it too: a page that is not in the index is no longer told by the home page's title.
 * `tests/unit/seo.test.ts` holds the keys to those of `NOT_INDEXED` and each title to the page's own.
 */
export const NOT_INDEXED_TITLES: Readonly<Record<string, string>> = {
  '/widget': 'nav.meteogram',
  '/settings': 'settings.title',
  '/places': 'places.title',
}

/** The key of the title of the home page, which is not a page's name and is not followed by the app's name */
export const HOME_TITLE_KEY = 'seo.title'

/**
 * A path as the routes are written: no query or fragment, no trailing slash (but the root).
 *
 * @param path A request path or a route's path
 * @returns The path, `/` for the root
 */
export function normalizePath(path: string): string {
  const bare = (path.split(/[?#]/, 1)[0] ?? '').replace(/\/+$/, '')
  return bare === '' ? '/' : bare
}

/**
 * The indexed page a path shows.
 *
 * @param path A request path or a route's path
 * @returns The page, or `undefined` for one that is not in the index (or that is no page)
 */
export function findSeoRoute(path: string): SeoRoute | undefined {
  // the router takes `/About` for `/about`, so the lookup does; the canonical link is the route's own path
  const wanted = normalizePath(path).toLowerCase()
  return SEO_ROUTES.find(route => route.path === wanted || route.aliases?.includes(wanted))
}

/** The catalog key of each kind of network, reusing the names the home page gives the kinds of data */
export const NETWORK_KIND_KEYS = {
  observation: 'home.kindObservationsTitle',
  forecast: 'home.kindForecastsTitle',
  derived: 'providers.kindDerived',
  radar: 'home.kindRadarTitle',
  alerts: 'home.kindAlertsTitle',
  storm_cells: 'providers.kindStormCells',
} as const

/** The key of the catalog of the description of a provider's page; `{provider}` and `{kinds}` are filled in */
export const PROVIDER_DESCRIPTION_KEY = 'seo.providerDescription'

/** The key of the catalog of the word that joins the last two kinds of data: "and" */
const KINDS_AND_KEY = 'seo.kindsAnd'

/** The part of a provider as `GET /api/providers` answers it that its page's head is made of */
export interface SeoProvider {
  /** The id in the path: `dwd` */
  provider: string
  name_english: string
  country: string
  country_code: string | null
  networks: readonly { kind: string }[]
}

// the ids the backend has are lower case words; the one that is read from a path or an answer is held to that, so
// nothing else (a `..`, a `%`, markup) can become a sitemap entry or a canonical link
const PROVIDER_ID = /^[a-z][a-z0-9_-]*$/

/**
 * The id a provider's page path names (`/providers/dwd`), lower case as the page reads it, whether or not the
 * provider exists.
 *
 * @param path A request path or a route's path
 * @returns The id, or `undefined` for a path that is not one level under `/providers`
 */
export function providerIdOfPath(path: string): string | undefined {
  const id = /^\/providers\/([^/]+)$/.exec(normalizePath(path).toLowerCase())?.[1]
  return id && PROVIDER_ID.test(id) ? id : undefined
}

/** The path of a provider's page, which is also its canonical path and its sitemap entry. */
export function providerPath(id: string): string {
  return `/providers/${id}`
}

/**
 * The provider whose page a path is.
 *
 * @param path A request path or a route's path
 * @param providers The providers of the backend
 * @returns The provider, or `undefined` for a path that is no provider's page (an unknown id included)
 */
export function findProvider(path: string, providers: readonly SeoProvider[]): SeoProvider | undefined {
  const id = providerIdOfPath(path)
  return id === undefined ? undefined : providers.find(provider => provider.provider === id)
}

/**
 * The page of the documentation a path is (GH-4667): `/docs`, or `/docs/usage/python-api`. Exactly as the build wrote the route:
 * the documentation's routes are case-sensitive (`queryCollection('docs').path()`), so `/docs/Usage` is no page and has no canonical
 * link, as a path of the router that no page of the index is.
 *
 * @param path A request path
 * @param pages The pages of the documentation (`docs-pages.json`), none if the build has none
 * @returns The page, or `undefined` for a path that is not one of them
 */
export function findDocsPage(path: string, pages: readonly SeoDocsPage[]): SeoDocsPage | undefined {
  const wanted = normalizePath(path)
  return wanted === '/docs' || wanted.startsWith('/docs/') ? pages.find(page => page.route === wanted) : undefined
}

/**
 * The pages above a page of the documentation, from the top: the home of the documentation, then the pages whose own toctrees lead
 * to it, and the page itself last.
 *
 * @param page A page of the documentation
 * @param pages The pages of the documentation
 * @returns The chain, the home first. A page that no toctree names is the home, then itself: the home is above every page
 */
export function docsTrail(page: SeoDocsPage, pages: readonly SeoDocsPage[]): SeoDocsPage[] {
  const byRoute = new Map(pages.map(entry => [entry.route, entry]))
  const chain: SeoDocsPage[] = [page]
  const seen = new Set([page.route])
  for (let route = page.parent; route && byRoute.has(route) && !seen.has(route); route = byRoute.get(route)!.parent) {
    seen.add(route)
    chain.unshift(byRoute.get(route)!)
  }
  const home = byRoute.get('/docs')
  if (home && chain[0] !== home)
    chain.unshift(home)
  return chain
}

/** The ids of a list the backend answered, those that can be paths, in the order of the list. */
export function providerIds(providers: readonly SeoProvider[]): string[] {
  return providers.map(provider => provider.provider).filter(id => PROVIDER_ID.test(id))
}

/** The name of a country in a language, as the browser and Node know it; the backend's English one if they do not. */
export function countryName(provider: SeoProvider, language: string): string {
  if (!provider.country_code)
    return ''
  // the names of Luxembourgish are those of German: Node has data for `lb`, a browser may not, and the server's text and the browser's must be the same
  const tag = language === 'lb' ? 'de' : language
  try {
    return new Intl.DisplayNames([tag], { type: 'region' }).of(provider.country_code) ?? provider.country
  }
  catch {
    return provider.country
  }
}

// the languages, of the ones the app speaks, that each provider's own name (`name_local`) is written in; a provider not named here has none, or its own name is the English one
const LOCAL_NAME_LANGUAGES: Record<string, string[]> = {
  aemet: ['es'],
  chmi: ['cs'],
  dmi: ['da'],
  dwd: ['de'],
  eccc: ['fr'],
  geosphere: ['de'],
  imgw: ['pl'],
  knmi: ['nl'],
  meteofrance: ['fr'],
  meteoswiss: ['fr'],
  rmi: ['nl', 'fr'],
}

/**
 * The name a provider's page is headed with: the English one, or the provider's own where the page is in its language (GH-4870)
 *
 * @param provider Its id (`provider`) and names (`name_english`, `name_local`)
 * @param provider.provider The id
 * @param provider.name_english The English name
 * @param provider.name_local The provider's own name
 * @param language The code of the locale, `de` or `de-hh`
 */
export function providerHeading(provider: { provider: string, name_english: string, name_local: string }, language: string): string {
  return LOCAL_NAME_LANGUAGES[provider.provider]?.includes(language.split('-')[0]!) ? provider.name_local : provider.name_english
}

/**
 * The title and the description of a provider's page, the one text for the server's shell and the script's head. The
 * provider keeps its name; the sentence around it, the country and the kinds of data are in the language.
 *
 * @param provider The provider
 * @param language The code of the locale, `de` or `de-hh`: the country's name is written in it
 * @param translate The catalog of the locale: a key and the values for its `{slots}`, as `t` of vue-i18n takes them
 * @returns The title as a page of the app is titled, and the description
 */
export function providerSeoText(
  provider: SeoProvider,
  language: string,
  translate: (key: string, values?: Record<string, string>) => string,
): { title: string, description: string } {
  const country = countryName(provider, language)
  return {
    title: `${provider.name_english} - Wetterdienst`,
    description: translate(PROVIDER_DESCRIPTION_KEY, {
      provider: country ? `${provider.name_english} (${country})` : provider.name_english,
      kinds: providerKindsText(provider, translate),
    }),
  }
}

/**
 * The kinds of data of a provider's networks as a list in the middle of a sentence: "measurements, forecasts and radar" (`seo.kinds.*`, not the
 * capitalised names of the home page).
 *
 * @param provider The provider
 * @param translate The catalog of the locale
 * @returns The kinds, each once, joined by the catalog's own word for "and"
 */
export function providerKindsText(provider: SeoProvider, translate: (key: string, values?: Record<string, string>) => string): string {
  const kinds = [...new Set(provider.networks.map(network => network.kind))]
    .map(kind => Object.hasOwn(NETWORK_KIND_KEYS, kind) ? translate(`seo.kinds.${kind}`) : kind)
  // joined by the catalog's own word for "and", with no comma before it; `Intl.ListFormat` is not used, since its
  // patterns for some of the app's languages are not words (Luxembourgish prints `a(n)`)
  const last = kinds.pop()
  return kinds.length > 0 ? `${kinds.join(', ')} ${translate(KINDS_AND_KEY)} ${last}` : (last ?? '')
}

/**
 * Whether a page asks a search engine to leave it out of the index.
 *
 * @param path A request path or a route's path
 * @returns True for the pages of `NOT_INDEXED`
 */
export function isNotIndexed(path: string): boolean {
  return Object.hasOwn(NOT_INDEXED, normalizePath(path).toLowerCase())
}

/**
 * The key of the catalog of the title of a page that is not in the index.
 *
 * @param path A request path or a route's path
 * @returns The key of `NOT_INDEXED_TITLES`, or `undefined` for any other path
 */
export function notIndexedTitleKey(path: string): string | undefined {
  const wanted = normalizePath(path).toLowerCase()
  return Object.hasOwn(NOT_INDEXED_TITLES, wanted) ? NOT_INDEXED_TITLES[wanted] : undefined
}

/**
 * The address a site is reached at, as a bare origin: no trailing slash, and the hosted instance's where the
 * setting is empty or no http(s) URL (a mistyped one would put its text in every canonical link).
 *
 * @param value The `siteUrl` of the runtime configuration
 * @returns The origin, such as `https://wetterdienst.eobs.org`
 */
export function siteOrigin(value: unknown): string {
  if (typeof value !== 'string')
    return DEFAULT_SITE_URL
  try {
    const url = new URL(value.trim())
    return url.protocol === 'https:' || url.protocol === 'http:' ? url.origin : DEFAULT_SITE_URL
  }
  catch {
    return DEFAULT_SITE_URL
  }
}

/**
 * The canonical link of a page, in a language (GH-4669): each language's page is its own canonical, `/de/about` for `/de/about` and `/about` for English.
 * The pages with no language (the documentation) have the one URL.
 *
 * @param siteUrl The `siteUrl` of the runtime configuration
 * @param path The path of the page, without a prefix of a language
 * @param locale The language of the page, English where it is left out
 * @returns The absolute URL; the home page's ends in the slash of the root in English (`/`) and is `/de` in the other languages
 */
export function canonicalUrl(siteUrl: unknown, path: string, locale: LocaleCode = DEFAULT_LOCALE): string {
  const route = findSeoRoute(path)
  const wanted = route ? route.path : normalizePath(path)
  return `${siteOrigin(siteUrl)}${isLocalizedPath(wanted) ? localizedPath(locale, wanted) : wanted}`
}

/** An alternate of a page: the language it is in (the `hreflang`; `x-default` for the page no language is asked for) and its address */
export interface AlternateLink {
  hreflang: string
  href: string
}

/**
 * The versions of a page in every language (GH-4669): an alternate for each language, the page's own included (each page names itself, which a set of
 * alternates must), and `x-default`, which is the English page, the one that has no prefix. The same set stands on every page of the set, and in the sitemap.
 *
 * @param siteUrl The `siteUrl` of the runtime configuration
 * @param path The path of the page, without a prefix of a language
 * @returns The alternates in the order of the language menu and `x-default` last; none for a page that has one language (the documentation)
 */
export function alternateLinks(siteUrl: unknown, path: string): AlternateLink[] {
  const route = findSeoRoute(path)
  const wanted = route ? route.path : normalizePath(path)
  if (!isLocalizedPath(wanted))
    return []
  const origin = siteOrigin(siteUrl)
  return [
    ...LOCALES.map(locale => ({ hreflang: locale.tag, href: `${origin}${localizedPath(locale.code, wanted)}` })),
    { hreflang: 'x-default', href: `${origin}${wanted}` },
  ]
}

/**
 * Text as it may stand in XML. An origin can hold `&`, `'` and `"` (`new URL('https://a&b.example').origin` keeps them).
 *
 * @param text Any text
 * @returns The text with the five characters XML reserves written as entities
 */
export function escapeXml(text: string): string {
  return text
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll('\'', '&apos;')
}

/** A day as the sitemap protocol writes it (W3C date, `YYYY-MM-DD`); anything else is no date and is left out */
const DAY = /^\d{4}-\d{2}-\d{2}$/

export interface SitemapOptions {
  /** The pages of the documentation (`docs-pages.json`), each with its own `lastmod` where the build could back one */
  docs?: readonly SeoDocsPage[]
  /** The day of the app's release this build is of (`modules/app-release.ts`), for the pages of the app itself: not the providers', whose text the backend's list makes */
  appLastmod?: string
}

/**
 * The sitemap of the indexed pages (https://www.sitemaps.org/protocol.html): their canonical URLs, each once (a page that has a URL for each language
 * has one entry for each language, each with the alternates of the set, GH-4669), and a `lastmod` where
 * there is a date to back it (GH-4667): the app's own pages have the day of the release the build is of, a page of the documentation
 * the day of the last commit of its source and of the files it includes (none for a page whose text the code generates), and a provider's page none, since the backend's list makes it. No `changefreq` or
 * `priority`, which the app has no true value for.
 *
 * @param siteUrl The `siteUrl` of the runtime configuration
 * @param providers The ids of the providers of the backend, each with a page of its own (`providerIds`); none if the
 * list is not known, which leaves the fixed pages
 * @param options The pages of the documentation, and the day of the app's release
 * @returns The XML document
 */
export function sitemapXml(siteUrl: unknown, providers: readonly string[] = [], options: SitemapOptions = {}): string {
  const appDay = options.appLastmod && DAY.test(options.appLastmod) ? options.appLastmod : undefined
  const entries: { path: string, lastmod?: string }[] = [
    ...SEO_ROUTES.map(route => ({ path: route.path, lastmod: appDay })),
    ...providers.filter(id => PROVIDER_ID.test(id)).map(id => ({ path: providerPath(id) })),
    ...(options.docs ?? []).map(page => ({ path: page.route, lastmod: page.lastmod && DAY.test(page.lastmod) ? page.lastmod : undefined })),
  ]
  const seen = new Set<string>()
  const origin = siteOrigin(siteUrl)
  // a page that has a URL for each language is listed once for each, and each lists all of them
  // (https://developers.google.com/search/docs/specialty/international/localized-versions): the alternates are the same on every URL of the set, and name the page itself
  const urls = entries.filter(entry => !seen.has(entry.path) && !!seen.add(entry.path)).flatMap(({ path, lastmod }) => {
    const alternates = alternateLinks(siteUrl, path)
    const links = alternates.map(link => `<xhtml:link rel="alternate" hreflang="${link.hreflang}" href="${escapeXml(link.href)}"/>`).join('')
    const stamp = lastmod ? `<lastmod>${lastmod}</lastmod>` : ''
    if (alternates.length === 0)
      return [`  <url><loc>${escapeXml(`${origin}${path}`)}</loc>${stamp}</url>`]
    // the English page, which is the `x-default`, first
    return [DEFAULT_LOCALE, ...LOCALES.map(locale => locale.code).filter(code => code !== DEFAULT_LOCALE)].map(code => `  <url><loc>${escapeXml(`${origin}${localizedPath(code, path)}`)}</loc>${stamp}${links}</url>`)
  })
  return [
    '<?xml version="1.0" encoding="UTF-8"?>',
    '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">',
    ...urls,
    '</urlset>',
    '',
  ].join('\n')
}

/**
 * The robots.txt: every crawler may fetch everything (the pages need `/_nuxt` and `/api` to draw anything, so
 * neither is closed to a crawler that runs scripts), and the sitemap is named.
 *
 * @param siteUrl The `siteUrl` of the runtime configuration
 * @returns The text
 */
export function robotsTxt(siteUrl: unknown): string {
  return `User-agent: *\nDisallow:\n\nSitemap: ${siteOrigin(siteUrl)}/sitemap.xml\n`
}

/**
 * Whether a path asks for a text or XML file the app does not have. A page of the app is no answer to it: a crawler that is given HTML
 * for `/sitemap_index.xml` reads it as a (broken) file of that name.
 *
 * @param path A request path
 * @returns True for a `.xml` or `.txt` path, which is a file or a 404 and never the shell
 */
export function isTextFilePath(path: string): boolean {
  return /\.(?:xml|txt)$/i.test(normalizePath(path))
}
