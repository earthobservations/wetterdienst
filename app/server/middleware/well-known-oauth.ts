// MCP clients (e.g. Claude Desktop) probe `/.well-known/oauth-*` before connecting to `/mcp/v1` (or
// `/mcp`, and the derived `/.well-known/oauth-protected-resource/mcp/v1`) to discover an OAuth
// authorization server. The wetterdienst MCP server is open (no auth), so those
// paths must return 404 -- that is how a client concludes "no OAuth here" and connects anonymously.
//
// Anything else there, a 200 page above all, is mistaken for OAuth metadata, and the client then fails Dynamic Client Registration against it
// (the "Registrierung beim Anmeldedienst ... fehlgeschlagen" error). So the paths are answered here, before the app renders a page for them.
export default defineEventHandler((event) => {
  if (event.path.startsWith('/.well-known/oauth-')) {
    throw createError({ statusCode: 404, statusMessage: 'Not Found' })
  }
})
