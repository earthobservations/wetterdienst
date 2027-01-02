// The "Try an example" links of the tools (GH-4789): a question a newcomer can answer with one press. Each is an ordinary link of its tool, so it can be
// shared. None names a date: a record is shown whole or by the tool's own default, and every station is one that still reports.
import { comparePath } from './compare-link'

export interface Example {
  /** The words are `toolExamples.<tool>.<key>` */
  key: string
  to: string
  /** The year the words name: the first of the record shown (tests/ui/test_app_examples.py holds it to DWD's) */
  since?: number
}

// `shape=long`, whatever the server's own default: a chart plots the rows of the long shape only
function explorer(resolution: string, parameter: string, station: string) {
  return `/explorer?provider=dwd&network=observation&resolution=${resolution}&dataset=climate_summary&parameters=${parameter}&mode=station&stations=${station}&shape=long`
}

export const EXAMPLES = {
  forecast: [
    { key: 'berlin', to: '/meteogram?station=10384' },
    { key: 'hamburg', to: '/meteogram?station=10147' },
    { key: 'zugspitze', to: '/meteogram?station=10961' },
  ],
  explorer: [
    { key: 'temperature', to: explorer('annual', 'temperature_air_mean_2m', '02290') },
    { key: 'rain', to: explorer('monthly', 'precipitation_amount', '03987') },
    { key: 'sunshine', to: explorer('annual', 'sunshine_duration', '01975') },
  ],
  stripes: [
    { key: 'hohenpeissenberg', to: '/stripes?station=02290', since: 1781 },
    { key: 'berlin', to: '/stripes?station=00403', since: 1719 },
    { key: 'frankfurt', to: '/stripes?station=01420', since: 1937 },
  ],
  climate: [
    { key: 'hamburg', to: '/climate?station=01975' },
    { key: 'zugspitze', to: '/climate?station=05792' },
    { key: 'newYork', to: '/climate?provider=noaa&network=ghcn&station=USW00094728' },
  ],
  compare: [
    { key: 'hamburgMunich', to: comparePath(['01975', '03379']) },
    { key: 'zugspitzeHamburg', to: comparePath(['05792', '01975']) },
  ],
  kostra: [
    { key: 'cologne', to: '/kostra?lat=50.94&lon=6.96' },
    { key: 'munich', to: '/kostra?lat=48.14&lon=11.58' },
  ],
} satisfies Record<string, Example[]>

export type ExampleTool = keyof typeof EXAMPLES
