// The river networks the backend removed in 0.212.0 (GH-5282): wetterdienst reads weather and climate data. A link or an address that still names one is
// told that in words, with the way to the documentation's passage on river data. A backend before 0.212.0 still lists them, so this is asked only about a
// network the list of the backend does not have.

/** The providers that had one network, a river network, and went with it */
const REMOVED_PROVIDERS: ReadonlySet<string> = new Set(['wsv', 'ea', 'eaufrance'])

/** The river network of a provider that stays */
const REMOVED_NETWORKS: ReadonlySet<string> = new Set(['imgw/hydrology'])

/**
 * Whether an address names a provider or a network that was removed.
 *
 * @param provider The provider's id, as the address writes it
 * @param network The network's name, where the address names one
 */
export function isRemovedNetwork(provider: string | undefined, network?: string): boolean {
  return !!provider && (REMOVED_PROVIDERS.has(provider) || REMOVED_NETWORKS.has(`${provider}/${network}`))
}
