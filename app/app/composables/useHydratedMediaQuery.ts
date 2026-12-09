import type { ComputedRef } from 'vue'

/**
 * `useMediaQuery` for what the server draws too (GH-4668). The server has no window to measure, so it draws the page as if no query matched; the
 * browser's own `useMediaQuery` answers at once, at the first render of the page it takes over, and a markup that depends on it then differs from the
 * server's (Vue's "Hydration node mismatch"). This is false until the page is the browser's (the first mount of the component taken over from the server),
 * and the browser's answer after. A component that is made after the page has been taken over, which is every one of a page the reader goes to and of
 * a tool, has the answer at once.
 *
 * @param query The media query
 * @param options Those of `useMediaQuery`
 * @returns Whether the query matches, in the browser, once the page is its own
 */
export function useHydratedMediaQuery(query: string, options?: Parameters<typeof useMediaQuery>[1]): ComputedRef<boolean> {
  const matches = useMediaQuery(query, options)
  const ready = ref(import.meta.client && !useNuxtApp().isHydrating)
  if (!ready.value && import.meta.client && getCurrentInstance())
    onMounted(() => ready.value = true)
  return computed(() => ready.value && matches.value)
}
