import { existsSync, readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { defineNuxtModule } from 'nuxt/kit'

// The day of the release this build is of (GH-4667), for the `<lastmod>` of the app's own pages in the sitemap. The date is the one
// `CHANGELOG_APP.md` gives the release whose version `package.json` has, and only for a build of a release as written: with entry files
// in `changelog.d/app/` (GH-5243) or entries under `[Unreleased]` the build holds changes that no date names, and there is none. It says "the app as it was released that day",
// not that each page was edited then. The pages of the providers and of the documentation have dates of their own, or none.

/**
 * The release date a changelog gives a version.
 *
 * @param changelog The text of `CHANGELOG_APP.md`
 * @param version The version of the app (`package.json`)
 * @returns `YYYY-MM-DD`, or undefined where the version is not a released section, or the changelog has unreleased entries
 */
export function releaseDate(changelog: string, version: string): string | undefined {
  const unreleased = /^## \[Unreleased\][^\n]*\n([\s\S]*?)(?=^## \[)/m.exec(changelog)
  if (unreleased?.[1]?.trim())
    return undefined
  const escaped = version.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  return new RegExp(`^## \\[${escaped}\\] - (\\d{4}-\\d{2}-\\d{2})\\s*$`, 'm').exec(changelog)?.[1]
}

/**
 * Whether there are changelog entries no release has taken up yet.
 *
 * @param folder `changelog.d/app`, which a release empties and git then does not have
 */
export function hasPendingEntries(folder: string): boolean {
  return existsSync(folder) && readdirSync(folder).some(name => name.endsWith('.md'))
}

export default defineNuxtModule({
  meta: { name: 'app-release' },
  setup(_options, nuxt) {
    const changelog = join(nuxt.options.rootDir, '..', 'CHANGELOG_APP.md')
    const manifest = join(nuxt.options.rootDir, 'package.json')
    // where either is not there (an image built without the changelog) the app's pages have no `lastmod`, and the build goes on
    if (!existsSync(changelog) || !existsSync(manifest) || nuxt.options.runtimeConfig.appLastmod)
      return
    if (hasPendingEntries(join(nuxt.options.rootDir, '..', 'changelog.d', 'app')))
      return
    const version = (JSON.parse(readFileSync(manifest, 'utf8')) as { version?: string }).version
    const day = version ? releaseDate(readFileSync(changelog, 'utf8'), version) : undefined
    if (day)
      nuxt.options.runtimeConfig.appLastmod = day
  },
})
