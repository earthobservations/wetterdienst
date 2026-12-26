import type { LocationQuery } from 'vue-router'

/**
 * A key for a tool that reads its address once, at setup (GH-4853): it changes, and the tool is made anew from the address, when the reader arrives at
 * another view of the page by a new entry of the history or a step in it (the header's search, Back, Forward), which the tool on the screen would not follow.
 * What the tool writes itself replaces the entry it is on (`router.replace`), and so is no visit. The address is the tool's to write, so the two never differ.
 *
 * @param readsAddress - Whether the tool is to be made anew for this address: a tool that follows some addresses itself leaves those to it
 * @returns The key of the tool's component
 */
export function useToolVisit(readsAddress: (query: LocationQuery) => boolean = () => true) {
  const route = useRoute()
  const visit = ref(0)
  // the router keeps the place of the entry in the history's state: a push counts it up, a step back or forward moves it, a replace leaves it
  const entry = (): unknown => import.meta.client ? window.history.state?.position : undefined
  let shown = { entry: entry(), query: JSON.stringify(route.query) }
  // a step between two entries with the same address changes nothing to watch: the entry is noted all the same, or the next write would read as an arrival
  onScopeDispose(useRouter().afterEach((to, from, failure) => {
    if (!failure && to.fullPath === from.fullPath)
      shown.entry = entry()
  }))
  watch(() => route.fullPath, () => {
    const now = { entry: entry(), query: JSON.stringify(route.query) }
    const arrived = now.entry !== shown.entry && now.query !== shown.query
    shown = now
    if (arrived && readsAddress(route.query))
      visit.value++
  })
  return visit
}
