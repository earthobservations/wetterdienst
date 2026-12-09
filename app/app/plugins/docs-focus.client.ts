import { arrivesAtAnotherPage } from '~/utils/docs-focus'

/**
 * Tells the page of the documentation that is about to be shown that the reader has come to it from another page, so that it takes the focus
 * on its heading (GH-4653). It lives here and not in the layout of the documentation because a page is chosen from anywhere (the search, a link
 * of the app), where that layout does not exist yet. The browser's own first load is none: no page has been left.
 */
export default defineNuxtPlugin(() => {
  const arrived = useState('docs:focus-heading', () => false)
  useRouter().afterEach((to, from, failure) => {
    if (!failure)
      arrived.value = arrivesAtAnotherPage(from, to)
  })
})
