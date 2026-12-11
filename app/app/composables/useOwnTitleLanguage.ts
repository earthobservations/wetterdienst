import type { TitleLanguageClaim } from '#shared/utils/title-language'

/**
 * What the page at the router's path has said of the language of its title (GH-4729), which the route announcer reads (`announcedTitleLanguage`). Shared
 * state, so the page that says it and `app.vue`, which draws the announcer, meet.
 *
 * @returns A ref of the claim, or null where no page has said one
 */
export function useTitleLanguageClaim() {
  return useState<TitleLanguageClaim | null>('title-language-claim', () => null)
}

/**
 * Says the language of the page's own title, for a page whose path does not tell it: the title of a provider's page is the provider's English name once the
 * provider is known, and the catalogue's, in the pick's language, until then (WCAG 3.1.2). The route announcer says the title after a navigation, so it is told.
 * The claim is the page's own: it names the page's path, so a page that has gone leaves none behind that another page at another path would be read in.
 *
 * @param language The language tag of the title, or nothing where the title is the catalogue's (the pick's language, which the path alone tells)
 */
export function useOwnTitleLanguage(language: () => string | undefined) {
  const claim = useTitleLanguageClaim()
  const route = useRoute()
  // (a page that is shown for another path, as the provider page is for each provider, says it for the path it is at)
  let said: TitleLanguageClaim | null = null
  watchEffect(() => {
    const tag = language()
    said = tag ? { path: route.path, language: tag } : null
    claim.value = said
  })
  // only the page's own word is taken back: where the same path is shown again (the new page is set up before the old one goes), the new page's stays
  onBeforeUnmount(() => {
    if (toRaw(claim.value) === said)
      claim.value = null
  })
}
