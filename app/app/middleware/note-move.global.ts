import { noteMove } from '~/utils/router-moves'

// Every move is noted as it begins (`utils/router-moves.ts`). A file of the app's middleware runs before the middleware a module adds when the app starts, the
// one that loads a language's messages among them, which a router guard registered by a plugin or a component would run after.
export default defineNuxtRouteMiddleware((to) => {
  if (import.meta.client)
    noteMove(useRouter(), to)
})
