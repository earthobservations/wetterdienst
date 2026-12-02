import { readdirSync, readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { describe, expect, it, vi } from 'vitest'
import { STATIC_CHART_THEMES } from '../../app/utils/chart-theme'
import { FOOTER_HEIGHT, HEADING_HEIGHT, imageHeight, meteogramErrorSvg, meteogramSvg, placeSymbols, SYMBOL_PLACEHOLDER, symbolDefinition, symbolPlaceholder, tidyChart } from '../../app/utils/meteogram-svg'
import { YR_SYMBOLS, YR_SYMBOLS_ASSET, YR_SYMBOLS_DIR } from '../../app/utils/weather-symbols'
import { messageLanguage, translatorFor } from '../../server/utils/meteogramMessages'
import { forecastLifeMs, METEOGRAM_OVERDUE_SECONDS, METEOGRAM_RUN_SECONDS, METEOGRAM_UNDATED_SECONDS, meteogramRemainingSeconds } from '../../server/utils/meteogramSvg'
import { symbolSources } from '../../server/utils/yrSymbols'
import { LOCALES } from '../../shared/utils/locales'

// nuxt.config.ts relies on the `defineNuxtConfig` auto-import and imports the tailwind vite plugin: stub both, as head-icons.test.ts does
vi.mock('@tailwindcss/vite', () => ({ default: () => ({ name: 'tailwindcss-stub' }) }))

// The pieces of the forecast image (GH-4583) that need no server: the document around ECharts' drawing, the symbols as inline SVG, the image that tells a failure, how long a
// forecast lives, the words of the chart in the app's languages, and the folder of Yr's symbols that the server's bundle is made from. `meteogram-svg-route.test.ts` runs the route.

const publicDir = (path: string) => fileURLToPath(new URL(`../../public/${path}`, import.meta.url))
const symbolFile = (mode: 'lightmode' | 'darkmode', id: string) => readFileSync(publicDir(`yr-symbols/${mode}/${id}.svg`), 'utf8')

/** Whether every character of a text is one XML 1.0 allows in a document */
function onlyXmlChars(text: string): boolean {
  return Array.from(text).every((character) => {
    const code = character.codePointAt(0)!
    return code === 0x9 || code === 0xA || code === 0xD || (code >= 0x20 && code <= 0xD7FF && code !== 0x7F && !(code >= 0x80 && code <= 0x9F)) || (code >= 0xE000 && code <= 0xFFFD) || (code >= 0x10000 && code <= 0x10FFFF)
  })
}

/** The tags of a document are all closed in order: well-formed text */
function wellFormed(svg: string): boolean {
  if (/&(?!(?:amp|lt|gt|quot|apos);)/.test(svg))
    return false
  const stack: string[] = []
  for (const part of svg.split('<').slice(1)) {
    const tag = part.slice(0, part.indexOf('>'))
    const name = tag.replace(/^\//, '').split(/[\s/]/)[0]!
    if (tag.startsWith('!') || tag.endsWith('/'))
      continue
    if (tag.startsWith('/')) {
      if (stack.pop() !== name)
        return false
    }
    else {
      stack.push(name)
    }
  }
  return stack.length === 0
}

describe('the symbols of Yr as inline SVG', () => {
  const FILES = (['lightmode', 'darkmode'] as const).flatMap(mode => YR_SYMBOLS.map(id => [mode, id] as const))

  it.each(FILES)('turns the file of %s/%s into a symbol: its viewBox and fill, its drawing unchanged, and nothing that runs or loads', (mode, id) => {
    const source = symbolFile(mode, id)
    const symbol = symbolDefinition(id, source)

    expect(symbol).toBeDefined()
    expect(symbol).toMatch(new RegExp(`^<symbol id="wds-${id}" viewBox="0 0 100 100" fill="none">`))
    expect(symbol).toMatch(/<\/symbol>$/)
    expect(wellFormed(symbol!)).toBe(true)
    // the paths are the file's own
    for (const path of source.match(/\sd="[^"]+"/g) ?? [])
      expect(symbol).toContain(path)
    expect(symbol).not.toMatch(/<script|<style|<foreignObject|<image|<a\s|\son\w+=|href="(?!#)|@import|javascript:/i)
  })

  it('makes the ids of a file its own: two symbols that both have a gradient `b` and a clip path `a` do not take each other\'s', () => {
    const source = symbolFile('lightmode', '09')
    const other = symbolFile('lightmode', '10')
    expect(source).toContain('id="a"')
    expect(other).toContain('id="a"')

    const [one, two] = [symbolDefinition('09', source)!, symbolDefinition('10', other)!]
    const ids = (symbol: string) => [...symbol.matchAll(/\sid="([^"]+)"/g)].map(match => match[1]!)
    expect(ids(one).every(id => id.startsWith('wds-09'))).toBe(true)
    expect(ids(two).every(id => id.startsWith('wds-10'))).toBe(true)
    // every reference of the file points at an id of the same symbol
    for (const symbol of [one, two]) {
      const defined = new Set(ids(symbol))
      const used = [...symbol.matchAll(/url\(#([^)]+)\)|href="#([^"]+)"/g)].map(match => match[1] ?? match[2]!)
      expect(used.length).toBeGreaterThan(0)
      for (const id of used)
        expect(defined.has(id), id).toBe(true)
    }
  })

  it('has no line breaks or indentation between the tags, which are no part of the drawing', () => {
    expect(symbolDefinition('04', symbolFile('lightmode', '04'))).not.toMatch(/>\s+</)
  })

  it('reads a `<?xml?>` prolog, takes a file with no viewBox or no svg for none, and carries a fill only where the root has one', () => {
    expect(symbolDefinition('x', '<?xml version="1.0"?>\n<svg viewBox="0 0 10 10"><path d="M0 0"/></svg>\n')).toBe('<symbol id="wds-x" viewBox="0 0 10 10"><path d="M0 0"/></symbol>')
    expect(symbolDefinition('x', '<svg width="10"><path d="M0 0"/></svg>')).toBeUndefined()
    expect(symbolDefinition('x', '<html></html>')).toBeUndefined()
    expect(symbolDefinition('x', '')).toBeUndefined()
  })

  it('places each image of the option as a `<use>` of its symbol at the same place and size, whatever order ECharts writes the attributes in', () => {
    const chart = [
      `<g><image href="${symbolPlaceholder('09')}" width="30" height="30" x="10.5" y="40" opacity="1" ecmeta_series_index="23" ecmeta_silent="true"></image>`,
      `<image ecmeta_ssr_type="chart" y="41" x="50" height="28" width="29" href="${symbolPlaceholder('09')}"/>`,
      `<image href="${symbolPlaceholder('04')}" width="30" height="30" x="90" y="40"></image></g>`,
    ].join('')
    const { svg, used } = placeSymbols(chart, () => true)

    expect(used).toEqual(['09', '04'])
    expect(svg).toBe([
      '<g><use href="#wds-09" xlink:href="#wds-09" x="10.5" y="40" width="30" height="30"/>',
      '<use href="#wds-09" xlink:href="#wds-09" x="50" y="41" width="29" height="28"/>',
      '<use href="#wds-04" xlink:href="#wds-04" x="90" y="40" width="30" height="30"/></g>',
    ].join(''))
  })

  it('leaves out an image whose symbol has no file, so that none is left as an address that loads nothing', () => {
    const { svg, used } = placeSymbols(`<g><image href="${symbolPlaceholder('09')}" width="30" height="30" x="1" y="2"></image><image href="${symbolPlaceholder('04')}" width="30" height="30" x="3" y="4"></image></g>`, symbol => symbol === '04')

    expect(used).toEqual(['04'])
    expect(svg).not.toContain('09')
    expect(svg).not.toContain(SYMBOL_PLACEHOLDER)
  })

  it('leaves any other image alone, and the drawing\'s own attributes', () => {
    const chart = '<g><image href="https://example.org/a.png" width="1" height="1"></image><path d="M0 0" fill="none"/></g>'

    expect(placeSymbols(chart, () => true)).toEqual({ svg: chart, used: [] })
  })
})

describe('tidyChart', () => {
  it('makes the numbers of ECharts\' ids one for all: the same chart is the same text however many charts the process has made', () => {
    const chart = (n: number) => `<svg><clipPath id="zr${n}-c0"><rect/></clipPath><g clip-path="url(#zr${n}-c0)"><path class="zr${n}-cls-0" d="M0 0"/></g><style ><![CDATA[\n.zr${n}-cls-0:hover {\npointer-events:none;\n}\n]]>\n</style></svg>`

    expect(tidyChart(chart(0))).toBe(tidyChart(chart(37)))
    expect(tidyChart(chart(37))).toBe('<svg><clipPath id="chart-c0"><rect/></clipPath><g clip-path="url(#chart-c0)"><path d="M0 0"/></g></svg>')
  })

  it('leaves no style rule behind, also one that taking out another would put together', () => {
    expect(tidyChart('<svg><sty<style>a</style>le>b{}</style></svg>')).toBe('<svg></svg>')
  })

  it('drops the attributes ECharts keeps for a page\'s interaction, and nothing else of a tag', () => {
    expect(tidyChart('<path d="M0 0" ecmeta_ssr_type="chart" ecmeta_data_index="4" fill="none" pointer-events="visible"/>')).toBe('<path d="M0 0" fill="none" pointer-events="visible"/>')
  })

  it('leaves the text of a drawing alone, even where it reads like an attribute or an id', () => {
    const text = '<text>ecmeta_x="1" class="a" zr9- ids</text>'

    expect(tidyChart(text)).toBe(text.replace('zr9-', 'chart-'))
  })
})

describe('the document around the chart', () => {
  const theme = STATIC_CHART_THEMES.light
  const chart = (inner: string) => `<svg width="300" height="100" xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 300 100"><rect width="300" height="100" fill="none"></rect>${inner}</svg>`
  const input = (over: Partial<Parameters<typeof meteogramSvg>[0]> = {}) => ({
    chart: chart(`<path d="M0 0L10 10"/><image href="${symbolPlaceholder('04')}" width="30" height="30" x="5" y="6"></image>`),
    width: 300,
    height: 100,
    theme,
    name: 'HAMBURG-FU.',
    stationId: '10147',
    title: 'Forecast chart for HAMBURG-FU.',
    description: 'A description.',
    footer: ['Source: DWD', 'Symbols: Yr'],
    symbolSource: (symbol: string) => symbol === '04' ? symbolFile('lightmode', '04') : undefined,
    ...over,
  })

  it('holds the paper, the heading, the chart moved under it, the defined symbols and the credits, in the size of the chart and its frame', () => {
    const svg = meteogramSvg(input())
    const height = HEADING_HEIGHT + 100 + FOOTER_HEIGHT

    expect(svg).toMatch(new RegExp(`^<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="300" height="${height}" viewBox="0 0 300 ${height}" role="img" aria-labelledby="title desc">`))
    expect(svg).toContain('<title id="title">Forecast chart for HAMBURG-FU.</title><desc id="desc">A description.</desc>')
    expect(svg).toContain(`<rect width="300" height="${height}" fill="${theme.paper}"/>`)
    expect(svg).toContain(`<g transform="translate(0 ${HEADING_HEIGHT})"><rect width="300" height="100" fill="none"></rect><path d="M0 0L10 10"/><use href="#wds-04"`)
    expect(svg).toMatch(/<defs><symbol id="wds-04" /)
    expect(svg.match(/<symbol /g)).toHaveLength(1)
    expect(svg).toContain('>Source: DWD</text>')
    expect(svg).toContain('>Symbols: Yr</text>')
    expect(svg).toContain(`fill="${theme.textStrong}">HAMBURG-FU.`)
    expect(svg).toContain('(10147)')
    expect(wellFormed(svg)).toBe(true)
    // the footer's lines stand under the chart, one under the other
    const ys = [...svg.matchAll(/<text x="10" y="(\d+)"[^>]*font-size="11"/g)].map(match => Number(match[1]))
    expect(ys).toEqual([HEADING_HEIGHT + 100 + 15, HEADING_HEIGHT + 100 + 29])
  })

  it('is as high as the heading, the chart and the lines of credit need: a footer of none leaves a margin of 8 px', () => {
    expect(imageHeight(100, 2)).toBe(HEADING_HEIGHT + 100 + FOOTER_HEIGHT)
    expect(imageHeight(100, 0)).toBe(HEADING_HEIGHT + 100 + 8)
    expect(meteogramSvg(input({ footer: [] }))).toContain(`height="${HEADING_HEIGHT + 108}"`)
  })

  it('defines no symbol that is not placed, and places none that has no file', () => {
    const none = meteogramSvg(input({ symbolSource: () => undefined }))

    expect(none).not.toContain('<symbol')
    expect(none).not.toContain('<use')
    expect(none).toContain('<defs></defs>')
    const unused = meteogramSvg(input({ chart: chart('<path d="M0 0"/>') }))
    expect(unused).not.toContain('<symbol')
  })

  it('is written in the colours of the theme: the dark paper, white strong text and the muted credits', () => {
    const svg = meteogramSvg(input({ theme: STATIC_CHART_THEMES.dark }))

    expect(svg).toContain(`fill="${STATIC_CHART_THEMES.dark.paper}"`)
    expect(svg).toContain(`fill="${STATIC_CHART_THEMES.dark.textMuted}"`)
  })

  it('escapes every text of it, which comes from outside: the name, the id, the title, the description and the credits', () => {
    const hostile = '<script>"&\'</script>'
    const svg = meteogramSvg(input({ name: hostile, stationId: hostile, title: hostile, description: hostile, footer: [hostile] }))

    expect(svg).not.toContain('<script')
    expect(svg.match(/&lt;script&gt;&quot;&amp;&apos;&lt;\/script&gt;/g)!.length).toBeGreaterThanOrEqual(5)
    expect(wellFormed(svg)).toBe(true)
  })

  it('leaves out what XML does not allow, and cuts a line that is too long to the width with an ellipsis', () => {
    const svg = meteogramSvg(input({ footer: [`a\u0000b\uFFFEc${'x'.repeat(400)}`], name: `${'n'.repeat(200)}` }))

    expect(onlyXmlChars(svg)).toBe(true)
    // the controls of the line are a space, as the other routes' lines have them, and what XML does not allow is gone
    expect(svg).toContain('>a bc')
    expect(svg).toMatch(/x…<\/text>/)
    expect(svg).toMatch(/n…<tspan/)
  })

  it('refuses a drawing that is no SVG document', () => {
    expect(() => meteogramSvg(input({ chart: '<g></g>' }))).toThrow(TypeError)
  })
})

describe('the image of a failure', () => {
  it('is a small paper with two lines, in a theme: at the width of the place, a quarter of it high at least 100 and at most 240 px', () => {
    const light = meteogramErrorSvg({ width: 800, detail: 'No station with this id' })

    expect(light).toMatch(/^<svg xmlns="http:\/\/www\.w3\.org\/2000\/svg" width="800" height="224" viewBox="0 0 800 224" role="img" aria-labelledby="title">/)
    expect(light).toContain('<title id="title">Forecast unavailable: No station with this id</title>')
    expect(light).toContain('fill="#f6f8fa"')
    expect(light).toContain('>Forecast unavailable</text>')
    expect(light).toContain('>No station with this id</text>')
    expect(meteogramErrorSvg({ width: 800, theme: 'dark', detail: 'x' })).toContain('fill="#161b22"')
    expect(meteogramErrorSvg({ width: 320, detail: 'x' })).toMatch(/height="100"/)
    expect(meteogramErrorSvg({ width: 2400, detail: 'x' })).toMatch(/height="240"/)
    expect(meteogramErrorSvg({ detail: 'x' })).toMatch(/width="800"/)
    expect(meteogramErrorSvg({ width: 5, detail: 'x' })).toMatch(/width="320"/)
  })

  it('escapes and cuts what it says, and leaves out what XML does not allow', () => {
    const svg = meteogramErrorSvg({ width: 400, detail: `<b>&"'\u0001\uFFFE ${'long '.repeat(80)}` })

    expect(svg).not.toContain('<b>')
    expect(onlyXmlChars(svg)).toBe(true)
    expect(svg).toContain('&lt;b&gt;&amp;&quot;&apos;')
    expect(svg).toMatch(/…<\/text>/)
    expect(wellFormed(svg)).toBe(true)
  })
})

describe('how long a forecast lives', () => {
  const ISSUE = Date.parse('2026-12-01T03:00:00Z')
  const HOUR = 3_600_000

  it('is until the next run is due: the issue and 6 hours', () => {
    expect(forecastLifeMs(ISSUE, ISSUE + 2 * HOUR)).toBe(4 * HOUR)
    expect(forecastLifeMs(ISSUE, ISSUE)).toBe(6 * HOUR)
    expect(forecastLifeMs(ISSUE, ISSUE + 6 * HOUR - 1)).toBe(1)
    expect(METEOGRAM_RUN_SECONDS).toBe(21_600)
  })

  it('is 10 minutes where the next run is due and the backend still answers this one', () => {
    expect(forecastLifeMs(ISSUE, ISSUE + 6 * HOUR)).toBe(METEOGRAM_OVERDUE_SECONDS * 1000)
    expect(forecastLifeMs(ISSUE, ISSUE + 50 * HOUR)).toBe(600_000)
    expect(METEOGRAM_OVERDUE_SECONDS).toBe(600)
  })

  it('is 5 minutes where the answer names no run, and never more than a run for one ahead of the clock', () => {
    expect(forecastLifeMs(null, ISSUE)).toBe(METEOGRAM_UNDATED_SECONDS * 1000)
    expect(forecastLifeMs(ISSUE + 40 * HOUR, ISSUE)).toBe(6 * HOUR)
    expect(forecastLifeMs(ISSUE + 3 * HOUR, ISSUE)).toBe(6 * HOUR)
  })

  it('is told to a browser in whole seconds, from 0 to the 6 hours of a run', () => {
    const expires = ISSUE + 6 * HOUR
    expect(meteogramRemainingSeconds(expires, expires - 4 * HOUR)).toBe(14_400)
    expect(meteogramRemainingSeconds(expires, expires - 1999)).toBe(1)
    expect(meteogramRemainingSeconds(expires, expires - 999)).toBe(0)
    expect(meteogramRemainingSeconds(expires, expires + HOUR)).toBe(0)
    // a clock that went backwards does not give more than a run
    expect(meteogramRemainingSeconds(expires, expires - 40 * HOUR)).toBe(21_600)
  })
})

describe('the words of the chart in the app\'s languages', () => {
  const CODES = LOCALES.map(locale => locale.code)

  it('names every language of the app, and no other', () => {
    for (const code of CODES)
      expect(messageLanguage(code)).toBe(code)
    for (const other of ['xx', 'EN', 'en-GB', '', 'de_hh', 'constructor', '__proto__'])
      expect(messageLanguage(other)).toBeUndefined()
  })

  it.each(CODES)('has plain text and `{name}` places in every message of the chart in %s: no plural, link or list syntax that the server\'s lookup would write out as it stands', (code) => {
    const catalogue = JSON.parse(readFileSync(fileURLToPath(new URL(`../../i18n/locales/${code}.json`, import.meta.url)), 'utf8')).meteogram as Record<string, unknown>
    const messages: string[] = []
    const walk = (node: unknown) => {
      if (typeof node === 'string')
        messages.push(node)
      else if (node && typeof node === 'object')
        Object.values(node).forEach(walk)
    }
    walk(catalogue.chart)
    walk(catalogue.runLabel)

    expect(messages.length).toBeGreaterThan(100)
    for (const message of messages) {
      expect(message, message).not.toMatch(/\||@[:.]|\{'|%\{|\$t\(/)
      expect(message.replace(/\{\w+\}/g, ''), message).not.toMatch(/[{}]/)
    }
  })

  it('fills the places from the named values, with an empty string for one that is not given', () => {
    const t = translatorFor('en')

    expect(t('meteogram.chart.label', { name: 'Hamburg' })).toBe('Forecast chart for Hamburg')
    expect(t('meteogram.chart.seriesTemperature', { unit: '°C' })).toBe('Temperature °C')
    expect(t('meteogram.chart.seriesTemperature', {})).toBe('Temperature ')
    expect(t('meteogram.chart.seriesTemperature')).toBe('Temperature ')
    // a key that is no message: the key itself
    const missing = 'meteogram.chart.snowChance'
    expect(t(missing)).toBe(missing)
  })

  it('speaks the language asked for, and English where it has no such message', () => {
    expect(translatorFor('de')('meteogram.chart.label', { name: 'Hamburg' })).toBe('Vorhersagediagramm für Hamburg')
    expect(translatorFor('fr')('meteogram.runLabel')).not.toBe(translatorFor('en')('meteogram.runLabel'))
    expect(translatorFor('de')('meteogram.chart.weather.clear')).not.toBe(translatorFor('en')('meteogram.chart.weather.clear'))
  })

  it('answers a key that no catalogue has, or that is of another branch, with the key, as the page\'s own i18n does', () => {
    const t = translatorFor('en')

    for (const key of ['meteogram.chart.nothingLikeThis', 'meteogram.chart', 'common.colon', 'meteogram.__proto__.x', 'meteogram.chart.constructor'])
      expect(t(key)).toBe(key)
  })
})

describe('the folder of Yr\'s symbols the server\'s bundle is made from', () => {
  it('is the one of nuxt.config.ts, as a server asset the server reads by the same name, and holds a file for every symbol in both modes', async () => {
    vi.stubGlobal('defineNuxtConfig', (given: unknown) => given)
    const config = (await import('../../nuxt.config')).default as { nitro?: { serverAssets?: Array<{ baseName: string, dir: string }> } }
    const asset = config.nitro?.serverAssets?.find(candidate => candidate.baseName === YR_SYMBOLS_ASSET)

    vi.unstubAllGlobals()
    expect(asset?.dir).toBe(YR_SYMBOLS_DIR)
    expect(YR_SYMBOLS_DIR).toBe('./public/yr-symbols')
    for (const mode of ['lightmode', 'darkmode'])
      expect(readdirSync(publicDir(`yr-symbols/${mode}`)).sort()).toEqual(YR_SYMBOLS.map(id => `${id}.svg`).sort())
  })

  it('is read once for each mode, as the files of the server\'s assets, and in the keys of the storage', async () => {
    const asked: string[] = []
    const sources = symbolSources(async (symbol, dark) => {
      asked.push(`${dark ? 'dark' : 'light'}:${symbol}`)
      return symbol === '04' ? undefined : `<svg viewBox="0 0 1 1">${symbol}</svg>`
    })
    const light = await sources(false)
    await sources(false)
    const dark = await sources(true)

    expect(asked.filter(key => key.startsWith('light:'))).toHaveLength(YR_SYMBOLS.length)
    expect(asked.filter(key => key.startsWith('dark:'))).toHaveLength(YR_SYMBOLS.length)
    expect(light.size).toBe(YR_SYMBOLS.length - 1)
    expect(light.has('04')).toBe(false)
    expect(dark.get('01d')).toBe('<svg viewBox="0 0 1 1">01d</svg>')
  })

  it('looks again where none was found, and is not kept where reading failed', async () => {
    let present = false
    let failing = true
    const log: unknown[] = []
    const real = console.error
    console.error = (...argument: unknown[]) => log.push(argument)
    try {
      const sources = symbolSources(async (symbol) => {
        if (failing)
          throw new Error('storage down')
        return present ? `<svg viewBox="0 0 1 1">${symbol}</svg>` : undefined
      })
      await expect(sources(false)).rejects.toThrow('storage down')
      failing = false
      expect((await sources(false)).size).toBe(0)
      expect(String(log.flat())).toContain('not in the server\'s assets')
      present = true
      expect((await sources(false)).size).toBe(YR_SYMBOLS.length)
    }
    finally {
      console.error = real
    }
  })
})
