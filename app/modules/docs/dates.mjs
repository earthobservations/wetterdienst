// The day each file of the documentation was last committed (GH-4667), for the `<lastmod>` of its page in the sitemap. Plain JavaScript on purpose:
// the build of the documentation (`build.ts`) uses it, and so does `scripts/docs-dates.mjs`, which the image's workflow runs on a runner that has
// Node but not necessarily the version that runs TypeScript (`docker-publish-app.yml`). The types are `dates.d.mts`.
//
// A date is given only where git can back it: the checkout has the repository with its whole history (not a shallow clone, whose every file would
// be dated by the one commit it holds), and the file is committed and unchanged since. The Docker build has no `.git` (`.dockerignore`), so the
// workflow writes the dates of a full checkout into a file that the image copies (`.docs-dates.json`), which `datesFromFile` reads: git wins where
// it is there, and with neither a page has no `lastmod`.
import { execFileSync } from 'node:child_process'
import { existsSync, readFileSync, realpathSync } from 'node:fs'
import { basename, dirname, join, relative, resolve, sep } from 'node:path'
import process from 'node:process'

function git(top, args) {
  return execFileSync('git', ['-C', top, '-c', 'core.quotepath=false', ...args], {
    encoding: 'utf8',
    stdio: ['ignore', 'pipe', 'ignore'],
    maxBuffer: 1 << 30,
    env: { ...process.env, LC_ALL: 'C' },
  })
}

/** A path with its links resolved, as git names the top of a checkout (`/tmp` is `/private/tmp` on macOS); for a file that is not there, its folder's */
function real(path) {
  const absolute = resolve(path)
  try {
    return realpathSync(absolute)
  }
  catch {
    const folder = dirname(absolute)
    return folder === absolute ? absolute : join(real(folder), basename(absolute))
  }
}

/** The day of a commit time, in UTC */
function dayOf(milliseconds) {
  return new Date(milliseconds).toISOString().slice(0, 10)
}

/** A path relative to a folder, written with `/` whatever the system: the key of the file's date */
function keyOf(root, file) {
  return relative(root, file).split(sep).join('/')
}

/**
 * The dates of the files below some folders of a checkout.
 *
 * @param {string} from A folder inside the checkout
 * @param {readonly string[]} paths The files and folders to date, absolute (the documentation, and the files of the repository's root its pages include)
 * @returns The lookup, or undefined where there is no checkout, it is shallow, or git is not there: no file is then dated
 */
export function fileDates(from, paths) {
  try {
    const top = git(from, ['rev-parse', '--show-toplevel']).trim()
    if (!top || git(top, ['rev-parse', '--is-shallow-repository']).trim() !== 'false')
      return undefined
    const specs = paths.map(path => relative(top, real(path)))
    if (specs.some(spec => spec.startsWith('..')))
      return undefined
    const dates = new Map()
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
    const of = (file) => {
      const name = keyOf(top, real(file))
      const time = open.has(name) ? undefined : dates.get(name)
      return time ? dayOf(time) : undefined
    }
    return {
      of,
      // every file that is there now, below the checkout's top: the dates a build without git is given
      all: () => Object.fromEntries([...dates.keys()].filter(name => existsSync(join(top, name)) && of(join(top, name))).sort().map(name => [name, of(join(top, name))])),
      top,
    }
  }
  catch {
    return undefined
  }
}

/** What the file of dates is: a version, and the day of each file by its path below the root of the repository */
export const DATES_VERSION = 1

/**
 * The dates a workflow wrote down (`scripts/docs-dates.mjs`), for a build that has no git.
 *
 * @param {string} file The JSON file, `{ "version": 1, "dates": { "docs/usage/quickstart.md": "2026-12-01" } }`
 * @param {string} root The root of the repository the paths are below: the folder above `docs/`
 * @returns The lookup, or undefined where the file is not there or is not one of this version (no file is then dated)
 */
export function datesFromFile(file, root) {
  try {
    if (!existsSync(file))
      return undefined
    const document = JSON.parse(readFileSync(file, 'utf8'))
    if (document?.version !== DATES_VERSION || document.dates === null || typeof document.dates !== 'object')
      return undefined
    const base = resolve(root)
    return {
      of: (path) => {
        const day = document.dates[keyOf(base, resolve(path))]
        return typeof day === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(day) ? day : undefined
      },
    }
  }
  catch {
    return undefined
  }
}

/** The latest of some days, or undefined if one is missing (a page one of whose files has no date has none) */
export function latestDay(days) {
  if (days.length === 0 || days.includes(undefined))
    return undefined
  return days.reduce((a, b) => (a > b ? a : b))
}
