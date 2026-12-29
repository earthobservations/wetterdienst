import type { GlossaryNetwork, Provider, ProviderNetwork } from '#shared/types/api'
import { countryName } from '#shared/utils/seo'

/** How many networks of a parameter are listed before the reader asks for the rest */
export const SHORT_LIST = 5

/** A network that has a parameter (`GET /api/glossary?parameter=`), with what `GET /api/providers` says of it */
export interface ParameterNetwork extends GlossaryNetwork {
  /** The provider's short name */
  name: string
  /** The country of the provider in the reader's language; '' for one of several countries */
  country: string
  about: ProviderNetwork
}

/**
 * The networks of a parameter in the order a reader looks for one: by the country's name, then the provider's, then the network's
 * code, each as the reader's language sorts them; a provider of several countries comes last. A network the list of providers does
 * not have is left out: nothing could be said of it, and the Explorer would not offer it.
 */
export function parameterNetworks(networks: readonly GlossaryNetwork[], providers: readonly Provider[], language: string): ParameterNetwork[] {
  const collator = new Intl.Collator(language === 'lb' ? 'de' : language)
  const found = networks.flatMap((entry) => {
    const provider = providers.find(candidate => candidate.provider === entry.provider)
    const about = provider?.networks.find(candidate => candidate.network === entry.network)
    return provider && about ? [{ ...entry, name: provider.name_short, country: countryName(provider, language), about }] : []
  })
  return found.sort((a, b) => Number(!a.country) - Number(!b.country)
    || collator.compare(a.country, b.country)
    || collator.compare(a.name, b.name)
    || collator.compare(a.network, b.network))
}

/** The number of networks shown before "show all": a list that is only one longer is shown whole */
export function shownAtFirst(total: number): number {
  return total > SHORT_LIST + 1 ? SHORT_LIST : total
}
