// Nuxt Content's routes, of which a production server answers one to a client (GH-3419). A page of the documentation is drawn on the server (GH-4668), which
// asks its own database; a link followed in the browser is read there: it downloads the database of a collection once,
// `/__nuxt_content/<collection>/sql_dump.txt`, and queries it there. The module also registers `POST /__nuxt_content/<collection>/query`, which runs the
// SQL it is sent against the server's database. The server's own page render goes through that route (it is how `queryCollection` reaches the database on the
// server), so a call the server makes to itself is let through; a client is answered a 404: an SQL string from a client is a surface this project has had
// advisories for (the SQL filters of the REST API and the MCP server), and the app asks nothing of it from the browser. In development (`nuxt dev`) every route
// is let through: its live reload of the pages needs them.
const DUMP = /^\/__nuxt_content\/[\w-]+\/sql_dump\.txt$/
const QUERY = /^\/__nuxt_content\/[\w-]+\/query$/

/**
 * Whether the request is one the server made to itself (Nitro's local fetch, which has no connection and carries the `__unenv__` of the request it makes), not
 * one that came over the network: nothing a client sends, a header included, makes a request internal.
 */
function isInternal(event: { node?: { req?: object } }): boolean {
  const request = event.node?.req
  return request !== undefined && '__unenv__' in request
}

export default defineEventHandler((event) => {
  if (import.meta.dev)
    return
  const path = event.path.split('?', 1)[0] ?? ''
  if (!path.startsWith('/__nuxt_content/') || DUMP.test(path))
    return
  if (QUERY.test(path) && event.method === 'POST' && isInternal(event))
    return
  throw createError({ statusCode: 404, statusMessage: 'Not Found' })
})
