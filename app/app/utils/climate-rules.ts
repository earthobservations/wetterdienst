// The rules of completeness and of normals the climate page applies in the browser (GH-4791), after WMO-No. 1203, section 4.4. They stand in one place so
// that `statistics` with `reference` (GH-4797) can take their place once it is released: a month's mean may lack 10 days, at most 4 in a row; a sum may lack none; a normal
// needs 80 % of the reference years; a year's mean is weighted by the days of its months.

/** The query parameters that say when `statistics` calls a month's mean complete */
export const MEAN_COMPLETENESS = { max_missing: '10', max_missing_run: '4' } as const

export const REFERENCES = ['1991-2020', '1961-1990', 'all'] as const
export type Reference = typeof REFERENCES[number]

export function yearsOfReference(reference: Reference): [number, number] | null {
  if (reference === 'all')
    return null
  const [from, to] = reference.split('-').map(Number)
  return [from!, to!]
}

/** The years of a reference a normal needs: 80 % of them, or ten where the whole record is taken (which is no normal) */
export function yearsNeeded(reference: Reference): number {
  const span = yearsOfReference(reference)
  return span ? Math.ceil((span[1] - span[0] + 1) * 0.8) : 10
}

export interface ClimateNormal { value: number | null, years: number }

/** The mean over the years of a reference of the values that are complete (not null), where there are enough of them */
export function monthNormalOf(values: readonly { year: number, value: number | null }[], reference: Reference): ClimateNormal {
  const span = yearsOfReference(reference)
  const taken = values.filter(one => one.value !== null && (!span || (one.year >= span[0] && one.year <= span[1]))).map(one => one.value!)
  return { value: taken.length >= yearsNeeded(reference) ? taken.reduce((sum, value) => sum + value, 0) / taken.length : null, years: taken.length }
}

/** The days of each month: of a year, or of an average one (February 28.25) for a normal */
function daysOf(year?: number): number[] {
  const leap = year !== undefined && year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0)
  return [31, year === undefined ? 28.25 : leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
}

/** The annual figure of twelve monthly figures: a sum, or a mean weighted by the months' days; null where one month is missing */
export function annualOf(values: readonly (number | null)[], kind: 'mean' | 'sum', year?: number): number | null {
  if (values.length !== 12 || values.includes(null))
    return null
  const present = values as number[]
  if (kind === 'sum')
    return present.reduce((sum, value) => sum + value, 0)
  const days = daysOf(year)
  return present.reduce((sum, value, index) => sum + value * days[index]!, 0) / days.reduce((sum, value) => sum + value, 0)
}
