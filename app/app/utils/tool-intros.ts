// The intro of each tool, once (GH-4672): what it shows, its providers and parameters, an example to open and a few questions, as Markdown in
// every language of the app, `i18n/about/<tool>.<language>.md`. The documentation's page of a tool includes the English one (`docs/web-app/<tool>.md`:
// ```` ```{include} ../../app/i18n/about/<tool>.en.md ````), so the text is written once; the About panel of the tool shows the reader's (GH-4673).
// The ten languages besides English are machine translations, marked as unreviewed in `i18n/TERMS.md`.
//
// A file is the lead (one or two paragraphs), a `## Example` with a link that opens the tool on a real place, and a `## Questions` whose `###` headings are the
// questions and the text below each the answer. The headings are in the language of the file; the structure is what `parseIntro` reads. Links in a file
// are routes of the app (`/explorer?...`, `/docs/...`), the same in every language: `tests/unit/tool-intros.test.ts` holds the files to that.

import { isLocaleCode, isLocalizedPath, localizedPath } from '../../shared/utils/locales'

/**
 * The address a link of an intro leads to in the language the intro is shown in (GH-4669): a route of the app that has a page for each language gets the
 * prefix (`/stripes?station=1` is `/de/stripes?station=1` in German); the documentation, which is English, and every address that is no route of the app are as written.
 *
 * @param href The link as the file has it
 * @param language The code of the locale the intro is shown in
 * @returns The address to link to
 */
export function localizeIntroLink(href: string, language: string): string {
  return href.startsWith('/') && !href.startsWith('//') && isLocaleCode(language) && isLocalizedPath(href) ? localizedPath(language, href) : href
}

/** The language the intros are written in, which a language that has none falls back to, as the catalogs do (`fallbackLocale` of `i18n.config.ts`) */
export const INTRO_SOURCE_LANGUAGE = 'en'

/** The tools that have an intro, by the key of the tool in `utils/sections.ts` (the files are named by it) */
export const INTRO_TOOLS = ['forecast', 'explorer', 'stripes', 'radar', 'climate', 'history', 'map', 'kostra', 'query'] as const
export type IntroTool = (typeof INTRO_TOOLS)[number]

/** The page of each tool in the documentation's Web app section (`docs/web-app/<page>.md`), which the About panel links to (GH-4673) */
export const INTRO_DOCS: Record<IntroTool, string> = {
  forecast: '/docs/web-app/forecast',
  explorer: '/docs/web-app/explorer',
  stripes: '/docs/web-app/climate-stripes',
  radar: '/docs/web-app/radar',
  climate: '/docs/web-app/climate',
  history: '/docs/web-app/history',
  map: '/docs/web-app/map',
  kostra: '/docs/web-app/heavy-rainfall',
  query: '/docs/web-app/query',
}

/** The files, loaded when asked for and not with the page: a bundle of its own for each */
const FILES = import.meta.glob<string>('../../i18n/about/*.md', { query: '?raw', import: 'default' })

/** The name of the file of a tool's intro in a language */
export function introFile(tool: IntroTool, language: string): string {
  return `${tool}.${language}.md`
}

/** Whether the app has the intro of a tool in a language (the file's name is a language code of the app, as the catalogs' are) */
export function hasIntro(tool: IntroTool, language: string): boolean {
  return `../../i18n/about/${introFile(tool, language)}` in FILES
}

/**
 * The Markdown of a tool's intro in a language, the English one where the language has none.
 *
 * @param tool The tool
 * @param language The code of a language of the app (`de`, `de-hh`)
 */
export async function loadToolIntro(tool: IntroTool, language: string): Promise<string> {
  const load = FILES[`../../i18n/about/${introFile(tool, language)}`] ?? FILES[`../../i18n/about/${introFile(tool, INTRO_SOURCE_LANGUAGE)}`]
  if (!load)
    throw new Error(`no intro for the tool ${tool}`)
  return load()
}

/** The parts of an intro */
export interface ToolIntro {
  /** The paragraphs before the first heading, as Markdown */
  lead: string
  /** The heading of the example, as written in the language, and its Markdown */
  example: { heading: string, body: string }
  /** The heading of the questions, and each question with its answer as Markdown */
  questions: { heading: string, items: Array<{ question: string, answer: string }> }
}

/** A fence's opening or closing line (three or more backticks or tildes) */
const FENCE = /^ {0,3}(`{3,}|~{3,})/

/**
 * Reads the parts of an intro: the lead, the `##` section of the example and the `##` section of the questions, whose `###` headings are the questions.
 * A text that does not have that shape is an error, which is what the test of the files wants to hear.
 *
 * @param markdown The text of a file
 */
export function parseIntro(markdown: string): ToolIntro {
  const sections: Array<{ level: number, heading: string, lines: string[] }> = [{ level: 0, heading: '', lines: [] }]
  let fence: string | null = null
  for (const line of markdown.split('\n')) {
    const mark = FENCE.exec(line)?.[1]
    if (mark && fence === null)
      fence = mark
    else if (mark && fence !== null && mark[0] === fence[0] && mark.length >= fence.length)
      fence = null
    const heading = fence === null && !mark ? /^(#{2,3}) +(\S.*)$/.exec(line) : null
    if (heading)
      sections.push({ level: heading[1]!.length, heading: heading[2]!.trim(), lines: [] })
    else
      sections[sections.length - 1]!.lines.push(line)
  }
  const text = (lines: string[]) => lines.join('\n').trim()
  const [lead, ...rest] = sections
  const [example, questions, ...more] = rest
  if (!text(lead!.lines) || example?.level !== 2 || questions?.level !== 2 || more.some(section => section.level !== 3))
    throw new Error('an intro is a lead, a `##` example and a `##` of questions with a `###` for each')
  if (!text(example.lines) || !more.length || more.some(section => !text(section.lines)))
    throw new Error('the example and every question of an intro have a text')
  if (text(questions.lines))
    throw new Error('the questions of an intro have no text before the first question')
  return {
    lead: text(lead!.lines),
    example: { heading: example.heading, body: text(example.lines) },
    questions: { heading: questions.heading, items: more.map(section => ({ question: section.heading, answer: text(section.lines) })) },
  }
}
