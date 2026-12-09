import { acceptLanguageToRenderFor } from '../../shared/utils/language'
import { LANGUAGE_COOKIE } from '../../shared/utils/locales'

// The page is rendered on the server (GH-4668), in the language `@nuxtjs/i18n` chooses there: the `wd_lang` cookie, else `Accept-Language`, else German.
// The head of the shell is told in English for a request that has neither (`pickRequestLocale`, `server/plugins/seo-head.ts`): that is a crawler's, whose
// page is English. So that the text of the page says what the head says, such a request is given `Accept-Language: en` before the page is rendered. The module reads the header in the
// order it is written and the head by weight, so a header whose weights, spaces or `*` the two read differently is given the order the head reads
// (`acceptLanguageToRenderFor`); every other request is as it came.
export default defineNitroPlugin((nitroApp) => {
  nitroApp.hooks.hook('render:before', ({ event }) => {
    const language = acceptLanguageToRenderFor(getCookie(event, LANGUAGE_COOKIE), getRequestHeader(event, 'accept-language'))
    if (language)
      event.node.req.headers['accept-language'] = language
  })
})
