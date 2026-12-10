// Structured data for a search engine (GH-4667, schema.org as JSON-LD): what the site is, the software behind it and the place of a page
// in it. Pure: the texts come translated, and the origin as `siteOrigin` gives it. The server writes the result into the shell
// (`server/utils/seoHead.ts`).
//
// The CSP and a `<script type="application/ld+json">`: the script is a data block, which the browser never runs, and a policy governs the
// scripts it runs (`script-src`), so it needs no entry in the policy and none was added. nuxt-security puts the request's nonce on every
// `<script>` of the page, this one included, which does no harm. What it must never be is text that closes the element or the
// comment: `escapeJsonForHtml`.
import { LICENSE_URL, ORGANIZATION, ORGANIZATION_SAME_AS, SAME_AS } from './seo'

// written as code points: the characters themselves in a source file are a line end to an editor and to a linter
const LINE_SEPARATOR = String.fromCharCode(0x2028)
const PARAGRAPH_SEPARATOR = String.fromCharCode(0x2029)

/** A JSON text as it may stand in the body of a `<script>`: no `<`, `>` or `&` (so no `</script>`, no `<!--`), and not the two line separators JavaScript reads as a line end */
export function escapeJsonForHtml(json: string): string {
  return json
    .replaceAll('<', '\\u003c')
    .replaceAll('>', '\\u003e')
    .replaceAll('&', '\\u0026')
    .replaceAll(LINE_SEPARATOR, '\\u2028')
    .replaceAll(PARAGRAPH_SEPARATOR, '\\u2029')
}

/**
 * The `<script type="application/ld+json">` of some structured data.
 *
 * @param data The structured data
 * @param path The path of the page it describes, which the script names (`data-path`): the page, once it has taken over from the shell, removes
 * the block when the visitor goes to another path, so a page never carries the data of the one before (`app/app.vue`)
 * @returns The element
 */
export function jsonLdScript(data: unknown, path: string): string {
  const attribute = path.replaceAll('&', '&amp;').replaceAll('"', '&quot;').replaceAll('<', '&lt;').replaceAll('>', '&gt;')
  return `<script type="application/ld+json" data-path="${attribute}">${escapeJsonForHtml(JSON.stringify(data))}</script>`
}

/** The attribute `jsonLdScript` names the page by, and the selector of the block the shell carries */
export const JSON_LD_SELECTOR = 'script[type="application/ld+json"][data-path]'

/** What the home page says of the site (`WebSite`) and of the software (`SoftwareApplication`), and who made it (`Organization`) */
export interface SiteLdInput {
  /** The origin of the site, `https://wetterdienst.eobs.org` */
  origin: string
  /** The name of the site and of the software */
  name: string
  /** What it is, in the visitor's language */
  description: string
  /** The language of the page as a tag: `de`, `nds` */
  language: string
  /** The address of the page in its language (GH-4669), `https://wetterdienst.eobs.org/de`; the home page's, `${origin}/`, where it is left out. The `@id` of a node is the same in every language. */
  url?: string
}

/** The graph of the home page: the site, the software it is the web app of, and the organization behind the software */
export function siteLd({ origin, name, description, language, url = `${origin}/` }: SiteLdInput): unknown[] {
  const organization = `${origin}/#organization`
  return [
    {
      '@type': 'WebSite',
      '@id': `${origin}/#website`,
      url,
      name,
      description,
      'inLanguage': language,
    },
    {
      '@type': 'SoftwareApplication',
      '@id': `${origin}/#software`,
      url,
      name,
      description,
      // the values schema.org and Google list for an application's category have none for weather; the site is a reference for data
      'applicationCategory': 'ReferenceApplication',
      'operatingSystem': 'Web',
      'isAccessibleForFree': true,
      'offers': { '@type': 'Offer', 'price': '0', 'priceCurrency': 'EUR' },
      'license': LICENSE_URL,
      'softwareHelp': { '@type': 'CreativeWork', 'url': `${origin}/docs` },
      'inLanguage': language,
      'author': { '@id': organization },
      'sameAs': [...SAME_AS],
    },
    {
      '@type': 'Organization',
      '@id': organization,
      'name': ORGANIZATION.name,
      'url': ORGANIZATION.url,
      'logo': `${origin}/icon-192.png`,
      'sameAs': [...ORGANIZATION_SAME_AS],
    },
  ]
}

/** A step of a path: its name and the address of its page */
export interface Crumb {
  name: string
  /** The absolute canonical URL of the page */
  url: string
}

/** The `BreadcrumbList` of a page: the pages from the home page to it, each a step of its own */
export function breadcrumbLd(trail: readonly Crumb[]): unknown {
  return {
    '@type': 'BreadcrumbList',
    'itemListElement': trail.map((crumb, index) => ({
      '@type': 'ListItem',
      'position': index + 1,
      'name': crumb.name,
      'item': crumb.url,
    })),
  }
}

/** The structured data of a page as one document: a graph of what the page says */
export function graphLd(nodes: readonly unknown[]): unknown {
  return { '@context': 'https://schema.org', '@graph': nodes }
}
