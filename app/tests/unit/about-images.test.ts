import type { Buffer } from 'node:buffer'
import { createHash } from 'node:crypto'
import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { aboutImageOf, FREE_LICENSES, largestFile, srcsetOf, toolsWithImage } from '../../app/utils/about-images'
import { INTRO_TOOLS } from '../../app/utils/tool-intros'
import { strip } from '../../scripts/strip-markup.mjs'
import { LOCALES } from '../../shared/utils/locales'

// The pictures of the tools' About panels (GH-4673): files of Wikimedia Commons under a free licence, downloaded once and served by the app itself. The manifest
// (`scripts/about-images.json`) says where each is from, its licence and its author; these tests hold it to the files, to the licences the app takes, to the
// credit each picture must have and to the catalogs, and hold the pages' sources to showing no picture from anyone else's server.

const APP = join(import.meta.dirname, '..', '..')
const manifest = JSON.parse(readFileSync(join(APP, 'scripts', 'about-images.json'), 'utf8')) as { images: Record<string, ReturnType<typeof aboutImageOf> & { files: Array<{ src: string, width: number, height: number, bytes: number, sha256: string }> }> }
const CODES: string[] = LOCALES.map(locale => locale.code)
const catalog = (code: string) => JSON.parse(readFileSync(join(APP, 'i18n', 'locales', `${code}.json`), 'utf8')) as Record<string, any>

