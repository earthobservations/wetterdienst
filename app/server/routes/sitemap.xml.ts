import { providerIds, sitemapXml } from '../../shared/utils/seo'
import { useApiBase } from '../utils/apiBase'
import { loadDocsPages } from '../utils/seoDocs'
import { loadProviders } from '../utils/seoProviders'

// The sitemap of the pages that are in the index (GH-3497, `shared/utils/seo.ts`), with the addresses of the
// instance (`NUXT_PUBLIC_SITE_URL`), the page of each provider of the backend's list (GH-4119), and every page of the
// documentation, from the list its build wrote (GH-4667, `server/utils/seoDocs.ts`). `robots.txt` names it.
export default defineEventHandler(async (event) => {
  const providers = providerIds(await loadProviders(useApiBase()))
  const docs = await loadDocsPages()
  const config = useRuntimeConfig(event)
  setResponseHeader(event, 'content-type', 'application/xml; charset=utf-8')
  // a sitemap made while the backend could not be reached has no provider pages, and one made while the list of the documentation could not be
  // read has none of its pages (a build has at least the home): either is asked for again soon
  setResponseHeader(event, 'cache-control', `public, max-age=${providers.length > 0 && docs.length > 0 ? 3600 : 60}`)
  return sitemapXml(config.public.siteUrl, providers, { docs, appLastmod: typeof config.appLastmod === 'string' ? config.appLastmod : undefined })
})
