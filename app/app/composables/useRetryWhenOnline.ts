/**
 * Asks again for what failed when the connection returns (GH-4866): a failure's notice has its Retry, and a reader who went offline and came back should not have to find it.
 * `retry` is the notice's own (`useRetry`'s, so that a press made meanwhile and this one are one request) and runs on the browser's `online` event only while `failed` says
 * the notice is shown: a page that has nothing the matter is not asked again, and one that failed for another reason (the backend said no) is asked once, as its Retry would.
 *
 * @param failed whether the notice is shown
 * @param retry what its Retry does
 */
export function useRetryWhenOnline(failed: () => boolean, retry: () => unknown) {
  useEventListener('online', () => {
    if (failed())
      void retry()
  })
}
