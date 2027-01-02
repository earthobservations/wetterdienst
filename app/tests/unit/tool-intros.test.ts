import type { BuildResult } from '../../modules/docs/build'
import { existsSync, mkdtempSync, readdirSync, readFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { afterAll, beforeAll, describe, expect, it } from 'vitest'
import { TOOLS } from '../../app/utils/sections'
import { hasIntro, INTRO_SOURCE_LANGUAGE, INTRO_TOOLS, introFile, loadToolIntro, parseIntro } from '../../app/utils/tool-intros'
import { buildDocs } from '../../modules/docs/build'
import { parseBody } from '../../modules/docs/ids'
import { docsPaths } from '../../modules/docs/paths'
import { LOCALES } from '../../shared/utils/locales'

// The intro of each tool, once, in every language (GH-4672): `i18n/about/<tool>.<language>.md`, which the documentation's page of the tool includes
// (the English one) and the About panel of the tool will show (GH-4673). Every tool has one in every language of the app, each parses, and the
// ten translations hold what English holds that a translation must not change: the links, the code, the number of the questions.

const ABOUT = join(import.meta.dirname, '..', '..', 'i18n', 'about')
const CODES: string[] = LOCALES.map(locale => locale.code)
const read = (tool: string, language: string) => readFileSync(join(ABOUT, `${tool}.${language}.md`), 'utf8')

const words = (text: string) => text.split(/\s+/).filter(Boolean).length
/** The targets of the Markdown links of a text, in order */
const links = (text: string) => [...text.matchAll(/\]\(([^)\s]+)\)/g)].map(match => match[1]!)
/** The code of a text, as written: the fenced blocks and the spans, which a translation leaves as they are */
const code = (text: string) => [...text.matchAll(/```[\s\S]*?```|`[^`\n]+`/g)].map(match => match[0]).toSorted()

describe('the files', () => {
  it('are the intro of every tool in every language of the app, and no other', () => {
    const wanted = INTRO_TOOLS.flatMap(tool => CODES.map(code => introFile(tool, code))).toSorted()
    expect(readdirSync(ABOUT).filter(name => name.endsWith('.md')).toSorted()).toEqual(wanted)
    expect(readdirSync(ABOUT).filter(name => !name.endsWith('.md'))).toEqual([])
  })

  it('are the tools of the app but the comparison, which has no About panel, by their key, in the order the app lists them', () => {
    expect(INTRO_TOOLS).toEqual(TOOLS.map(tool => tool.key).filter(key => key !== 'compare'))
  })

  it.each(INTRO_TOOLS.flatMap(tool => CODES.map(language => [tool, language] as const)))('%s in %s is known to the app, and loads', async (tool, language) => {
    expect(hasIntro(tool, language)).toBe(true)
    expect(await loadToolIntro(tool, language)).toBe(read(tool, language))
  })

  it('load the English text for a language the app has none of', async () => {
    expect(hasIntro('map', 'xx')).toBe(false)
    expect(await loadToolIntro('map', 'xx')).toBe(read('map', INTRO_SOURCE_LANGUAGE))
  })
})

describe('each intro', () => {
  const english = (tool: string) => parseIntro(read(tool, INTRO_SOURCE_LANGUAGE))

  it.each(INTRO_TOOLS.flatMap(tool => CODES.map(language => [tool, language] as const)))('%s in %s has a lead, an example and two to six questions that are answered, and parses as Markdown', async (tool, language) => {
    const text = read(tool, language)
    const intro = parseIntro(text)
    expect(intro.lead.length).toBeGreaterThan(200)
    expect(intro.example.body).toMatch(/\]\(\//)
    expect(intro.questions.items.length).toBeGreaterThanOrEqual(2)
    expect(intro.questions.items.length).toBeLessThanOrEqual(6)
    expect(intro.questions.items.every(item => item.question.endsWith('?') || item.question.endsWith('？'))).toBe(true)
    // the parser that renders the pages reads it, and finds the two sections and the questions in it
    const body = await parseBody(text)
    const headings = JSON.stringify(body).match(/"tag":"h([23])"/g) ?? []
    expect(headings).toHaveLength(2 + intro.questions.items.length)
    // no leftover heading of the page, directive or unclosed fence
    expect((text.match(/^```/gm)?.length ?? 0) % 2).toBe(0)
    expect(text.endsWith('\n')).toBe(true)
    expect(text).not.toMatch(/^# /m)
    expect(text).not.toMatch(/\{(?:include|toctree|ref|term|doc)\}/)
  })

  it.each(INTRO_TOOLS)('%s has in English 150 to 600 words (the links and the code count as words; the About panel shows the intro, GH-4673, and what the old text of the page said that the intro did not), and every other language the length of it, within half', (tool) => {
    const reference = words(read(tool, INTRO_SOURCE_LANGUAGE))
    expect(reference).toBeGreaterThanOrEqual(150)
    expect(reference).toBeLessThanOrEqual(600)
    for (const language of CODES.filter(code => code !== INTRO_SOURCE_LANGUAGE))
      expect(words(read(tool, language)), `${tool} in ${language}`).toBeGreaterThan(reference * 0.55)
    for (const language of CODES.filter(code => code !== INTRO_SOURCE_LANGUAGE))
      expect(words(read(tool, language)), `${tool} in ${language}`).toBeLessThan(reference * 1.6)
  })

  it.each(INTRO_TOOLS)('%s is the same in every language where a translation must not change it: the links, the code, the questions', (tool) => {
    const reference = read(tool, INTRO_SOURCE_LANGUAGE)
    const questions = english(tool).questions.items.length
    for (const language of CODES.filter(code => code !== INTRO_SOURCE_LANGUAGE)) {
      const text = read(tool, language)
      expect(links(text), `${tool} in ${language}`).toEqual(links(reference))
      expect(code(text), `${tool} in ${language}`).toEqual(code(reference))
      expect(parseIntro(text).questions.items, `${tool} in ${language}`).toHaveLength(questions)
    }
  })

  // the keys of the address that each page reads, as the files that read them name them (`route.query.<key>`, `query.<key>`)
  const READS: Record<string, { keys: string[], files: string[] }> = {
    forecast: { keys: ['station'], files: ['app/components/MeteogramTool.vue'] },
    explorer: { keys: ['provider', 'network', 'resolution', 'dataset', 'parameters', 'mode', 'stations', 'startDate', 'endDate'], files: ['app/components/ExplorerTool.vue'] },
    stripes: { keys: ['station', 'start_year'], files: ['app/components/StripesTool.vue'] },
    radar: { keys: [], files: ['app/components/RadarTool.vue'] },
    climate: { keys: ['provider', 'network', 'station'], files: ['app/components/ClimateTool.vue'] },
    history: { keys: ['provider', 'network', 'resolution', 'dataset', 'stations'], files: ['app/components/HistoryTool.vue'] },
    map: { keys: ['layer', 'station'], files: ['app/utils/map-tool.ts'] },
    kostra: { keys: ['lat', 'lon'], files: ['app/components/KostraTool.vue', 'app/utils/kostra.ts'] },
    query: { keys: [], files: ['app/components/QueryTool.vue'] },
  }

  it.each(INTRO_TOOLS)('%s has an example that opens the tool on a well-formed address whose query keys are those the page reads', (tool) => {
    const { example } = english(tool)
    const href = links(example.body).find(target => target.startsWith('/'))!
    const route = TOOLS.find(entry => entry.key === tool)!.to
    // the example is the tool itself (the query tool is written in SQL: the link is its page)
    expect(href.split('?')[0]!.split('#')[0]).toBe(route)
    expect(href).not.toMatch(/[\s"<>]/)
    expect(href).not.toMatch(/%[^0-9A-F]/)
    const keys = [...new URLSearchParams(href.split('?')[1] ?? '').keys()]
    const { keys: known, files } = READS[tool]!
    expect(keys.filter(key => !known.includes(key)), `${tool}: ${href}`).toEqual([])
    // and the page does read each, by its name
    const source = files.map(file => readFileSync(join(import.meta.dirname, '..', '..', file), 'utf8')).join('\n')
    for (const key of keys)
      expect(source, `${tool}: ${key}`).toMatch(new RegExp(`(?:[qQ]uery|q)\\.${key}\\b|query\\['${key}'\\]`))
  })
})

