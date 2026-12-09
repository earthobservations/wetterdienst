import type { ComputedRef, InjectionKey, Ref } from 'vue'
import type { DocsNavBlock, DocsNavGroup } from '~/utils/docs-navigation'

/**
 * The navigation of the documentation as the layout of its pages has it (GH-4653): the layout (`layouts/docs.vue`) holds the sidebar, which stays
 * where it is while the page beside it is another, and hands the page what it needs of the navigation (the blocks of the disclosure above the
 * page on a narrow window, the neighbours of the page) so that the file is read once.
 */
export interface DocsNavigation {
  groups: Ref<DocsNavGroup[]>
  /** The blocks of the sidebar for the page at the current route */
  blocks: ComputedRef<DocsNavBlock[]>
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
