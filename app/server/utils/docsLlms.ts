import type { H3Event } from 'h3'
import { Buffer } from 'node:buffer'
import { promisify } from 'node:util'
import { brotliCompress, constants, gzip } from 'node:zlib'
import { LLMS_ASSET, withSite } from '../../shared/utils/docs-llms'
import { siteOrigin } from '../../shared/utils/seo'

// `/llms.txt` and `/llms-full.txt` (GH-3419): the files the docs build wrote (`modules/docs/build.ts`), which `modules/docs` makes server assets, with the
// instance's own address (`NUXT_PUBLIC_SITE_URL`) where the build wrote its stand-in. The text with an address in it is made once for each address and kept,
// and so is each of its encodings: `llms-full.txt` is 4 MB, a megabyte as gzip and less as brotli, which a client that accepts them is sent (compressed once,
// off the event loop, at the first request that asks).

const made = new Map<string, Promise<string>>()
const encoded = new Map<string, Promise<Buffer>>()
const gzipped = promisify(gzip)
const brotlied = promisify(brotliCompress)

async function assetText(name: string): Promise<string | undefined> {
  const item = await useStorage(`assets:${LLMS_ASSET}`).getItem<unknown>(name)
  if (typeof item === 'string')
    return item
  return item instanceof Uint8Array ? Buffer.from(item).toString('utf8') : undefined
}

export type Encoding = 'br' | 'gzip'

/**
 * The encoding the request accepts, brotli before gzip, or null: a coding listed with `q=0` is refused, and `*` accepts both (RFC 9110, 12.5.3).
 *
 * @param header The request's `Accept-Encoding`
 */
export function acceptedEncoding(header: string | undefined): Encoding | null {
  if (!header)
    return null
  const weights = new Map<string, number>()
  for (const part of header.split(',')) {
    const [name, ...params] = part.trim().toLowerCase().split(';')
    const q = params.map(param => /^\s*q\s*=\s*([\d.]+)\s*$/.exec(param)).find(match => match)
    weights.set(name!.trim(), q ? Number(q[1]) : 1)
  }
  const accepts = (coding: string) => (weights.get(coding) ?? weights.get('*') ?? 0) > 0
  return accepts('br') ? 'br' : accepts('gzip') ? 'gzip' : null
}

/** The file `name` of the build, for the instance the request came to, as plain text, compressed where the client accepts it; a 404 where the server has none (a build without the documentation) */
export async function llmsText(event: H3Event, name: 'llms.txt' | 'llms-full.txt'): Promise<string | Buffer> {
  const origin = siteOrigin(useRuntimeConfig(event).public.siteUrl)
  const key = `${name} ${origin}`
  let text = made.get(key)
  if (text === undefined) {
    text = assetText(name).then((raw) => {
      if (raw === undefined)
        throw createError({ statusCode: 404, statusMessage: 'Not Found' })
      return withSite(raw, origin)
    })
    made.set(key, text)
    // a file that is not there is not kept: the next request asks again
    text.catch(() => made.delete(key))
  }
  setResponseHeader(event, 'content-type', 'text/plain; charset=utf-8')
  setResponseHeader(event, 'cache-control', 'public, max-age=3600')
  setResponseHeader(event, 'vary', 'Accept-Encoding')
  const encoding = acceptedEncoding(getRequestHeader(event, 'accept-encoding'))
  if (!encoding)
    return text
  const encodedKey = `${key} ${encoding}`
  let bytes = encoded.get(encodedKey)
  if (bytes === undefined) {
    bytes = text.then(plain => encoding === 'br'
      ? brotlied(plain, { params: { [constants.BROTLI_PARAM_QUALITY]: 5 } })
      : gzipped(plain, { level: 6 }))
    encoded.set(encodedKey, bytes)
    bytes.catch(() => encoded.delete(encodedKey))
  }
  // the header after the bytes: a file that is not there is a 404 with a body of its own, which is not encoded
  const body = await bytes
  setResponseHeader(event, 'content-encoding', encoding)
  return body
}
