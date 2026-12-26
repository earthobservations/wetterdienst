import { isNavigationFailure, NavigationFailureType } from 'vue-router'
import { splitLocalePath } from '#shared/utils/locales'

/** The page of a path: the same in every language, with a slash at its end or without */
const pageOf = (path: string) => splitLocalePath(path).path.replace(/\/+$/, '') || '/'

/**
 * For what a component writes into its page's address when something arrives or a pause ends, and not at the reader's click: such a `router.replace` would
 * cancel a move of the reader's that is still under way, a pick of the language or a link whose page's code is still loading (GH-5147), or land on the next
 * page's address.
 *
 * A move to another path is seen by a guard. A change of language loads its messages before that guard runs, so the module's hook tells of it. The component's
 * own writes change the query alone and are not waited for: the next one replaces them.
 *
 * @returns A function that calls `write` once no such move is under way, at once where none is, and only if the router is then on the page the component was
 * set up on (in any language) and the component is still there
 */
export function useWhenStill() {
  const router = useRouter()
  const ownPage = pageOf(router.currentRoute.value.path)
  let moving: Promise<void> | null = null
  let arrive = () => {}
  let gone = false

  function start() {
    moving ??= new Promise<void>((resolve) => {
      arrive = resolve
    })
  }
  function end() {
    moving = null
    arrive()
  }

  onScopeDispose(useNuxtApp().hook('i18n:beforeLocaleSwitch', ({ initialSetup }) => {
    if (!initialSetup)
      start()
  }))
  onScopeDispose(router.beforeEach((to, from) => {
    if (to.path !== from.path)
      start()
  }))
  onScopeDispose(router.afterEach((_, __, failure) => {
    // a cancelled move has another behind it, which is still under way
    if (!isNavigationFailure(failure, NavigationFailureType.cancelled))
      end()
  }))
  onScopeDispose(router.onError(end))
  onScopeDispose(() => {
    gone = true
    end()
  })

  return async function whenStill(write: () => void) {
    // (again after each one: a move that began as another ended is waited for too)
    for (let move = moving; move; move = moving)
      await move
    if (!gone && pageOf(router.currentRoute.value.path) === ownPage)
      write()
  }
}
