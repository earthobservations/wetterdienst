// Which source the GHCN daily reader of the backend took a station's file from. NOAA's NCEI is read first; when it fails (a 503
// in an outage) the reader takes the AWS mirror, whose file may end months earlier, and tells it in the `source-fallback` warning
// of the answer (GH-4230). The app's `/_ghcn/annual` passes the warning on in its own answer's `metadata.warnings` (GH-4390), so a
// test that must know reads it there (GH-4387).

import { MAX_MISSING_IN_A_ROW } from '../../server/utils/ghcnAnnual'

/** The code of the warning the backend gives when a station's file came from the mirror */
export const SOURCE_FALLBACK = 'source-fallback'

/** Whether an answer of the generic API (`/api/values` with its metadata), or the app's own `/_ghcn/annual`, says that a file was read from the mirror */
export function readFromMirror(answer: unknown): boolean {
  const warnings = (answer as { metadata?: { warnings?: unknown } } | null | undefined)?.metadata?.warnings
  return Array.isArray(warnings) && warnings.some(warning => (warning as { code?: unknown } | null)?.code === SOURCE_FALLBACK)
}

/** The days of January in which a source may have published no day of the new year yet: it lags, and both servers keep what they read for half a day */
const PUBLICATION_LAG_DAYS = 10

export interface RunningYearCheck {
  /** Whether the running year was checked: it cannot be where the file came from the mirror */
  checked: boolean
  /** What is wrong with the last year, null if nothing is */
  problem: string | null
}

/**
 * What holds of the last year of a station's annual values. Where NCEI answered, the last year is the running one and has no value
 * yet. Where the mirror answered its file may end in an earlier year, so the running year is not asked for, and a year before it
 * may have a value, being over. NCEI answering without the running year is a problem; the mirror's file ending in a year before it
 * is not.
 *
 * Around the turn of the year, both in UTC:
 * - With at most `MAX_MISSING_IN_A_ROW` days of December after today (from the 27th), the running year may have a value by the
 *   rules of `ghcnAnnual.ts`, or none.
 * - In the first `PUBLICATION_LAG_DAYS` days of January NCEI may have no day of the running year yet: the last year may then
 *   be the one just over, with a value or without.
 *
 * @param values - The annual rows of the answer, in order
 * @param today - The day it is
 * @param mirror - Whether the file was read from the mirror
 */
export function checkRunningYear(values: ReadonlyArray<{ timestamp: string, value: number | null }>, today: Date, mirror: boolean): RunningYearCheck {
  const year = today.getUTCFullYear()
  const month = today.getUTCMonth()
  const day = today.getUTCDate()
  const last = values.at(-1)
  if (!last)
    return { checked: !mirror, problem: 'the answer has no years' }
  const lastYear = Number(last.timestamp.slice(0, 4))
  const yearJustOver = month === 0 && day <= PUBLICATION_LAG_DAYS && lastYear === year - 1
  const mirrorYearOver = mirror && lastYear < year
  const yearNearlyOver = month === 11 && day >= 31 - MAX_MISSING_IN_A_ROW && lastYear === year
  if (!mirror && lastYear !== year && !yearJustOver)
    return { checked: true, problem: `the last year is ${lastYear}, not the running ${year}, although NCEI answered` }
  if (last.value !== null && !yearJustOver && !yearNearlyOver && !mirrorYearOver)
    return { checked: !mirror, problem: `the last year ${lastYear} has the value ${last.value}, not null` }
  return { checked: !mirror, problem: null }
}
