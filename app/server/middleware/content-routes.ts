// Nuxt Content's routes, of which a production server answers one (GH-3419). The app is a single-page app, so the documentation is read
// in the browser: it downloads the database of a collection once, `/__nuxt_content/<collection>/sql_dump.txt`, and queries it there. The
// module also registers `POST /__nuxt_content/<collection>/query`, which runs the SQL it is sent against the server's database; the app
// asks nothing through it, and an SQL string from a client is a surface this project has had advisories for (the SQL filters of the
// REST API and the MCP server), so it answers a 404. In development (`nuxt dev`) every route is let through: its live reload of the
// pages needs them.
const DUMP = /^\/__nuxt_content\/[\w-]+\/sql_dump\.txt$/

export default defineEventHandler((event) => {
  if (import.meta.dev)
    return
  const path = event.path.split('?', 1)[0] ?? ''
  if (path.startsWith('/__nuxt_content/') && !DUMP.test(path))
    throw createError({ statusCode: 404, statusMessage: 'Not Found' })
})
