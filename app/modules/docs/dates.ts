import { execFileSync } from 'node:child_process'
import { realpathSync } from 'node:fs'
import { relative, resolve } from 'node:path'
import process from 'node:process'

// The day each file of the documentation was last committed (GH-4667), for the `<lastmod>` of its page in the sitemap. A date is
// given only where git can back it: the build has the repository with its whole history (not a shallow clone, whose every file
// would be dated by the one commit it holds), and the file is committed and unchanged since. Otherwise there is none, and the
// page has no `lastmod`: the Docker build has no `.git` (`.dockerignore`), so the image's sitemap has none for the documentation.

export interface FileDates {
  /** The day (`YYYY-MM-DD`, UTC) of the last commit that changed the file, or undefined where git cannot say */
  of: (file: string) => string | undefined
}

function git(top: string, args: string[]): string {
  return execFileSync('git', ['-C', top, '-c', 'core.quotepath=false', ...args], {
    encoding: 'utf8',
    stdio: ['ignore', 'pipe', 'ignore'],
    maxBuffer: 1 << 30,
    env: { ...process.env, LC_ALL: 'C' },
  })
}

/** A path with its links resolved, as git names the top of a checkout (`/tmp` is `/private/tmp` on macOS); as it is where it does not exist */
function real(path: string): string {
  try {
    return realpathSync(path)
  }
  catch {
    return resolve(path)
  }
}

/** The day of a commit time, in UTC */
function dayOf(milliseconds: number): string {
  return new Date(milliseconds).toISOString().slice(0, 10)
}

/**
 * The dates of the files below some folders of a checkout.
 *
 * @param from A folder inside the checkout
 * @param paths The files and folders to date, absolute (the documentation, and the files of the repository's root its pages include)
 * @returns The lookup, or undefined where there is no checkout, it is shallow, or git is not there: no file is then dated
 */
export function fileDates(from: string, paths: readonly string[]): FileDates | undefined {
  try {
    const top = git(from, ['rev-parse', '--show-toplevel']).trim()
    if (!top || git(top, ['rev-parse', '--is-shallow-repository']).trim() !== 'false')
      return undefined
    const specs = paths.map(path => relative(top, real(path)))
    if (specs.some(spec => spec.startsWith('..')))
      return undefined
    const dates = new Map<string, number>()
    let current = Number.NaN
    for (const line of git(top, ['log', '--format=@%cI', '--name-only', '--no-renames', '--', ...specs]).split('\n')) {
      if (line.startsWith('@'))
        current = Date.parse(line.slice(1))
      else if (line && !Number.isNaN(current))
        dates.set(line, Math.max(dates.get(line) ?? 0, current))
    }
    // a file changed since its last commit, or never committed, has no date git can back
    const open = new Set(git(top, ['status', '--porcelain', '-z', '--no-renames', '--untracked-files=all', '--', ...specs])
      .split('\0')
      .filter(entry => entry.length > 3)
      .map(entry => entry.slice(3)))
    return {
      of: (file) => {
        const name = relative(top, real(file))
        const time = open.has(name) ? undefined : dates.get(name)
        return time ? dayOf(time) : undefined
      },
    }
  }
  catch {
    return undefined
  }
}

/** The latest of some days, or undefined if one is missing (a page one of whose files has no date has none) */
export function latestDay(days: ReadonlyArray<string | undefined>): string | undefined {
  if (days.length === 0 || days.includes(undefined))
    return undefined
  return (days as string[]).reduce((a, b) => (a > b ? a : b))
}
