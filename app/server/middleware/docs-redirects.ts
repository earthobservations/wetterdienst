import { docsRedirect } from '../../shared/utils/docs-redirects'

// The addresses of the documentation at Read the Docs (`/docs/usage/restapi.html`, `/docs/genindex.html`, `/docs/_sources/...`, GH-3419) answer 301 with the
// address of the app's page, or of the documentation's home for what Sphinx published and the app has no counterpart of. The table is
// `shared/utils/docs-redirects.ts`. A GET or HEAD only. The fragment stays with the browser.
export default defineEventHandler((event) => {
  if (event.method !== 'GET' && event.method !== 'HEAD')
    return
  const to = docsRedirect(event.path)
  if (to)
    return sendRedirect(event, to, 301)
})
