import type { ResponseWarning } from '#shared/types/api'

/**
 * The words of the server's warnings (`metadata.warnings`) for a reader of the Explorer and the Query page (GH-5066). The server writes its message for callers
 * of the API (option names, backticks); the pages word each warning in their own language by its `code` and its structured members (`parameter`, `stations`),
 * never by reading the message. The words are `serverWarnings.<code>` of the locale files. A code that is not listed here, as of a newer server, shows the
 * server's message without its markup.
 */

/** The codes an answer of `/api/values`, `/api/interpolate` or `/api/summarize` can carry for what the pages ask: each has words in every locale */
export const WORDED_CODES = [
  'unknown-station',
  'station-without-rows',
  'no-station-read',
  'station-skipped',
  'positions-unavailable',
  'position-unplaced',
  'step-without-resolution',
  'parameter-without-rows',
  'parameter-ended',
  'deprecated-parameter',
  'file-skipped',
  'source-fallback',
  'unreadable-timestamp',
  'other-window-left-out',
  'window-not-closed',
  'missing-value-marker',
  'calm-wind-direction',
  'rejected-by-plausibility',
  'timeout-partial',
  'source-data-left-out',
  'no-station-within-distance',
  'point-not-surrounded',
  'parameter-not-estimated',
  'elevation-unknown',
  'wmo-ids-unavailable',
  'wigos-ids-unavailable',
  'station-codes-unavailable',
] as const

type WordedCode = typeof WORDED_CODES[number]

/** The codes that have a sentence of their own for the Explorer, which names its controls (`serverWarnings.<code>.explorer`) */
export const EXPLORER_HINTS: ReadonlySet<WordedCode> = new Set<WordedCode>([
  'station-without-rows',
  'station-skipped',
  'positions-unavailable',
  'missing-value-marker',
  'calm-wind-direction',
  'rejected-by-plausibility',
  'no-station-within-distance',
  'point-not-surrounded',
  'parameter-not-estimated',
  'elevation-unknown',
  'deprecated-parameter',
])

/** The controls of the Explorer the hints name, each by the key of the label the page shows on it */
export const CONTROL_LABELS = {
  advancedSettings: 'explorer.advancedSettings',
  dateRange: 'dateRange.label',
  dropNulls: 'explorer.dropNulls',
  elevation: 'interpolation.elevation',
  interpolationOptions: 'explorer.interpolationOptions',
  mode: 'explorer.mode',
  modeStation: 'explorer.modeStation',
  modeSummary: 'explorer.modeSummary',
  parametersLabel: 'parameterSelection.parametersLabel',
  skipEmpty: 'explorer.skipEmpty',
  threshold: 'explorer.threshold',
  valuesOptions: 'explorer.valuesOptions',
} as const

/** How many stations a sentence names; the server's list is itself cut, so the sentence never counts them */
export const STATIONS_NAMED = 5

export interface WarningWords {
  t: (key: string, named?: Record<string, string>) => string
  /** The page the words are for: the Explorer's hints name controls the Query page does not have */
  page: 'explorer' | 'query'
  /** A `resolution/dataset[/parameter]` of the warning as the page writes it */
  subject: (path: string) => string
  /** A station's id as the page names it */
  station: (id: string) => string
}

export interface WarningLine {
  text: string
  /** Set where the text is the server's own, which is English */
  lang?: 'en'
}

const isWorded = (code: string): code is WordedCode => (WORDED_CODES as readonly string[]).includes(code)

function lineOf(warning: ResponseWarning, words: WarningWords): WarningLine {
  const { code, parameter, stations } = warning
  if (!isWorded(code))
    return { text: warning.message.replaceAll('`', ''), lang: 'en' }
  const { t } = words
  const key = `serverWarnings.${code}`
  // a warning about several parameters names none of them, and has a sentence that stands without
  let text = !parameter && code === 'parameter-not-estimated' ? t(`${key}.general`) : t(`${key}.text`)
  if (parameter)
    text = `${words.subject(parameter)}${t('common.colon')} ${text}`
  if (stations?.length) {
    const named = stations.slice(0, STATIONS_NAMED).map(words.station).join('; ')
    text = `${text} ${t(code === 'timeout-partial' ? 'serverWarnings.stationsNotRead' : 'serverWarnings.stations', { stations: named })}`
  }
  if (words.page === 'explorer' && EXPLORER_HINTS.has(code)) {
    const labels = Object.fromEntries(Object.entries(CONTROL_LABELS).map(([name, label]) => [name, t(label)]))
    text = `${text} ${t(`${key}.explorer`, labels)}`
  }
  return { text }
}

/** The warnings as lines of the page, in their order; warnings that come to the same words (one for each station left out) are told once */
export function warningLines(warnings: readonly ResponseWarning[], words: WarningWords): WarningLine[] {
  const lines = new Map<string, WarningLine>()
  for (const warning of warnings) {
    const line = lineOf(warning, words)
    lines.set(line.text, line)
  }
  return [...lines.values()]
}
