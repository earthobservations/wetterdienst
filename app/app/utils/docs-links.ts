// Where the documentation and the app point at each other (GH-3419). Pure: the providers are handed to it.

import type { NetworkKind, Provider } from '#shared/types/api'

/** The networks that have stations and values, which the explorer can be opened on */
export const EXPLORER_KINDS: readonly NetworkKind[] = ['observation', 'forecast', 'derived']

/** The explorer on a provider and a network, as its own address carries them */
export function explorerAddress(provider: string, network: string): string {
  return `/explorer?provider=${encodeURIComponent(provider)}&network=${encodeURIComponent(network)}`
}

/**
 * The explorer on one parameter of a network at a resolution. No dataset: the explorer takes the one dataset of the resolution that
 * has the parameter, and asks the reader where several do (`ParameterSelection`)
 */
export function explorerParameterAddress(provider: string, network: string, resolution: string, parameter: string): string {
  return `${explorerAddress(provider, network)}&resolution=${encodeURIComponent(resolution)}&parameters=${encodeURIComponent(parameter)}`
}

/** The pages of `docs/data/provider/<provider>/<network>`: the page of one network, which is what the explorer is opened on */
const NETWORK_PAGE = /^\/docs\/data\/provider\/([^/]+)\/([^/]+)$/

/** Whether the path is a page of a network (the providers are worth asking for only on these) */
export function isNetworkPage(path: string): boolean {
  return NETWORK_PAGE.test(path.replace(/\/$/, ''))
}

/**
 * The explorer for the page of a network of the documentation, or null. Worked out from the path, and only for a provider and a
 * network that the app has in its list, that have stations and that the explorer offers (one that needs a key has it configured, as
 * its own selection requires): the page of a provider (a number of networks), of a resolution, of
 * a table or of a network the explorer cannot read (the radar, the warnings, the storm cells, KOSTRA) has none.
 */
export function explorerForDocsPath(path: string, providers: readonly Provider[] | undefined): string | null {
  const match = NETWORK_PAGE.exec(path.replace(/\/$/, ''))
  if (!match)
    return null
  const [, provider, network] = match as unknown as [string, string, string]
  const found = providers?.find(candidate => candidate.provider === provider)?.networks.find(candidate => candidate.network === network)
  return found && EXPLORER_KINDS.includes(found.kind) && (!found.auth || found.configured) ? explorerAddress(provider, network) : null
}

/** The page of the documentation for each page of the app that has one */
export const DOCS_PAGES = {
  // the Explorer's page of the Web app section (its tool pages are `/docs/web-app/<tool>`)
  explorer: '/docs/web-app/explorer',
  glossary: '/docs/data/parameters',
  providers: '/docs/data/provider',
} as const

/** The page of a provider in the documentation (every provider has one, `docs/data/provider/<provider>/index.md`) */
export function docsPageOfProvider(provider: string): string {
  return `${DOCS_PAGES.providers}/${encodeURIComponent(provider)}`
}
