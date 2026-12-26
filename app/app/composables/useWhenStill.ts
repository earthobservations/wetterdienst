import { splitLocalePath } from '#shared/utils/locales'
import { moveElsewhere } from '~/utils/router-moves'

/** The page of a path: the same in every language, with a slash at its end or without */
const pageOf = (path: string) => splitLocalePath(path).path.replace(/\/+$/, '') || '/'

/**
 * For what a component writes into its page's address when something arrives or a pause ends, and not at the reader's click: such a `router.replace` would
 * cancel a move of the reader's that is still under way, a pick of the language or a link whose page's code is still loading (GH-5147), or land on the next
 * page's address.
 *
 * The move under way is the one `utils/router-moves.ts` knows of. The component's own writes change the query alone and are not waited for.
 *
 * @returns A function that calls `write` once no such move is under way, at once where none is, and only if the router is then on the page the component was
 * set up on (in any language) and the component is still there
 */
export function useWhenStill() {
  const router = useRouter()
  const ownPage = pageOf(router.currentRoute.value.path)
  let gone = false
  onScopeDispose(() => {
    gone = true
  })

  return async function whenStill(write: () => void) {
    // (again after each one: a move that began as another ended is waited for too)
    for (let move = moveElsewhere(router); move; move = moveElsewhere(router))
      await move
    if (!gone && pageOf(router.currentRoute.value.path) === ownPage)
      write()
  }
}
