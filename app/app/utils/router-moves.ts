import type { RouteLocationNormalized, Router } from 'vue-router'

// The move of the router that is under way, as far as something that writes the address on its own needs to know it (`useWhenStill`, GH-5147).
//
// The router runs one move at a time: a newer one cancels the one before it. So only the latest is kept, and the ends of the ones it replaced say nothing,
// however late they come (a change of language that another has overtaken still walks through its guards once its messages arrive). The latest is noted by a
// global route middleware of the app (`middleware/note-move.global.ts`), which runs before the middleware that loads a language's messages.

interface Moves {
  latest: RouteLocationNormalized | null
  ended: Promise<void> | null
  end: () => void
}

const byRouter = new WeakMap<Router, Moves>()

function movesOf(router: Router): Moves {
  const known = byRouter.get(router)
  if (known)
    return known
  const moves: Moves = { latest: null, ended: null, end: () => {} }
  byRouter.set(router, moves)
  const over = (to: RouteLocationNormalized) => {
    if (to !== moves.latest)
      return
    moves.latest = null
    moves.ended = null
    moves.end()
  }
  router.afterEach(to => over(to))
  router.onError((_, to) => over(to))
  return moves
}

/** Notes that the router has begun to move to `to` */
export function noteMove(router: Router, to: RouteLocationNormalized) {
  const moves = movesOf(router)
  moves.latest = to
  moves.ended ??= new Promise<void>((resolve) => {
    moves.end = resolve
  })
}

/**
 * The end of the move under way, or null where the router is still or only changes the query or the anchor of the address it is at, as a page's own writes do:
 * the next write replaces such a move and loses nothing.
 */
export function moveElsewhere(router: Router): Promise<void> | null {
  const moves = movesOf(router)
  return moves.latest && moves.latest.path !== router.currentRoute.value.path ? moves.ended : null
}
