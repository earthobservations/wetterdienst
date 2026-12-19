/**
 * The way from a place that is full to where the list is managed (GH-4793): a request that the panel of the saved places open. Where the page has the
 * list (the dropdown with its panel, in "Ask the weather", the Forecast and the Stripes: `hosts`) the panel opens in place; where it has none (the Map, Heavy
 * rainfall) the request is kept and the home page, which has it, is opened, and its panel takes the request when it starts. The request is one flag that the
 * panel resets as it takes it, so no address and no storage holds it.
 */
export function useSavedPlacesManager() {
  /** Set by whoever asks, reset by the panel that opens */
  const requested = useState<boolean>('saved-places-manage-requested', () => false)
  /** How many lists of saved places are in the page now */
  const hosts = useState<number>('saved-places-hosts', () => 0)
  const localePath = useAppLocalePath()

  async function request() {
    requested.value = true
    if (hosts.value === 0)
      await navigateTo(localePath('/'))
  }

  return { requested, hosts, request }
}
