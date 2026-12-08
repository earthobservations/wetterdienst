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

  it('are the tools of the app, by their key, in the order the app lists them', () => {
    expect(INTRO_TOOLS).toEqual(TOOLS.map(tool => tool.key))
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

  it.each(INTRO_TOOLS.flatMap(tool => CODES.map(language => [tool, language] as const)))('%s in %s has a lead, an example and two to four questions that are answered, and parses as Markdown', async (tool, language) => {
    const text = read(tool, language)
    const intro = parseIntro(text)
    expect(intro.lead.length).toBeGreaterThan(200)
    expect(intro.example.body).toMatch(/\]\(\//)
    expect(intro.questions.items.length).toBeGreaterThanOrEqual(2)
    expect(intro.questions.items.length).toBeLessThanOrEqual(4)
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

  it.each(INTRO_TOOLS)('%s has in English about 150 to 300 words (the links and the code count as words), and every other language the length of it, within half', (tool) => {
    const reference = words(read(tool, INTRO_SOURCE_LANGUAGE))
    expect(reference).toBeGreaterThanOrEqual(150)
    expect(reference).toBeLessThanOrEqual(320)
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

  it.each(INTRO_TOOLS)('%s has an example that opens the tool where the app has it, with no query of another', (tool) => {
    const { example } = english(tool)
    const href = links(example.body).find(target => target.startsWith('/'))!
    const route = TOOLS.find(entry => entry.key === tool)!.to
    // the example is the tool itself (the query tool is written in SQL: the link is its page)
    expect(href.split('?')[0]!.split('#')[0]).toBe(route)
    expect(href).not.toMatch(/[\s"<>]/)
    expect(href).not.toMatch(/%[^0-9A-F]/)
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

  const PAGE_OF = { forecast: 'forecast', explorer: 'explorer', stripes: 'climate-stripes', radar: 'radar', history: 'history', map: 'map', kostra: 'heavy-rainfall', query: 'query' } as const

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
