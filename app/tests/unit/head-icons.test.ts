import { Buffer } from 'node:buffer'
import { existsSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { OG_IMAGE } from '../../shared/utils/seo'

// nuxt.config.ts relies on the `defineNuxtConfig` auto-import and imports the tailwind vite plugin: stub both so
// the raw config object can be imported in a plain node environment (as security-headers.test.ts does).
vi.mock('@tailwindcss/vite', () => ({ default: () => ({ name: 'tailwindcss-stub' }) }))

const APP = join(__dirname, '..', '..')

function isFileOfPublic(href: string): boolean {
  return href.startsWith('/') && existsSync(join(APP, 'public', href.slice(1)))
}

interface Link { rel: string, href: string, type?: string, sizes?: string }

async function iconLinks(): Promise<Link[]> {
  vi.stubGlobal('defineNuxtConfig', (config: any) => config)
  const config = (await import('../../nuxt.config')).default as any
  // the links of the head besides these are the preload of the body face (modules/fonts.ts), a file of the build
  return config.app.head.link.filter((link: Link) => link.rel !== 'preload')
}

// `sizes="16x16 32x32"` as [width, height] pairs; none for a link that declares none (the SVG, which scales)
function declaredSizes(link: Link): [number, number][] {
  return (link.sizes ?? '').split(' ').filter(Boolean).map((size) => {
    const [width, height] = size.split('x').map(Number)
    return [width!, height!]
  })
}

const PNG_SIGNATURE = [0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A]

// the size of a PNG from its header: the signature, then the IHDR chunk, whose first two fields are width and height
function pngSize(bytes: Uint8Array): [number, number] {
  expect([...bytes.subarray(0, 8)]).toEqual(PNG_SIGNATURE)
  expect(Buffer.from(bytes.subarray(12, 16)).toString('ascii')).toBe('IHDR')
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength)
  return [view.getUint32(16), view.getUint32(20)]
}

// the directory of an ICO: 6 bytes (0, type 1, count), then 16 per image: width, height (0 reads 256), ..., size, offset
function icoDirectory(bytes: Buffer) {
  expect([...bytes.subarray(0, 4)]).toEqual([0, 0, 1, 0])
  return Array.from({ length: bytes.readUInt16LE(4) }, (_, index) => {
    const at = 6 + 16 * index
    return {
      size: [bytes[at] || 256, bytes[at + 1] || 256] as [number, number],
      length: bytes.readUInt32LE(at + 8),
      offset: bytes.readUInt32LE(at + 12),
    }
  })
}

function icoSizes(bytes: Buffer): [number, number][] {
  return icoDirectory(bytes).map(entry => entry.size)
}

function icoEntries(bytes: Buffer): Uint8Array[] {
  return icoDirectory(bytes).map(entry => bytes.subarray(entry.offset, entry.offset + entry.length))
}

describe('the icon of the app (GH-3431)', () => {
  beforeEach(() => {
    vi.stubGlobal('defineNuxtConfig', (config: any) => config)
  })

  afterEach(() => {
    vi.unstubAllGlobals()
    vi.resetModules()
  })

  it('links the SVG, the ICO, the PNGs of 48, 96 and 192 px and the iOS icon, each a file of public/', async () => {
    const links = await iconLinks()
    expect(links.map(link => [link.rel, link.href])).toEqual([
      ['icon', '/icon.svg'],
      ['icon', '/favicon.ico'],
      ['icon', '/icon-48.png'],
      ['icon', '/icon-96.png'],
      ['icon', '/icon-192.png'],
      ['apple-touch-icon', '/apple-touch-icon.png'],
    ])
    for (const link of links)
      expect(isFileOfPublic(link.href), link.href).toBe(true)
  })

  it('has PNGs of the size each link declares (GH-4619)', async () => {
    const pngs = (await iconLinks()).filter(link => link.type === 'image/png')
    expect(pngs.length).toBeGreaterThanOrEqual(3)
    for (const link of pngs) {
      const declared = declaredSizes(link)
      expect(declared, link.href).toHaveLength(1)
      expect(pngSize(readFileSync(join(APP, 'public', link.href.slice(1)))), link.href).toEqual(declared[0])
    }
  })

  it('has the image of a link preview, a PNG of the 1200 x 630 px the tags declare (GH-4667)', () => {
    expect(isFileOfPublic(OG_IMAGE.path)).toBe(true)
    expect(pngSize(readFileSync(join(APP, 'public', OG_IMAGE.path.slice(1))))).toEqual([OG_IMAGE.width, OG_IMAGE.height])
    expect([OG_IMAGE.width, OG_IMAGE.height]).toEqual([1200, 630])
  })

  it('has an ICO that holds the sizes its link declares (GH-4619)', async () => {
    const link = (await iconLinks()).find(link => link.href === '/favicon.ico')!
    const declared = declaredSizes(link)
    expect(declared.map(([width]) => width)).toEqual([16, 32, 48])
    const bytes = readFileSync(join(APP, 'public', 'favicon.ico'))
    const held = icoSizes(bytes)
    expect(held).toEqual(declared)
    // each entry of an ICO that holds PNGs is the PNG, whose header says the same as the directory
    expect(icoEntries(bytes).map(entry => pngSize(entry))).toEqual(declared)
  })

  it('shows, in the header and the footer of the app and of the widget, and on the page of the API reference, files of public/', () => {
    const sources = ['app/components/AppHeader.vue', 'app/components/AppFooter.vue', 'app/pages/widget.vue', 'server/routes/docs/rest-api/reference.ts']
    for (const source of sources) {
      const text = readFileSync(join(APP, source), 'utf8')
      const hrefs = [...text.matchAll(/(?:<img src|<link rel="icon"[^>]*?href)="(\/[^"]+)"/g)].map(match => match[1]!)
      expect(hrefs.length, source).toBeGreaterThan(0)
      for (const href of hrefs)
        expect(isFileOfPublic(href), `${source}: ${href}`).toBe(true)
    }
  })

  it('has an ICO that is one, not a PNG under another name', () => {
    const head = readFileSync(join(APP, 'public', 'favicon.ico')).subarray(0, 4)
    expect([...head]).toEqual([0, 0, 1, 0])
  })
})
