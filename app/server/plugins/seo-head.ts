import { providerIdOfPath } from '../../shared/utils/seo'
import { useApiBase } from '../utils/apiBase'
import { loadDocsPages } from '../utils/seoDocs'
import { applySeoHead, pageOfRequestPath, seoHead } from '../utils/seoHead'
import { loadProviders } from '../utils/seoProviders'

// Puts the title, description, canonical link, `hreflang` alternates, `og:*` and `twitter:*` tags of the path into the shell, and a
// `<noscript>` text, for the crawler and the link preview that run no script (GH-3497, `server/utils/seoHead.ts`).
// It adds to the HTML Nitro is about to send, in the hook that nuxt-security's nonce plugin also uses, so the
// page stays one that is rendered for each request and carries its nonce: nothing here is a file that is served
// as it was built, which no nonce could be in.
//
// The head is in the language of the URL (GH-4669): `/de/about` is German and `/about` English, whatever the request's cookie or
// `Accept-Language` say, which the page's render ignores as well. So the response is the same for every client, needs no `Vary`, and a crawler is
// always given the page it asked for. Only the visitor's own remembered choice moves them to another URL, by a script that goes first in the head of an address with no prefix (`shared/utils/language-move.ts`):
// the page that is sent is the same for everyone, and the visitor's browser replaces the address before the app starts.
//
// The page of a provider (`/providers/dwd`) is told by its provider, which the backend's list says (GH-4119,
// `server/utils/seoProviders.ts`): a request for such a path reads the list, held in the process, and no other
// request asks for it. Where the list is not known the path is told as the site, as an id that is not in it is.
//
// The page of the documentation (`/docs/usage/python-api`, GH-4667) is told by the build's own list of its pages
// (`server/utils/seoDocs.ts`): its title, description and a canonical link of its own, and its place in the site as structured data.
// The documentation is English, so it has one URL and no alternates.
export default defineNitroPlugin((nitroApp) => {
  nitroApp.hooks.hook('render:html', async (html, { event }) => {
    const { locale, path, page } = pageOfRequestPath(event.path)
    const providers = providerIdOfPath(path) === undefined ? [] : await loadProviders(useApiBase())
    // the pages of the documentation are told by the list the build of the documentation wrote (GH-4667); no other path reads it
    const docs = path === '/docs' || path.startsWith('/docs/') ? await loadDocsPages() : []
    const head = seoHead(path, locale, useRuntimeConfig(event).public.siteUrl, providers, docs)

    // an address that is no page (`/de/docs/...`): the 404 page's own head stays, the site's fills what it lacks
    if (!page)
      head.known = false
    applySeoHead(html, head)
    // the header says it for a client that asks only for that, and for the widget in every case
    if (head.noindex)
      setResponseHeader(event, 'x-robots-tag', 'noindex')
  })
})
