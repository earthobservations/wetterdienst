// What the app's tools can do with one provider (GH-4878): the links at the top of its page. Pure: the provider is handed to it.
//
// The Explorer takes any network it can read, so its link is derived from the list of the backend. Each other tool reads networks of its
// own, written here once; `tests/ui/test_app_provider_tools.py` holds them to the backend's registry, and
// `tests/unit/provider-tools.test.ts` those of the forecast and the stripes to the constants these tools ask with (the radar, the
// warnings and the heavy rainfall ask routes of their own, which name no network).

import type { NetworkKind, Provider, ProviderNetwork } from '#shared/types/api'
import { EXPLORER_KINDS, explorerAddress } from './docs-links'

export type ProviderToolKey = 'forecast' | 'radar' | 'warnings' | 'measurements' | 'kostra' | 'stripes'

export interface ProviderTool {
  key: ProviderToolKey
  to: string
  /** The network, where the provider has more than one link of this tool and they must be told apart */
  network?: string
  /** With `network`: the i18n key of what that network holds, in words; a network without one is named by its code */
  label?: string
}

/**
 * What an observation network holds, for a provider that has several and none named `observation`: the link says this instead of the
 * network's code. `tests/ui/test_app_provider_tools.py` holds that each such network of the registry is named here.
 */
export const NETWORK_LABELS: Readonly<Record<string, string>> = {
  hydrology: 'home.kindHydrologyTitle',
  meteorology: 'settings.unitsWeather',
}

/** The tools that read one network of one provider, each with the address that opens it on that network */
export const TOOL_NETWORKS: readonly { key: ProviderToolKey, provider: string, network: string, to: string }[] = [
  { key: 'forecast', provider: 'dwd', network: 'mosmix', to: '/meteogram' },
  { key: 'radar', provider: 'dwd', network: 'radar', to: '/radar' },
  { key: 'warnings', provider: 'dwd', network: 'alerts', to: '/map?warnings=1' },
  // KOSTRA-DWD is DWD's but no network of the registry, so it is shown wherever DWD's main network is
  { key: 'kostra', provider: 'dwd', network: 'observation', to: '/kostra' },
  { key: 'stripes', provider: 'dwd', network: 'observation', to: '/stripes' },
  { key: 'stripes', provider: 'noaa', network: 'ghcn', to: '/stripes?provider=noaa&network=ghcn' },
]

/** The order of the row */
const ORDER: readonly ProviderToolKey[] = ['forecast', 'radar', 'warnings', 'measurements', 'kostra', 'stripes']

// The Explorer offers a network that needs a key only where the server has it, and clears one it was sent to without a word (GH-4647)
function readable(network: ProviderNetwork): boolean {
  return !network.auth || network.configured
}

export function explorerOffers(network: ProviderNetwork): boolean {
  return EXPLORER_KINDS.includes(network.kind) && readable(network)
}

// "Measurements" are observations: the network named `observation`, which is a provider's main one, or else each observation network
// (IMGW's hydrology and meteorology). The other networks keep their own buttons in the list further down the page.
function measurementNetworks(provider: Provider): ProviderNetwork[] {
  const kind: NetworkKind = 'observation'
  const offered = provider.networks.filter(network => network.kind === kind && explorerOffers(network))
  const main = offered.filter(network => network.network === kind)
  return main.length ? main : offered
}

export function providerTools(provider: Provider): ProviderTool[] {
  const own = TOOL_NETWORKS
    .filter(tool => tool.provider === provider.provider && provider.networks.some(network => network.network === tool.network && readable(network)))
    .map(({ key, to }): ProviderTool => ({ key, to }))
  const measured = measurementNetworks(provider)
  const measurements = measured.map((network): ProviderTool => ({
    key: 'measurements',
    to: explorerAddress(provider.provider, network.network),
    ...(measured.length > 1 ? { network: network.network, label: NETWORK_LABELS[network.network] } : {}),
  }))
  return [...own, ...measurements].sort((a, b) => ORDER.indexOf(a.key) - ORDER.indexOf(b.key))
}
