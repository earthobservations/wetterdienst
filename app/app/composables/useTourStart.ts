import type { Component } from 'vue'

/**
 * Starting and ending a tool's tour (GH-5035). The tour's code is asked for at the first start, so that a reader who
 * takes no tour loads the button alone; only once it is in is the page's own tool set aside. It ends with the page
 * (a link, Back, another language), and what had the focus at the start has it again, at the place the reader was.
 *
 * @param load the tour's component, `() => import(...)`
 * @param options
 * @param options.endsOnLink a link to the page itself (a station picked in the header's search) ends the tour too: the
 * tour's copy does not read the address, and the reader's tool shows what was linked
 */
export function useTourStart(load: () => Promise<{ default: Component }>, options: { endsOnLink?: boolean } = {}) {
  const { t } = useI18n()
  const toast = useToast()
  const route = useRoute()
  // the component in a box: a component's type is a union, which a ref of it would take apart
  const tour = shallowRef<{ component: Component } | null>(null)
  let starter: HTMLElement | null = null
  let scroll = 0
  let starting = false

  async function start() {
    if (tour.value || starting)
      return
    starting = true
    const path = route.path
    // Safari gives a button no focus on a click: the body is then the active element, which is no starter
    const active = document.activeElement
    starter = active instanceof HTMLElement && active !== document.body ? active : null
    try {
      const loaded = await load()
      // the reader has moved on while it was on its way
      if (route.path !== path)
        return
      scroll = window.scrollY
      tour.value = { component: markRaw(loaded.default) }
    }
    catch {
      toast.add({
        title: t('tour.notLoaded'),
        color: 'error',
        actions: [{ label: t('common.reloadPage'), icon: 'i-ph-arrows-clockwise', onClick: () => reloadNuxtApp({ force: true }) }],
      })
    }
    finally {
      starting = false
    }
  }

  async function end() {
    if (!tour.value)
      return
    tour.value = null
    await nextTick()
    window.scrollTo({ top: scroll })
    // the button is gone where the empty area is (a selection was made since): the one in the header is then the way back
    const button = starter?.isConnected ? starter : document.querySelector<HTMLElement>('[data-testid="tour-start"]')
    button?.focus({ preventScroll: true })
  }

  watch(() => route.path, () => {
    tour.value = null
  })
  if (options.endsOnLink) {
    // an entry of the history is what tells a link from the tool writing its own address
    let entry: unknown
    watch(tour, (now) => {
      if (now)
        entry = window.history.state?.position
    })
    watch(() => route.fullPath, () => {
      if (tour.value && window.history.state?.position !== entry)
        tour.value = null
    })
  }

  return { tour, start, end }
}
