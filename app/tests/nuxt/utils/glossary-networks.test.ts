import { describe, expect, it } from 'vitest'
import { explorerParameterAddress } from '~/utils/docs-links'
import { parameterNetworks, shownAtFirst } from '~/utils/glossary-networks'
import { providers } from '../fixtures/providers'

const all = providers()
const networks = all.flatMap(provider => provider.networks.map(network => ({ provider: provider.provider, network: network.network, resolutions: ['daily'] })))

describe('the networks of a parameter (GH-4875)', () => {
  it('orders them by the country\'s name in the reader\'s language, several countries last', () => {
    for (const language of ['en', 'de']) {
      const countries = parameterNetworks(networks, all, language).map(network => network.country)
      const named = countries.filter(Boolean)
      expect(named).toEqual([...named].sort(new Intl.Collator(language).compare))
      expect(countries.slice(named.length).every(country => !country)).toBe(true)
    }
    expect(parameterNetworks(networks, all, 'de')[0]!.country).toBe('Deutschland')
  })

  it('leaves out a network the list of providers does not have', () => {
    expect(parameterNetworks([{ provider: 'dwd', network: 'nowhere', resolutions: ['daily'] }, { provider: 'none', network: 'x', resolutions: [] }], all, 'en')).toEqual([])
  })

  it('shows five at first, and all of six', () => {
    expect([0, 3, 6, 7, 40].map(shownAtFirst)).toEqual([0, 3, 6, 5, 5])
  })

  it('links into the Explorer with the parameter and the resolution chosen, and no dataset', () => {
    expect(explorerParameterAddress('dwd', 'observation', '10_minutes', 'snow_depth')).toBe('/explorer?provider=dwd&network=observation&resolution=10_minutes&parameters=snow_depth')
  })
})
