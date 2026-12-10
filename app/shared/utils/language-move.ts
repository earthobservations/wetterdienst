// A visitor who has picked a language is taken to it before the page starts (GH-4669). The server sends the page of an address with no prefix in English, for every
// visitor; with it goes a few lines of script, the first thing of its head, which reads the cookie of the pick and, if it names another language of the app, replaces the
// address with the same page in that language (`location.replace`: one more load, no entry in the history). The replace is started before anything of the app is read, so
// in practice the app is not drawn in the wrong language and no tool is up to write its state into the address (a navigation that has been started is not waited for:
// on a very slow server the English page may be seen for a moment); nothing is moved after the page is the visitor's. The server redirects nobody and reads neither the cookie nor
// `Accept-Language`: a crawler has no cookie, so the script does nothing for it.
//
// It is sent only with the pages that have a URL for each language and are pages (`server/utils/seoHead.ts`), never with an address that has a prefix, so it cannot
// run twice, and a cookie that names no language, or English, does nothing. It is an inline script of the head that nuxt-security gives the nonce of the response.
import { DEFAULT_LOCALE, LANGUAGE_COOKIE, LOCALES } from './locales'

/**
 * The script that moves a page to the language of the pick.
 *
 * @returns The text of a `<script>` element's body: self-contained, with no dependency on the app
 */
export function languageMoveScript(): string {
  const codes = JSON.stringify(LOCALES.map(locale => locale.code).filter(code => code !== DEFAULT_LOCALE))
  return `(function(){try{var m=/(?:^|; )${LANGUAGE_COOKIE}=([^;]*)/.exec(document.cookie);if(!m)return;var c=decodeURIComponent(m[1]);if(${codes}.indexOf(c)<0)return;`
    + `var l=location;l.replace('/'+c+(l.pathname==='/'?'':l.pathname)+l.search+l.hash)}catch(e){}})()`
}
