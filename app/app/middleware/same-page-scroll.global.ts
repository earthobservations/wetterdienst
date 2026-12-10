import { splitLocalePath } from '#shared/utils/locales'

/**
 * A page in another language is the same page (GH-4669): `/settings` and `/de/settings` differ in their paths, which the router takes for another page and
 * scrolls to its top, though the language was picked where the reader was. Nuxt's scroll behaviour asks the `meta.scrollToTop` of a route (a function is called
 * with the two routes), so a move between the languages of a page keeps the place; every other move is as it was.
 */
export default defineNuxtRouteMiddleware((to) => {
  // (the first page has no page before it: `START_LOCATION` matches nothing, and a first load scrolls to its anchor; a link with an anchor scrolls to it)
  to.meta.scrollToTop = (next, previous) => previous.matched.length === 0 || next.hash !== '' || splitLocalePath(next.path).path !== splitLocalePath(previous.path).path
})
