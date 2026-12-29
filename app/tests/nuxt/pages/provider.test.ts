import type { H3Event } from 'h3'
import { mountSuspended, registerEndpoint } from '@nuxt/test-utils/runtime'
import { getQuery, setResponseStatus } from 'h3'
import { afterEach, describe, expect, it, onTestFinished, vi } from 'vitest'
import { clearNuxtData, useNuxtApp } from '#app'
import ProviderPage from '~/pages/providers/[provider].vue'
import { dailyClimateSummaryCoverage } from '../fixtures/coverage'
import { networksAnswer, providersAnswer } from '../fixtures/providers'

const mounted: Array<{ unmount: () => void }> = []
let served: (event: H3Event) => unknown = providersAnswer
// registered once: re-registering the same path in a later test does not replace the handler
registerEndpoint('/api/providers', event => served(event))
// the coverage of a network, asked for where its list is opened
let coverageServed: (event: H3Event) => unknown = () => dailyClimateSummaryCoverage()
registerEndpoint('/api/coverage', event => coverageServed(event))

async function mountProvider(provider: string) {
  const wrapper = await mountSuspended(ProviderPage, { route: `/providers/${provider}` })
  mounted.push(wrapper)
  await vi.waitFor(() => expect((wrapper.vm as any).pending).toBe(false), { timeout: 5000 })
  return wrapper
}

function hrefs(wrapper: { findAll: (selector: string) => Array<{ attributes: (name: string) => string | undefined }> }) {
  return wrapper.findAll('a').map(a => a.attributes('href'))
}

afterEach(() => {
  mounted.splice(0).forEach(wrapper => wrapper.unmount())
  clearNuxtData()
  served = providersAnswer
  coverageServed = () => dailyClimateSummaryCoverage()
  Reflect.deleteProperty(navigator, 'clipboard')
})

