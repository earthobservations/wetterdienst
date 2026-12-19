import type { ProviderNetwork, ProviderNetworkCoverageResponse, ProvidersResponse } from '../../shared/types/api'
import { expect, test } from '@playwright/test'

const BACKEND_URL = process.env.BACKEND_URL || 'http://localhost:7890'

test.describe('API Providers Endpoint', () => {
  test('should fetch the providers and their networks', async ({ request }) => {
    const response = await request.get(`${BACKEND_URL}/api/providers`)
    expect(response.ok()).toBeTruthy()

    const data = await response.json() as ProvidersResponse
    expect(Array.isArray(data.providers)).toBeTruthy()
    expect(data.providers.length).toBeGreaterThan(0)
  })

  test('should include DWD provider', async ({ request }) => {
    const response = await request.get(`${BACKEND_URL}/api/providers?provider=dwd`)
    const data = await response.json() as ProvidersResponse

    expect(data.providers).toHaveLength(1)
    const dwd = data.providers[0]!
    expect(dwd.provider).toBe('dwd')
    expect(dwd.name_short).toBe('DWD')
    expect(dwd.country).toBe('Germany')
    const networks = Object.fromEntries(dwd.networks.map(network => [network.network, network]))
    expect(Object.keys(networks)).toContain('observation')
    for (const info of Object.values(networks) as ProviderNetwork[]) {
      expect(typeof info.auth).toBe('boolean')
      expect(typeof info.configured).toBe('boolean')
      // whether a provider accepts the credentials is `/api/auth`'s to tell, not the list's (GH-2641)
      expect(info).not.toHaveProperty('valid')
      // what a network offers is the coverage of that network, not the list's (GH-3996)
      expect(info).not.toHaveProperty('resolutions')
      expect(info.url).toMatch(/^https:\/\//)
    }
    // `radar` and `alerts` are standalone networks, every other one has stations and values
    expect(networks.radar!.kind).toBe('radar')
    expect(networks.alerts!.kind).toBe('alerts')
    expect(networks.observation!.kind).toBe('observation')
  })
})

test.describe('API Coverage Endpoint', () => {
  test('should fetch provider-network coverage', async ({ request }) => {
    const response = await request.get(`${BACKEND_URL}/api/coverage?provider=dwd&network=observation`)
    expect(response.ok()).toBeTruthy()

    // the envelope of every data answer: a `metadata` block, and the resolutions beside it (GH-4890)
    const answer = await response.json() as { metadata: unknown, resolutions: ProviderNetworkCoverageResponse }
    expect(Object.keys(answer)).toEqual(['metadata', 'resolutions'])
    expect(typeof answer.resolutions).toBe('object')
    expect(Object.keys(answer.resolutions)).toContain('daily')
  })

  test('should say what to call instead where the network is not given', async ({ request }) => {
    const response = await request.get(`${BACKEND_URL}/api/coverage`)
    expect(response.status()).toBe(400)

    const problem = await response.json() as { detail: string }
    expect(problem.detail).toContain('/api/providers')
  })
})

test.describe('API Stations Endpoint', () => {
  test('should fetch stations with parameters', async ({ request }) => {
    const response = await request.get(
      `${BACKEND_URL}/api/stations?provider=dwd&network=observation&parameters=daily/kl&all=true`,
    )
    expect(response.ok()).toBeTruthy()

    const data = await response.json()
    expect(data).toHaveProperty('stations')
    expect(Array.isArray(data.stations)).toBeTruthy()
  })

  test('stations should have required fields', async ({ request }) => {
    const response = await request.get(
      `${BACKEND_URL}/api/stations?provider=dwd&network=observation&parameters=daily/kl&all=true`,
    )
    const data = await response.json()

    if (data.stations.length > 0) {
      const station = data.stations[0]
      expect(station).toHaveProperty('station_id')
      expect(station).toHaveProperty('name')
      expect(station).toHaveProperty('latitude')
      expect(station).toHaveProperty('longitude')
    }
  })
})

test.describe('API Values Endpoint', () => {
  test('should fetch values for a station', async ({ request }) => {
    const response = await request.get(
      `${BACKEND_URL}/api/values?provider=dwd&network=observation&parameters=daily/kl/temperature_air_mean_2m&stations=00001`,
    )

    // May return 404 if station doesn't exist, or 200 with data
    expect([200, 400, 404]).toContain(response.status())

    if (response.status() === 200) {
      const data = await response.json()
      expect(data).toHaveProperty('values')
      expect(Array.isArray(data.values)).toBeTruthy()
    }
  })

  test('should return proper error for missing parameters', async ({ request }) => {
    const response = await request.get(`${BACKEND_URL}/api/values`)

    // Should fail validation
    expect([400, 422]).toContain(response.status())
  })
})
