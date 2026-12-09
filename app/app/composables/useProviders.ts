import type { ProvidersResponse } from '#shared/types/api'

/**
 * What the backend says each provider is and which networks it has, from `GET /api/providers`. The pages, the
 * Explorer's selects and the command palette share the one request, by its key: the answer is static and about
 * 20 kilobytes, so the next one asks for nothing. What a network offers (its resolutions, datasets and
 * parameters) is not in it: that is `GET /api/coverage` of the network, asked for where one is chosen.
 *
 * `immediate: false` leaves the asking to the caller (`execute()`), for a page that needs the answer on some of its paths only
 * (the documentation's). Not awaited by the caller, as the other pages do not: a top-level `await` in a page suspends the route
 * behind the request, and a page change in the browser would show nothing until it answered. The server waits for it (the page is drawn from it, GH-4668).
 */
export function useProviders(options: { immediate?: boolean } = {}) {
  const asked = useFetch<ProvidersResponse>('/api/providers', { key: 'providers', ...API_ANSWER_FOR_PAGE, ...options })
  // an answer that the server could not get (the backend was down, or slow) is the page's payload: the browser asks again once it has the page, as a reader's Retry would
  if (import.meta.client && getCurrentInstance()) {
    onMounted(() => {
      if (asked.error.value)
        void asked.refresh()
    })
  }
  return asked
}
