import type { ComputedRef, InjectionKey, Ref } from 'vue'
import type { DocsNavGroup } from '~/utils/docs-navigation'

/**
 * The navigation of the documentation, read from the build's file once for the header of the documentation (`DocsHeader.vue`, GH-5029) and
 * the layout of its pages: both ask under one key. The layout waits for it; the header does not, and the server waits for it either way.
 */
export function useDocsNavigationFile() {
  // the file is asked for with the build's id, so that a deploy that changes the toctrees is not served the menu of the one before from the
  // browser's cache (the server keeps its hour); a file that is not a list (the app's shell, which answers a missing file with a 200) is no menu
  const { app: { buildId } } = useRuntimeConfig()
  return useAsyncData('docs:navigation', () => $fetch<unknown>(`${DOCS_NAVIGATION_URL}?v=${encodeURIComponent(buildId)}`, { responseType: 'json' }), {
    transform: asNavigation,
    default: () => [],
    // not on the server of `nuxt dev`: Nitro's own fetch finds none of the files of `public/` there (the dev server serves them itself), so the menu is the browser's
    server: !import.meta.dev,
  })
}

/**
 * The navigation of the documentation as the layout of its pages has it (GH-4653): the layout (`layouts/docs.vue`) holds the side menu, which stays
 * where it is while the page beside it is another, and hands the page what it needs of the navigation (the path above its title, the neighbours).
 */
export interface DocsNavigation {
  groups: Ref<DocsNavGroup[]>
  /** The path above the title of the page at the current route */
  crumbs: ComputedRef<Array<{ title: string, path: string }>>
}

const KEY: InjectionKey<DocsNavigation> = Symbol('docs-navigation')

/** For the layout of the documentation, which holds the navigation */
export function provideDocsNavigation(navigation: DocsNavigation) {
  provide(KEY, navigation)
}

/** For a page of the documentation, which is shown inside the layout */
export function useDocsNavigation(): DocsNavigation {
  const navigation = inject(KEY)
  if (!navigation)
    throw new Error('A page of the documentation is shown inside the layout of the documentation (layouts/docs.vue)')
  return navigation
}
