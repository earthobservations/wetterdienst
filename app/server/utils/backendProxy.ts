import { useApiBase } from './apiBase'

// Proxies the backend's `/openapi.json` onto this origin: the page of the REST API's reference at
// `/docs/rest-api/reference` is the app's own, but the Swagger UI it runs asks for the schema at the origin root
// (GH-3094, GH-3419). `/api/**` is proxied for data and `/mcp` for the agent transport; this is the same idea for the schema.
//
// GET-only and no request headers forwarded, like the `/api` proxy: there is nothing to send but a
// path, and the client's cookies are none of the backend's business.
export function backendDocsProxyHandler() {
  return defineEventHandler(async (event) => {
    const apiBase = useApiBase()
    // `apiBase` ends in /api; the schema lives at the backend root next to it.
    const target = `${new URL(apiBase).origin}${event.path}`
    return sendProxy(event, target, {
      onResponse() {
        // Same hygiene as the data proxy: these headers describe the backend, not this origin.
        event.node.res.removeHeader('set-cookie')
        event.node.res.removeHeader('alt-svc')
        event.node.res.removeHeader('server')
      },
    })
  })
}
