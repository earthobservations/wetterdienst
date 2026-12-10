import type { RouteLocationRaw } from 'vue-router'
import { isLocalizedPath } from '#shared/utils/locales'

/**
 * The address of a page of the app in the language of the page that is open (GH-4669): `localePath` of `@nuxtjs/i18n`, which gives a page that has a URL for
 * each language its prefix (`/explorer` is `/de/explorer`), and leaves the pages that have none as they are. The module answers an empty string for those
 * (`/docs`, `/widget`: the documentation is English and has one URL), so they are not given to it.
 *
 * Every link and every move to a page of the app goes through it, so that no link of a page in German leads to the English one; `tests/e2e/locale-urls.spec.ts`
 * reads the HTML of pages in every language and finds none that does.
 *
 * @returns A function that takes a path (`/about`, with a query or an anchor) or a route location, and the language to write it in, the page's own where it is left out
 */
export function useAppLocalePath() {
  const localePath = useLocalePath()
  const router = useRouter()
  return (to: RouteLocationRaw, locale?: Parameters<typeof localePath>[1]): string => {
    if (typeof to === 'string') {
      // an address that is no path of the app (`https://`, `mailto:`, `//host`) is not a page: it is as it is
      if (!to.startsWith('/') || to.startsWith('//'))
        return to
      return isLocalizedPath(to) ? localePath(to, locale) : to
    }
    const path = 'path' in to ? to.path : undefined
    if (path === undefined || isLocalizedPath(path))
      return localePath(to, locale)
    // a route location of a page with one URL (`{ path: '/docs', query }`): written out as its address
    return router.resolve(to).fullPath
  }
}
