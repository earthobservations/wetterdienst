/**
 * Whether the browser says it has a connection (GH-4866), from `navigator.onLine` and the window's `online` and `offline` events. The browser's word is only half of it: `online`
 * says that there is a network, not that the backend is on it, so a page that shows a failure keeps its own text, and this is what tells the reader the likely cause. True on
 * the server and until the page is mounted, so that what it renders there is what the browser renders first (no mismatch on hydration).
 */
export function useOnline() {
  const online = ref(true)
  onMounted(() => {
    online.value = navigator.onLine
  })
  useEventListener('online', () => {
    online.value = true
  })
  useEventListener('offline', () => {
    online.value = false
  })
  return online
}
