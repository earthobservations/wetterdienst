import { isTextFilePath } from '../../shared/utils/seo'

// A path that ends in `.xml` or `.txt` is a file or a 404, never the app's shell (GH-3497). The shell answers every
// path it has no file or route for with a 200, and a crawler that asks for `/sitemap_index.xml` or `/ads.txt` read
// that HTML as the file. The files the app has (`/sitemap.xml` and `/robots.txt`, which are routes, and
// `/third-party-licenses.txt`, a file of the build) are not touched: see ALLOWED.
// The database dump that Nuxt Content's client downloads is one too (`/__nuxt_content/<collection>/sql_dump.txt`: the SPA queries the
// documentation in the browser, GH-3419). `/llms.txt` and `/llms-full.txt` are not served yet (a later step of that issue): crawlers look
// for those paths. The documentation itself is linked from the app now.
const ALLOWED = new Set(['/sitemap.xml', '/robots.txt', '/third-party-licenses.txt'])
const CONTENT_DUMP = /^\/__nuxt_content\/[\w-]+\/sql_dump\.txt$/

export default defineEventHandler((event) => {
  if (event.method !== 'GET' && event.method !== 'HEAD')
    return
  const path = event.path.split('?', 1)[0] ?? ''
  if (isTextFilePath(path) && !ALLOWED.has(path) && !CONTENT_DUMP.test(path))
    throw createError({ statusCode: 404, statusMessage: 'Not Found' })
})
