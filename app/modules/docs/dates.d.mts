// The types of `dates.mjs`, which is plain JavaScript so that the image's workflow can run it with any Node.

export interface FileDates {
  /** The day (`YYYY-MM-DD`, UTC) of the last commit that changed the file, or undefined where it cannot be said */
  of: (file: string) => string | undefined
}

export interface GitDates extends FileDates {
  /** Every file that is there now and has a date, by its path below the top of the checkout */
  all: () => Record<string, string>
  /** The top of the checkout */
  top: string
}

export const DATES_VERSION: 1
export function fileDates(from: string, paths: readonly string[]): GitDates | undefined
export function datesFromFile(file: string, root: string): FileDates | undefined
export function latestDay(days: ReadonlyArray<string | undefined>): string | undefined
