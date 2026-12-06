// `/docs/<page>.md`: the page as plain Markdown (GH-3419 prototype). The files are server assets of the build
// (`modules/docs-proto`, which writes them), so a request reads one and no database is asked. A path under `/docs/` that is
// no such file is not answered here: it is the app's own page (the SPA's shell), which the router resolves.
export default defineEventHandler(async (event) => {
  if (event.method !== 'GET' && event.method !== 'HEAD')
    return
  const path = event.path.split('?', 1)[0] ?? ''
  if (!path.startsWith('/docs/') || !path.endsWith('.md') || path.includes('..'))
    return
  const key = path.slice('/docs/'.length).split('/').join(':')
  const text = await useStorage('assets:docs-md').getItem<string>(key)
  if (typeof text !== 'string')
    throw createError({ statusCode: 404, statusMessage: 'Not Found' })
  setResponseHeaders(event, {
    'content-type': 'text/markdown; charset=utf-8',
    'cache-control': 'public, max-age=3600',
  })
  return text
})