describe('the numbers of a translation', () => {
  // a number is written in the language of the page (TERMS.md, "Numbers, dates and coordinates"): the separators of its locale, which `Intl` knows; the
  // coordinates keep the point, and links and code are as the source has them
  const TAGS: Record<string, string> = { 'de': 'de-DE', 'de-hh': 'de-DE', 'lb': 'de-LU', 'fr': 'fr-FR', 'es': 'es-ES', 'it': 'it-IT', 'pl': 'pl-PL', 'nl': 'nl-NL', 'cs': 'cs-CZ', 'da': 'da-DK' }
  // and, in the radar's intro only, the parenthesised citations of the WMO guide (`(7.2.2, 7.9, 7.10.4.1)`, `(WMO-No. 8, 2024, Vol. III, 7.1.1, 7.9)`), whose section
  // numbers are a name and no quantity: a number like `7.9` is exempt nowhere else, and not outside such a parenthesis
  const WMO_CITATION = /\([^()]*(?<![\d.,])7\.\d{1,2}(?:\.\d{1,2})*(?!\d)[^()]*\)/g
  const prose = (text: string, tool = '') => {
    const plain = text.replace(/```[\s\S]*?```|`[^`\n]+`|\]\([^)]*\)/g, ' ').replace(/\d+\.\d+ ?[NS], ?\d+\.\d+ ?[EWO]/g, ' ')
    return tool === 'radar' ? plain.replace(WMO_CITATION, ' ') : plain
  }
  /** The numbers of English prose that are written with a separator or a decimal, as [text, value, decimals]: whole numbers and years are the languages' own */
  const numbersOf = (text: string, tool = '') => [...prose(text, tool).matchAll(/(?<![\d.,])(\d{1,3}(?:,\d{3})+|\d+\.\d+)(?!\d)/g)].map((match) => {
    const written = match[1]!
    return [written, Number(written.replaceAll(',', '')), written.includes('.') ? written.split('.')[1]!.length : 0] as const
  })

  it.each(INTRO_TOOLS)('%s has every number of the English one written as its language writes it, and none the English way', (tool) => {
    const numbers = numbersOf(read(tool, INTRO_SOURCE_LANGUAGE), tool)
    for (const [language, tag] of Object.entries(TAGS)) {
      const text = prose(read(tool, language), tool)
      for (const [, value, decimals] of numbers) {
        const local = new Intl.NumberFormat(tag, { minimumFractionDigits: decimals, maximumFractionDigits: decimals }).format(value)
        expect(text, `${tool} in ${language}: ${local}`).toContain(local)
      }
      // what is left of English separators: a decimal point between digits, or a comma that groups thousands
      expect(text.match(/\d\.\d(?!\d{2}\b)|(?<!\d)[1-9]\d{0,2},\d{3}\b/g) ?? [], `${tool} in ${language}`).toEqual([])
    }
  })

  it('holds the files to the numbers they have', () => {
    // if an intro gets another, it is held too, and this says which are
    expect(INTRO_TOOLS.flatMap(tool => numbersOf(read(tool, INTRO_SOURCE_LANGUAGE), tool).map(([written]) => written)).toSorted()).toEqual(
      ['0.325', '0.325', '10,000,000', '130,000', '135.8', '2.6', '2.6', '26.3', '312.0', '48.9', '500,000', '55.1', '67.9'].toSorted(),
    )
  })
})

describe('the documentation', () => {
  const paths = docsPaths()
  let root = ''
  let result: BuildResult

  beforeAll(async () => {
    root = mkdtempSync(join(tmpdir(), 'tool-intros-'))
    result = await buildDocs({ root, env: { WD_DOCS_DIR: paths.source, WD_DOCS_GENERATED: paths.generated, WD_DOCS_OUTPUTS: paths.outputs } })
  }, 60_000)

  afterAll(() => {
    rmSync(root, { recursive: true, force: true })
  })

  const PAGE_OF = { forecast: 'forecast', explorer: 'explorer', stripes: 'climate-stripes', radar: 'radar', climate: 'climate', history: 'history', map: 'map', kostra: 'heavy-rainfall', query: 'query' } as const

  it('has a page for each tool that opens with its English intro, and none of its sources is a problem', () => {
    expect(result.problems.filter(problem => /web-app\/|about\//.test(problem))).toEqual([])
    for (const tool of INTRO_TOOLS) {
      const page = result.pages.find(entry => entry.file === `web-app/${PAGE_OF[tool]}.md`)
      expect(page, tool).toBeDefined()
      const { lead } = parseIntro(read(tool, INTRO_SOURCE_LANGUAGE))
      // the page starts with the text of the file, which is the page's description too
      expect(page!.body.trimStart().startsWith(lead.split('\n')[0]!.slice(0, 80)), tool).toBe(true)
      expect(page!.description.length, tool).toBeGreaterThan(40)
      expect(lead.startsWith(page!.description.slice(0, 40)), tool).toBe(true)
      // the questions are headings of the page, which a link can name
      const text = existsSync(join(root, '.docs-build', 'public', 'docs', 'web-app', `${PAGE_OF[tool]}.md`)) ? readFileSync(join(root, '.docs-build', 'public', 'docs', 'web-app', `${PAGE_OF[tool]}.md`), 'utf8') : ''
      for (const item of parseIntro(read(tool, INTRO_SOURCE_LANGUAGE)).questions.items)
        expect(text, `${tool}: ${item.question}`).toContain(`### ${item.question}`)
    }
  })

  it('has every link of an intro to the documentation lead to a page and to a heading of it that exist', () => {
    const ids = new Map(result.pages.map(page => [page.route, new Set(page.ids)]))
    for (const tool of INTRO_TOOLS) {
      for (const href of links(read(tool, INTRO_SOURCE_LANGUAGE)).filter(target => target.startsWith('/docs'))) {
        const [route, anchor] = href.split('#') as [string, string | undefined]
        expect(ids.has(route!), `${tool}: ${href}`).toBe(true)
        if (anchor !== undefined)
          expect(ids.get(route!)!.has(anchor), `${tool}: ${href}`).toBe(true)
      }
    }
  })
})
