// `llms.txt` and `llms-full.txt` (GH-3419): written by the build of the documentation (`modules/docs/build.ts`) with a stand-in for the
// address of the site, since the build does not know where an instance is reached, and served by two routes of the server that put the
// instance's own address (`NUXT_PUBLIC_SITE_URL`) in its place, as the sitemap does. A stand-in and not the hosted instance's address, so
// that a page of the documentation that names that address is not changed with it.

/** What the build writes where the address of the site goes: a host that cannot exist (RFC 2606), which no page of the documentation names */
export const LLMS_SITE = 'https://llms-site.invalid'

/** The base name of the folder of the two files among the server's assets (`nitro.serverAssets`, which `modules/docs` adds) */
export const LLMS_ASSET = 'docs-llms'

/** The text of a file of the build with the address of the site in the stand-in's place (as written: a replacement string would read `$&` in an address as a pattern) */
export function withSite(text: string, origin: string): string {
  return text.replaceAll(LLMS_SITE, () => origin)
}