describe('provider Page', () => {
  it('links to the page of the provider in the documentation, in the app', async () => {
    const wrapper = await mountProvider('dwd')
    const link = wrapper.find('[data-testid="docs-link"]')

    expect(link.attributes('href')).toBe('/docs/data/provider/dwd')
    expect(link.attributes('target')).toBeUndefined()
    expect(link.text()).toBe('This provider in the documentation')
  })

  // GH-5282
  it('says of a removed provider that it is no longer offered, and where river data is', async () => {
    const wrapper = await mountProvider('wsv')

    const notice = wrapper.find('[data-testid="removed-network"]')
    expect(notice.text()).toContain('wsv is no longer offered')
    expect(hrefs(wrapper)).toContain('/docs/data/overview#river-data')
  })

  // GH-4668: the page is drawn on the server, so what a crawler reads is in it: the coverage of every network that is a time series is asked for with the page,
  // by one request each, and the radar, the alerts and the thunderstorm cells, which have no resolutions, ask for none
  it('asks for the providers, and for the coverage of each network that is a time series, once', async () => {
    const asked: Array<{ path: string, query: Record<string, unknown> }> = []
    served = (event) => {
      asked.push({ path: 'providers', query: getQuery(event) })
      return providersAnswer()
    }
    coverageServed = (event) => {
      asked.push({ path: 'coverage', query: getQuery(event) })
      return dailyClimateSummaryCoverage()
    }
    const wrapper = await mountProvider('dwd')

    // the coverage of the observation, which shows its resolutions and datasets by the names the app gives them
    await vi.waitFor(() => expect(wrapper.text()).toContain('Climate summary'))
    expect(asked).toEqual([
      { path: 'providers', query: {} },
      { path: 'coverage', query: { provider: 'dwd', network: 'observation' } },
    ])
  })

  // GH-4870
  it('heads a page in the provider\'s own language with its own name, and names the country in that language', async () => {
    const i18n = useNuxtApp().$i18n
    await i18n.setLocale('de')
    onTestFinished(() => i18n.setLocale('en'))
    const wrapper = await mountProvider('dwd')
    await vi.waitFor(() => expect(wrapper.find('h1').text()).toBe('Deutscher Wetterdienst'), { timeout: 5000 })
    const header = wrapper.find('h1').element.closest('header')!.textContent!
    expect(header).toContain('German Weather Service')
    expect(header).toContain('Deutschland')
    expect(header).not.toMatch(/Germany/)
  })

  it('gives up on the coverage of a network that never comes, and tells it without the browser\'s words (GH-5079)', async () => {
    const deadline = new AbortController()
    const spy = vi.spyOn(AbortSignal, 'timeout').mockReturnValue(deadline.signal)
    onTestFinished(() => spy.mockRestore())
    coverageServed = () => new Promise(() => {})
    const wrapper = await mountSuspended(ProviderPage, { route: '/providers/dwd' })
    mounted.push(wrapper)
    await vi.waitFor(() => expect(wrapper.find('.network-coverage').exists()).toBe(true), { timeout: 5000 })
    deadline.abort(new DOMException('signal timed out', 'TimeoutError'))
    await vi.waitFor(() => expect(wrapper.find('.network-coverage').text()).toContain('Retry'), { timeout: 5000 })
    expect(wrapper.find('.network-coverage').text()).not.toContain('timed out')
  })

  it('names the provider, in English and in its own words, with its country', async () => {
    const wrapper = await mountProvider('dwd')
    const text = wrapper.text()

    expect(wrapper.find('h1').text()).toBe('German Weather Service')
    expect(text).toContain('Deutscher Wetterdienst')
    expect(text).toContain('Germany')
    expect(text).toContain('🇩🇪')
    // the id a request names it by
    expect(wrapper.find('code').text()).toBe('dwd')
  })

  it('links to the licence and gives the identifier, and the credit line to give', async () => {
    const wrapper = await mountProvider('dwd')

    const licence = wrapper.findAll('a').find(a => a.text() === 'Creative Commons Attribution 4.0 International')
    expect(licence?.attributes('href')).toBe('https://creativecommons.org/licenses/by/4.0/')
    expect(licence?.attributes('target')).toBe('_blank')
    expect(wrapper.text()).toContain('CC-BY-4.0')
    expect(wrapper.text()).toContain('Source: Deutscher Wetterdienst')
  })

  it('says so when the provider states no licence and no credit line', async () => {
    const wrapper = await mountProvider('aemet')
    const text = wrapper.text()

    expect(text).toContain('No licence stated')
    expect(text).toContain('The provider states no credit line.')
    expect(text).not.toContain('Copy')
  })

  it('copies the credit line', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined)
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true })
    const wrapper = await mountProvider('dwd')

    const copy = wrapper.findAll('button').find(button => button.text() === 'Copy')!
    await copy.trigger('click')

    await vi.waitFor(() => expect(writeText).toHaveBeenCalledWith('Source: Deutscher Wetterdienst'))
    await vi.waitFor(() => expect(wrapper.text()).toContain('Copied'))
  })

  it('lists the networks with their kind, source and what they offer', async () => {
    const wrapper = await mountProvider('dwd')
    const networks = wrapper.findAll('li').filter(li => li.find('h3').exists())
    const observation = networks.find(li => li.find('h3').text() === 'observation')!
    const text = observation.text()

    expect(text).toContain('Measurements')
    expect(text).toContain('© Deutscher Wetterdienst (DWD), Climate Data Center (CDC)')
    expect(text).toContain('Parameters: 12')
    const source = observation.findAll('a').find(a => a.text() === 'Source')
    expect(source?.attributes('href')).toBe('https://opendata.dwd.de/climate_environment/CDC/')
  })

  it('lists the resolutions and datasets of a network, with the number of parameters of each and the parameters themselves, in the page', async () => {
    const wrapper = await mountProvider('dwd')

    await vi.waitFor(() => expect(wrapper.text()).toContain('Climate summary'))
    const observation = wrapper.findAll('li').find(li => li.find('h3').exists() && li.find('h3').text() === 'observation')!
    expect(observation.text()).toContain('Daily')
    expect(observation.text()).toContain('Climate summary')
    expect(observation.text()).toContain('(1)')
    // the parameters are under the dataset, in a list that is open for a network this small, with the backend's description of each
    const dataset = observation.get('details')
    expect(dataset.attributes('open')).toBeDefined()
    expect(dataset.text()).toContain('Daily maximum of temperature at 2 m height.')
    // and the network in a sentence, from what it offers
    expect(observation.text()).toContain('Parameters: 1, datasets: 1, resolutions: Daily')
  })

  it('has the REST API\'s answers for the network as links, once its coverage is known', async () => {
    const wrapper = await mountProvider('dwd')
    await vi.waitFor(() => expect(wrapper.text()).toContain('Climate summary'))

    expect(hrefs(wrapper)).toContain('/api/coverage?provider=dwd&network=observation')
    expect(hrefs(wrapper)).toContain('/api/stations?provider=dwd&network=observation&parameters=daily/climate_summary&all=true')
  })

  it('says in a sentence of its own what the provider is, with its networks and parameters, and how to use the data', async () => {
    const wrapper = await mountProvider('dwd')
    const summary = wrapper.get('[data-testid="provider-summary"]').text()

    expect(summary).toContain('German Weather Service (Germany) is one of the weather services whose data Wetterdienst reads')
    expect(summary).toContain('Networks: 2, parameters: 12')
    expect(wrapper.text()).toContain('Use the data')
    expect(wrapper.text()).toContain('provider=dwd')
  })

  it('tells why the datasets of a network are missing, with a way to ask again, and the rest of the page stays', async () => {
    let asked = 0
    coverageServed = (event) => {
      asked++
      // a 404 is not asked again by itself, as a 502 is
      if (asked === 1) {
        setResponseStatus(event, 404)
        return { type: 'urn:wetterdienst:problem:unknown-network', title: 'Not Found', status: 404, detail: 'Coverage is not available for this network.' }
      }
      return dailyClimateSummaryCoverage()
    }
    const wrapper = await mountProvider('dwd')

    await vi.waitFor(() => expect(wrapper.text()).toContain('Coverage is not available for this network.'))
    expect(wrapper.find('h1').text()).toBe('German Weather Service')
    await wrapper.findAll('button').find(button => button.text() === 'Retry')!.trigger('click')

    await vi.waitFor(() => expect(wrapper.text()).toContain('Climate summary'))
    expect(asked).toBe(2)
  })

  it('says a network without resolutions is no time series, and does not offer to explore it', async () => {
    const wrapper = await mountProvider('dwd')
    const radar = wrapper.findAll('li').find(li => li.find('h3').exists() && li.find('h3').text() === 'radar')!

    expect(radar.text()).toContain('Radar')
    expect(radar.text()).toContain('Not a time series: nothing to list here.')
    expect(radar.findAll('a').map(a => a.attributes('href'))).not.toContain('/explorer?provider=dwd&network=radar')
  })

  it('opens the explorer on the provider and network, and the station history only for DWD observation', async () => {
    const dwd = await mountProvider('dwd')
    const links = hrefs(dwd)
    expect(links).toContain('/explorer?provider=dwd&network=observation')
    expect(links.filter(href => href === '/history')).toHaveLength(1)

    const aemet = await mountProvider('aemet')
    expect(hrefs(aemet)).toContain('/explorer?provider=aemet&network=observation')
    expect(hrefs(aemet)).not.toContain('/history')
  })

  // GH-4647: the explorer's selection clears a network whose credentials the server lacks, so the page does not lead there
  describe('the explorer for a network that needs credentials', () => {
    const NOTE = 'Needs credentials that this server does not have, so the explorer is not offered.'
    const network = (wrapper: Awaited<ReturnType<typeof mountProvider>>, name: string) =>
      wrapper.findAll('li').find(li => li.find('h3').exists() && li.find('h3').text() === name)!

    it('opens the explorer on a network whose credentials the server has', async () => {
      served = () => networksAnswer({ keyed: { observation: { auth: true, configured: true } } })
      const wrapper = await mountProvider('keyed')

      expect(hrefs(wrapper)).toContain('/explorer?provider=keyed&network=observation')
      expect(wrapper.text()).toContain('Credentials required')
      expect(wrapper.text()).not.toContain(NOTE)
      expect(wrapper.find('[data-testid="network-needs-credentials"]').exists()).toBe(false)
    })

    it('says so, and does not link to the explorer, for a network whose credentials the server lacks', async () => {
      served = () => networksAnswer({ keyed: { observation: { auth: true, configured: false }, open: { auth: false, configured: true } } })
      const wrapper = await mountProvider('keyed')
      const keyed = network(wrapper, 'observation')

      expect(keyed.find('[data-testid="network-needs-credentials"]').text()).toBe(NOTE)
      expect(keyed.text()).toContain('Credentials required')
      expect(keyed.findAll('a').map(a => a.attributes('href'))).not.toContain('/explorer?provider=keyed&network=observation')
      expect(keyed.text()).not.toContain('Open in the explorer')
      // the datasets it has stay readable (its coverage is in the page), and the other network of the provider is untouched by it
      expect(keyed.find('.network-coverage').exists()).toBe(true)
      expect(network(wrapper, 'open').find('[data-testid="network-needs-credentials"]').exists()).toBe(false)
      expect(hrefs(wrapper)).toContain('/explorer?provider=keyed&network=open')
    })

    it('opens the explorer on a network that needs none, and has nothing to say about credentials', async () => {
      const wrapper = await mountProvider('dwd')

      expect(hrefs(wrapper)).toContain('/explorer?provider=dwd&network=observation')
      expect(wrapper.text()).not.toContain(NOTE)
      expect(wrapper.text()).not.toContain('Credentials required')
    })

    it('has nothing to say about credentials for a network that is no time series', async () => {
      served = () => networksAnswer({ keyed: { radar: { kind: 'radar', auth: true, configured: false } } })
      const wrapper = await mountProvider('keyed')

      expect(wrapper.find('[data-testid="network-needs-credentials"]').exists()).toBe(false)
      expect(wrapper.text()).toContain('Not a time series: nothing to list here.')
    })
  })

  it('marks a network that needs credentials, and one that needs a date', async () => {
    const wrapper = await mountProvider('aemet')

    expect(wrapper.text()).toContain('Credentials required')
    expect(wrapper.text()).toContain('Date required')
    expect((await mountProvider('dwd')).text()).not.toContain('Credentials required')
  })

  it('writes a provider of several countries as that, not as a country', async () => {
    const wrapper = await mountProvider('eumetnet')

    expect(wrapper.text()).toContain('Several countries')
    expect(wrapper.text()).toContain('🌐')
    expect(wrapper.text()).not.toContain('Europe')
  })

  it('says so for a provider there is none of, and leads back to the list', async () => {
    const wrapper = await mountProvider('nowhere')

    expect(wrapper.text()).toContain('There is no provider called “nowhere”.')
    expect(hrefs(wrapper)).toContain('/providers')
  })

  it('tells why the page is missing, with a way to ask again', async () => {
    served = (event) => {
      setResponseStatus(event, 502)
      return { type: 'urn:wetterdienst:problem:backend-unreachable', title: 'Bad Gateway', status: 502, detail: 'The backend could not be reached.' }
    }
    const wrapper = await mountProvider('dwd')

    expect(wrapper.text()).toContain('Request failed')
    expect(wrapper.text()).toContain('The backend could not be reached.')
    expect(wrapper.text()).not.toContain('There is no provider')
  })

  // the title is the provider's English name once the provider is known, and the route announcer reads it in English (GH-4729); until then, and for an id that is no
  // provider, it is the catalogue's, in the pick's language, which the path alone tells. The page says it for its path, and takes it back when it goes.
  describe('the language of its title', () => {
    it('is English once the provider is known, for the path of the page', async () => {
      const wrapper = await mountProvider('dwd')

      expect(useTitleLanguageClaim().value).toEqual({ path: '/providers/dwd', language: 'en' })
      wrapper.unmount()
      mounted.splice(mounted.indexOf(wrapper), 1)
      expect(useTitleLanguageClaim().value).toBeNull()
    })

    it('is not said for an id that is no provider', async () => {
      await mountProvider('nowhere')

      expect(useTitleLanguageClaim().value).toBeNull()
    })

    it('is not said where the list could not be read', async () => {
      served = (event) => {
        setResponseStatus(event, 502)
        return { type: 'urn:wetterdienst:problem:backend-unreachable', title: 'Bad Gateway', status: 502, detail: 'The backend could not be reached.' }
      }
      await mountProvider('dwd')

      expect(useTitleLanguageClaim().value).toBeNull()
    })
  })

  // the head the script leaves for a crawler that runs it (GH-4119); the server writes the same into the shell
  // (tests/unit/seo-providers.test.ts), and app/app.vue's tags for the path are overridden by these, once each
  describe('head', () => {
    const SITE = 'https://wetterdienst.eobs.org'
    const metaContent = (selector: string) => [...document.head.querySelectorAll<HTMLMetaElement>(selector)].map(element => element.content)
    const canonical = () => [...document.head.querySelectorAll('link[rel="canonical"]')].map(element => element.getAttribute('href'))
    const DESCRIPTION = 'German Weather Service (Germany) on Wetterdienst: measurements and radar, with licence and credit line. Open it in the Explorer or via the REST API.'

    it('names the provider, describes it and gives it a canonical link of its own, once the provider is known', async () => {
      await useNuxtApp().$i18n.setLocale('en')
      await mountProvider('dwd')

      await vi.waitFor(() => expect(document.title).toBe('German Weather Service'))
      await vi.waitFor(() => expect(metaContent('meta[name="description"]')).toEqual([DESCRIPTION]))
      expect(canonical()).toEqual([`${SITE}/providers/dwd`])
      expect(metaContent('meta[property="og:title"]')).toEqual(['German Weather Service - Wetterdienst'])
      expect(metaContent('meta[property="og:description"]')).toEqual([DESCRIPTION])
      expect(metaContent('meta[property="og:url"]')).toEqual([`${SITE}/providers/dwd`])
      expect(metaContent('meta[name="twitter:title"]')).toEqual(['German Weather Service - Wetterdienst'])
      expect(metaContent('meta[name="twitter:description"]')).toEqual([DESCRIPTION])
    })

    it('says its sentence in the language of the visitor', async () => {
      await useNuxtApp().$i18n.setLocale('de')
      try {
        await mountProvider('dwd')

        await vi.waitFor(() => expect(metaContent('meta[name="description"]')).toEqual([
          'German Weather Service (Deutschland) bei Wetterdienst: Messwerte und Radar, mit Lizenz und Quellenangabe. Im Explorer oder über die REST-API öffnen.',
        ]))
      }
      finally {
        await useNuxtApp().$i18n.setLocale('en')
      }
    })

    it('gives an id that is no provider no canonical link', async () => {
      await mountProvider('nowhere')

      expect(canonical()).toEqual([])
      expect(metaContent('meta[property="og:url"]')).toEqual([])
    })
  })

  // GH-4878
  it('starts with links to the tools the provider\'s networks serve', async () => {
    const wrapper = await mountProvider('dwd')
    const row = wrapper.find('[data-testid="provider-tools"]')

    expect(row.find('h2').text()).toBe('What you can do here')
    expect(row.findAll('a').map(a => [a.text(), a.attributes('href')])).toEqual([
      ['Radar', '/radar'],
      ['Measurements', '/explorer?provider=dwd&network=observation'],
      ['Heavy rainfall', '/kostra'],
      ['Climate stripes', '/stripes'],
    ])
  })

  it('has no row of tools where none can show the provider\'s data', async () => {
    const wrapper = await mountProvider('eumetnet')

    expect(wrapper.find('h1').text()).toBe('EUMETNET')
    expect(wrapper.find('[data-testid="provider-tools"]').exists()).toBe(false)
  })

  // IMGW as a backend before 0.212.0 lists it: a network with no words for what it holds is named by its code
  it('names several measurement networks by what they hold, or by their code', async () => {
    served = () => networksAnswer({ imgw: { hydrology: {}, meteorology: {} } })
    const wrapper = await mountProvider('imgw')

    expect(wrapper.find('[data-testid="provider-tools"]').findAll('a').map(a => a.text())).toEqual(['Measurements · hydrology', 'Weather'])
  })
})
