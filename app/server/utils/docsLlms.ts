import type { H3Event } from 'h3'
import { Buffer } from 'node:buffer'
import { LLMS_ASSET, withSite } from '../../shared/utils/docs-llms'
import { siteOrigin } from '../../shared/utils/seo'

// `/llms.txt` and `/llms-full.txt` (GH-3419): the files the docs build wrote (`modules/docs/build.ts`), which `modules/docs` makes server assets, with the
// instance's own address (`NUXT_PUBLIC_SITE_URL`) where the build wrote its stand-in. The text with an address in it is made once for each address and kept:
// `llms-full.txt` is 4 MB.

const made = new Map<string, string>()

async function assetText(name: string): Promise<string | undefined> {
  const item = await useStorage(`assets:${LLMS_ASSET}`).getItem<unknown>(name)
  if (typeof item === 'string')
    return item
  return item instanceof Uint8Array ? Buffer.from(item).toString('utf8') : undefined
}

/** The file `name` of the build, for the instance the request came to, as plain text; a 404 where the server has none (a build without the documentation) */
export async function llmsText(event: H3Event, name: 'llms.txt' | 'llms-full.txt'): Promise<string> {
  const origin = siteOrigin(useRuntimeConfig(event).public.siteUrl)
  const key = `${name} ${origin}`
  let text = made.get(key)
  if (text === undefined) {
    const raw = await assetText(name)
    if (raw === undefined)
      throw createError({ statusCode: 404, statusMessage: 'Not Found' })
    text = withSite(raw, origin)
    made.set(key, text)
  }
  setResponseHeader(event, 'content-type', 'text/plain; charset=utf-8')
  setResponseHeader(event, 'cache-control', 'public, max-age=3600')
  return text
}