/** The size in pixels of a WebP file, from its header (lossy `VP8 `, lossless `VP8L` or extended `VP8X`) */
function webpSize(bytes: Buffer): [number, number] {
  expect(bytes.subarray(0, 4).toString('latin1')).toBe('RIFF')
  expect(bytes.subarray(8, 12).toString('latin1')).toBe('WEBP')
  const kind = bytes.subarray(12, 16).toString('latin1')
  if (kind === 'VP8 ')
    return [bytes.readUInt16LE(26) & 0x3FFF, bytes.readUInt16LE(28) & 0x3FFF]
  if (kind === 'VP8L') {
    const bits = bytes.readUInt32LE(21)
    return [(bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1]
  }
  return [bytes.readUIntLE(24, 3) + 1, bytes.readUIntLE(27, 3) + 1]
}

describe('the manifest', () => {
  it('has a picture only for a tool of the app, and for the tools whose subject it shows', () => {
    expect(Object.keys(manifest.images).toSorted()).toEqual(['explorer', 'history', 'kostra', 'radar'])
    for (const tool of Object.keys(manifest.images))
      expect(INTRO_TOOLS as readonly string[]).toContain(tool)
    expect(toolsWithImage(INTRO_TOOLS)).toEqual(['explorer', 'radar', 'history', 'kostra'])
  })

  it.each(Object.keys(manifest.images))('says where %s is from, under which licence and by whom, as the credit under the picture shows', (tool) => {
    const image = manifest.images[tool]!
    // a free licence of Wikimedia Commons: public domain, CC0, CC BY or CC BY-SA, any version
    expect(image.license, tool).toMatch(FREE_LICENSES)
    expect(image.license, tool).not.toMatch(/\b(?:NC|ND)\b/)
    expect(new URL(image.commons).hostname).toBe('commons.wikimedia.org')
    expect(new URL(image.commons).pathname).toMatch(/^\/wiki\/File:/)
    expect(new URL(image.original).hostname).toBe('upload.wikimedia.org')
    expect(new URL(image.licenseUrl).protocol).toBe('https:')
    // the author is named, whatever the licence: the credit line is the author, the licence and the source
    expect(image.author.trim().length, tool).toBeGreaterThan(2)
    expect(image.author, tool).not.toMatch(/[<>]/)
  })

  it('has two sizes of each picture, the larger of them 1200 pixels at most on a side, each under 150 KB, the smaller for a phone', () => {
    for (const [tool, image] of Object.entries(manifest.images)) {
      expect(image.files.length, tool).toBe(2)
      const [small, large] = image.files.toSorted((a, b) => a.width - b.width)
      expect(small!.width, tool).toBeLessThan(large!.width)
      expect(Math.max(large!.width, large!.height), tool).toBeLessThanOrEqual(1200)
      for (const file of image.files)
        expect(file.bytes, `${tool}: ${file.src}`).toBeLessThanOrEqual(150 * 1024)
      // the same picture: the same proportions
      expect(Math.abs(small!.width / small!.height - large!.width / large!.height), tool).toBeLessThan(0.01)
    }
  })

  it('has every file in public/about, as the manifest says it is, and no other', () => {
    // and a README, which says the pictures are not under the repository's MIT licence
    const served = readdirSync(join(APP, 'public', 'about')).filter(name => name !== 'README.md').toSorted()
    const named = Object.values(manifest.images).flatMap(image => image.files.map(file => file.src))
    expect(named.every(src => /^\/about\/[a-z]+-\d+\.webp$/.test(src))).toBe(true)
    expect(served).toEqual(named.map(src => src.replace('/about/', '')).toSorted())
    for (const [tool, image] of Object.entries(manifest.images)) {
      for (const file of image.files) {
        const path = join(APP, 'public', file.src)
        expect(existsSync(path), `${tool}: ${file.src}`).toBe(true)
        const bytes = readFileSync(path)
        expect(statSync(path).size, file.src).toBe(file.bytes)
        expect(createHash('sha256').update(bytes).digest('hex'), file.src).toBe(file.sha256)
        // the dimensions of the `<img>` are the file's, so the page does not shift when it loads
        expect(webpSize(bytes), file.src).toEqual([file.width, file.height])
      }
    }
  })

  it('has, next to the files, a README that says they are not MIT and names the licence, the author, the source and the files of each, and the licence file points to it', () => {
    const readme = readFileSync(join(APP, 'public', 'about', 'README.md'), 'utf8')
    expect(readme).toMatch(/not\*\* under the MIT licence/)
    for (const [tool, image] of Object.entries(manifest.images)) {
      const row = readme.split('\n').find(line => line.startsWith('|') && line.includes(image.commons))
      expect(row, tool).toBeDefined()
      expect(row, tool).toContain(image.author)
      expect(row, tool).toContain(image.license === 'Public domain' ? 'Public domain' : image.licenseUrl)
      for (const file of image.files)
        expect(row, file.src).toContain(file.src.replace('/about/', ''))
    }
    expect(readFileSync(join(APP, '..', 'LICENSE.md'), 'utf8')).toContain('app/public/about/README.md')
  })

  it('says of every picture that it is a changed copy, since a CC BY-SA licence asks for a note of changes', () => {
    for (const [tool, image] of Object.entries(manifest.images))
      expect((image as { modified?: boolean }).modified, tool).toBe(true)
  })

  it('has the app\'s own helpers say the same: the srcset lists each file with its width, and the largest is the one for the box', () => {
    for (const tool of toolsWithImage(INTRO_TOOLS)) {
      const image = aboutImageOf(tool)!
      expect(srcsetOf(image).split(', ')).toEqual(image.files.map(file => `${file.src} ${file.width}w`))
      expect(largestFile(image).width).toBe(Math.max(...image.files.map(file => file.width)))
    }
  })
})

// The script reads Commons' metadata, which is HTML, as text to compare: what it makes of a field holds no markup, however the tags are nested (CodeQL: incomplete sanitization)
describe('the text of a Commons field (scripts/strip-markup.mjs)', () => {
  it('takes the tags out and keeps the words', () => {
    expect(strip('<a href="//commons.wikimedia.org/wiki/User:Zonk43" title="User:Zonk43">Zonk43</a>')).toBe('Zonk43')
    expect(strip('  Own\n  work  ')).toBe('Own work')
    expect(strip(undefined)).toBe('')
    expect(strip('CC BY-SA 3.0')).toBe('CC BY-SA 3.0')
  })

  it.each([
    '<scr<script>ipt>alert(1)</scr</script>ipt>',
    '<<script>script>x',
    '<scr<scr<script>ipt>ipt>x',
    '<img src=x onerror=alert(1)',
    'a < b > c',
    '<a href="x">unclosed',
    '>>><<<',
  ])('leaves no < or > in %j', (input) => {
    const text = strip(input)
    expect(text).not.toMatch(/[<>]/)
    expect(text.toLowerCase()).not.toContain('<script')
  })
})

describe('the catalogs', () => {
  it.each(CODES)('have, in %s, a text and a caption for each picture, the credit\'s words, and no About string that the intros replaced', (code) => {
    const toolAbout = catalog(code).toolAbout
    for (const key of ['more', 'failed', 'publicDomain', 'commons', 'creditsTitle', 'creditsText'])
      expect(String(toolAbout[key] ?? '').trim().length, `${code}: ${key}`).toBeGreaterThan(2)
    for (const tool of Object.keys(manifest.images)) {
      expect(String(toolAbout.images[tool].alt).length, `${code}: ${tool} alt`).toBeGreaterThan(20)
      expect(String(toolAbout.images[tool].caption).length, `${code}: ${tool} caption`).toBeGreaterThan(20)
    }
    // and no text for a tool that has no picture
    expect(Object.keys(toolAbout.images).toSorted()).toEqual(Object.keys(manifest.images).toSorted())
  })

  // The strings of the old About texts (GH-4673): what they said that the intros did not is in the intros now, so none is left in a catalog, and what a page still
  // writes by itself (the button's name, the link to the documentation, the sources line with the link to the provider's page) is kept
  const GONE = {
    explorer: ['aboutIntro', 'workflowTitle', 'workflow1', 'workflow2', 'workflow3', 'workflow4', 'workflow5', 'tipsTitle', 'tip1', 'tip2', 'tip3', 'tip4', 'aboutFooter'],
    meteogram: ['aboutText1', 'aboutText2'],
    stripes: ['aboutText1', 'aboutText2', 'aboutGhcn', 'aboutText3', 'aboutColumns', 'aboutText4'],
    radar: ['about1', 'about2', 'about3'],
    history: ['about1', 'about2', 'about3'],
    mapTool: ['about1', 'about2', 'about3'],
    kostra: ['about1', 'about2', 'about3'],
    queryPage: ['about1', 'about2', 'about3'],
  } as const
  const KEPT: Record<string, string[]> = {
    'explorer.aboutButton': ['pages/explorer.vue'],
    'explorer.docsLink': ['pages/explorer.vue'],
    'meteogram.aboutButton': ['pages/meteogram.vue'],
    'stripes.aboutButton': ['pages/stripes.vue'],
    'radar.aboutButton': ['pages/radar.vue'],
    'radar.aboutSources': ['pages/radar.vue'],
    'radar.aboutDwdLink': ['pages/radar.vue'],
    'history.aboutButton': ['pages/history.vue'],
    'mapTool.aboutButton': ['pages/map.vue'],
    'kostra.aboutButton': ['pages/kostra.vue'],
    'kostra.aboutSources': ['pages/kostra.vue'],
    'kostra.aboutDwdLink': ['pages/kostra.vue'],
    'queryPage.aboutButton': ['pages/query.vue'],
  }

  it.each(CODES)('have none of the removed About strings in %s, and none of them is used by the app', (code) => {
    const messages = catalog(code)
    for (const [group, keys] of Object.entries(GONE)) {
      for (const key of keys)
        expect(messages[group][key], `${code}: ${group}.${key}`).toBeUndefined()
    }
  })

  it('does not use a removed string anywhere in the app', () => {
    const files = (dir: string): string[] => readdirSync(dir, { withFileTypes: true }).flatMap(entry => entry.isDirectory() ? files(join(dir, entry.name)) : [join(dir, entry.name)])
    const sources = files(join(APP, 'app')).filter(file => /\.(?:vue|ts)$/.test(file)).map(file => [file, readFileSync(file, 'utf8')] as const)
    for (const [group, keys] of Object.entries(GONE)) {
      for (const key of keys) {
        const user = sources.find(([, text]) => text.includes(`'${group}.${key}'`) || text.includes(`\`${group}.${key}\``))
        expect(user?.[0], `${group}.${key}`).toBeUndefined()
      }
    }
  })

  it.each(Object.entries(KEPT))('keeps %s, which the page that names it still shows', (key, pages) => {
    const [group, name] = key.split('.') as [string, string]
    for (const code of CODES)
      expect(typeof catalog(code)[group][name], `${code}: ${key}`).toBe('string')
    for (const page of pages)
      expect(readFileSync(join(APP, 'app', page), 'utf8'), key).toContain(`'${key}'`)
  })
})

describe('the sources', () => {
  const files = (dir: string): string[] => readdirSync(dir, { withFileTypes: true }).flatMap(entry => entry.isDirectory() ? files(join(dir, entry.name)) : [join(dir, entry.name)])

  it('show no picture from another server: no `<img>`, `srcset` or CSS url of the app names Wikimedia or any other host', () => {
    const sources = files(join(APP, 'app')).filter(file => /\.(?:vue|ts|css)$/.test(file))
    expect(sources.length).toBeGreaterThan(100)
    const offenders = sources.flatMap((file) => {
      const text = readFileSync(file, 'utf8')
      const found = [
        ...text.matchAll(/<img\s[^>]*?\bsrc(?:set)?=["'`][^"'`]*\/\/[^"'`]*/gi),
        ...text.matchAll(/(?<![\w.])(?:src|srcset)=["'](?:https?:)?\/\/[^"']*/gi),
        ...text.matchAll(/\burl\(\s*["']?https?:\/\/[^)]*/gi),
      ].map(match => `${file.replace(APP, '')}: ${match[0].slice(0, 100)}`)
      return found
    })
    // the pages' own links to a file page are `href`s, which a click follows; nothing else is allowed to name a host as a picture
    expect(offenders).toEqual([])
  })

  it('serve a picture of Wikimedia from the manifest only, and name Wikimedia in the app\'s sources nowhere else than in links', () => {
    const named = files(join(APP, 'app')).filter(file => /\.(?:vue|ts)$/.test(file)).flatMap(file =>
      [...readFileSync(file, 'utf8').matchAll(/wikimedia\.org/g)].map(() => file.replace(APP, '')),
    )
    // the credits link to Commons from the manifest's data; no source of the app has a Wikimedia address of its own
    expect(named).toEqual([])
  })
})
