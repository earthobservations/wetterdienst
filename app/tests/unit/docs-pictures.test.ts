import type { Buffer } from 'node:buffer'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'

// The pictures of the documentation's pages of the web app (GH-5032), which `pnpm docs:pictures` makes: each is there, and the page states its size, so that nothing
// jumps while it loads

const at = (path: string) => fileURLToPath(new URL(`../../${path}`, import.meta.url))

/** The width and height of a lossy, lossless or extended WebP */
function size(bytes: Buffer): [number, number] {
  const kind = bytes.toString('ascii', 12, 16)
  if (kind === 'VP8 ')
    return [bytes.readUInt16LE(26) & 0x3FFF, bytes.readUInt16LE(28) & 0x3FFF]
  if (kind === 'VP8L')
    return [(bytes.readUInt32LE(21) & 0x3FFF) + 1, ((bytes.readUInt32LE(21) >> 14) & 0x3FFF) + 1]
  return [bytes.readUIntLE(24, 3) + 1, bytes.readUIntLE(27, 3) + 1]
}

const PAGES = ['explorer', 'forecast', 'climate-stripes', 'history', 'map', 'radar', 'heavy-rainfall', 'query', 'ask-the-weather', 'compare', 'index', 'search-and-settings', 'reference-pages', 'embedding', 'run-your-own']

// the narrow layout's own pictures, which the page shows at their size in points, have no screen in their name
const SMALL = /^(?!.*-(?:wide|narrow)-)/

describe.each(PAGES)('the pictures of the %s page', (name) => {
  const page = readFileSync(at(`../docs/web-app/${name}.md`), 'utf-8')
  const stated = [...page.matchAll(/(?:src|srcset)="(\/shots\/[^"]+)"[^>]*?width="(\d+)" height="(\d+)"/g)]

  it('are light and dark, wide and narrow', () => {
    const names = stated.map(match => match[1]!)
    const top = name === 'map' || name === 'radar' ? 'map' : 'result'
    for (const variant of ['wide-light', 'wide-dark', 'narrow-light', 'narrow-dark'])
      expect(names).toContain(`/shots/${name}/${top}-${variant}.webp`)
    for (const light of names.filter(src => src.endsWith('-light.webp')))
      expect(names).toContain(light.replace('-light.webp', '-dark.webp'))
  })

  it.each(stated.map(match => [match[1]!, Number(match[2]), Number(match[3])]))('%s is there, at the size the page states, and small', (src, width, height) => {
    const bytes = readFileSync(at(`public${src}`))
    // the narrow layout is taken at two pixels a point
    const scale = SMALL.test(src) ? 2 : 1
    expect(size(bytes)).toEqual([width * scale, height * scale])
    // a picture that is mostly OpenStreetMap's map takes more bytes
    expect(bytes.length).toBeLessThan((src.includes('/map-') ? 128 : 100) * 1024)
  })
})
