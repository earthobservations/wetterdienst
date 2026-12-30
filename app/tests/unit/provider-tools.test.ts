import type { Provider, ProviderNetwork } from '#shared/types/api'
import { describe, expect, it } from 'vitest'
import { GHCN_NETWORK } from '../../app/utils/map-tool'
import { MOSMIX_METEOGRAM } from '../../app/utils/meteogram'
import { providerTools, TOOL_NETWORKS } from '../../app/utils/provider-tools'
import { DWD_NETWORK } from '../../app/utils/stripes-source'

function provider(id: string, networks: Array<[string, ProviderNetwork['kind'], { auth?: boolean, configured?: boolean }?]>): Provider {
  return {
    provider: id,
    networks: networks.map(([network, kind, extra]) => ({ network, kind, auth: false, configured: true, ...extra })),
  } as unknown as Provider
}

const links = (of: Provider) => providerTools(of).map(tool => [tool.key, tool.to])

describe('providerTools', () => {
  it('names for the forecast and the stripes the networks these tools ask', () => {
    const of = (key: string, id: string) => TOOL_NETWORKS.find(tool => tool.key === key && tool.provider === id)
    expect(of('forecast', 'dwd')).toMatchObject({ provider: MOSMIX_METEOGRAM.provider, network: MOSMIX_METEOGRAM.network })
    expect(of('stripes', 'dwd')).toMatchObject(DWD_NETWORK)
    expect(of('stripes', 'noaa')).toMatchObject(GHCN_NETWORK)
    expect(of('stripes', 'noaa')?.to).toBe(`/stripes?provider=${GHCN_NETWORK.provider}&network=${GHCN_NETWORK.network}`)
  })

  it('gives DWD every tool, in one order, with one link for its measurements', () => {
    const dwd = provider('dwd', [['observation', 'observation'], ['mosmix', 'forecast'], ['road', 'observation'], ['radar', 'radar'], ['alerts', 'alerts']])
    expect(links(dwd)).toEqual([
      ['forecast', '/meteogram'],
      ['radar', '/radar'],
      ['warnings', '/map?warnings=1'],
      ['measurements', '/explorer?provider=dwd&network=observation'],
      ['kostra', '/kostra'],
      ['stripes', '/stripes'],
    ])
  })

  it('leaves out a tool whose network the backend does not list', () => {
    expect(links(provider('dwd', [['mosmix', 'forecast']]))).toEqual([['forecast', '/meteogram']])
  })

  it('opens GHCN in the Explorer and the stripes', () => {
    expect(links(provider('noaa', [['ghcn', 'observation']]))).toEqual([
      ['measurements', '/explorer?provider=noaa&network=ghcn'],
      ['stripes', '/stripes?provider=noaa&network=ghcn'],
    ])
  })

  it('tells the observation networks apart, by what they hold or their code, where none is the main one', () => {
    // IMGW as a backend before 0.212.0 lists it
    const imgw = provider('imgw', [['hydrology', 'observation'], ['meteorology', 'observation']])
    expect(providerTools(imgw).map(tool => [tool.network, tool.label, tool.to])).toEqual([
      ['hydrology', undefined, '/explorer?provider=imgw&network=hydrology'],
      ['meteorology', 'settings.unitsWeather', '/explorer?provider=imgw&network=meteorology'],
    ])
  })

  it('links nothing the server has no credentials for', () => {
    expect(links(provider('knmi', [['observation', 'observation', { auth: true, configured: false }]]))).toEqual([])
    expect(links(provider('aemet', [['observation', 'observation', { auth: true, configured: true }]]))).toHaveLength(1)
  })

  it('has no link for a network that is not one of measurements or of a tool', () => {
    expect(links(provider('eumetnet', [['opera', 'radar']]))).toEqual([])
  })
})
