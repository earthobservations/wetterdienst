import { splitLocalePath } from '#shared/utils/locales'

/**
 * The path of the page the visitor is on without the prefix of its language (GH-4669): `/about` for `/de/about` and for `/about`, which is what the lists of
 * pages (`shared/utils/seo.ts`, `utils/sections.ts`) are written in. `route.path` has the prefix.
 *
 * @returns A computed path, `/` for the home page of every language
 */
export function usePagePath() {
  const route = useRoute()
  return computed(() => splitLocalePath(route.path).path)
}
