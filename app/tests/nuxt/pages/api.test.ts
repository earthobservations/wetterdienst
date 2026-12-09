import { mountSuspended, registerEndpoint } from '@nuxt/test-utils/runtime'
import { setResponseStatus } from 'h3'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { clearNuxtData } from '#app'
import ApiPage from '~/pages/api.vue'

// the page asks the backend whether it serves an MCP endpoint, through `$fetch` rather than the
// global one, so the endpoint is registered instead of the fetch being stubbed. Registered once:
// re-registering the same path in a later test does not replace the handler
let backend: { version: string, mcp_enabled: boolean, mcp_path?: string | null } = { version: '0.0.0', mcp_enabled: true }
// answers with a 502 as often as a test asks (the server's request failed)
let failures = 0
registerEndpoint('/api/version', (event) => {
  if (failures > 0) {
    failures--
    setResponseStatus(event, 502)
    return { type: 'urn:wetterdienst:problem:backend-unreachable', status: 502 }
  }
  return backend
})

describe('aPI Page', () => {
  beforeEach(() => {
    globalThis.fetch = vi.fn()
    // the answer about MCP is kept by the page's key for the page's payload: a test starts without the last one's
    clearNuxtData()
  })

  it('renders the page', async () => {
    vi.mocked(globalThis.fetch).mockResolvedValue(
      new Response(JSON.stringify({}), { status: 200 }),
    )

    const wrapper = await mountSuspended(ApiPage)
    expect(wrapper.exists()).toBe(true)
  })

  it('displays API endpoints', async () => {
    vi.mocked(globalThis.fetch).mockResolvedValue(
      new Response(JSON.stringify({}), { status: 200 }),
    )

    const wrapper = await mountSuspended(ApiPage)
    const text = wrapper.text()

    expect(text).toContain('REST API')
    expect(text).toContain('Endpoints')
  })

  it('lists all API endpoints', async () => {
    vi.mocked(globalThis.fetch).mockResolvedValue(
      new Response(JSON.stringify({}), { status: 200 }),
    )

    const wrapper = await mountSuspended(ApiPage)
    const text = wrapper.text()

    expect(text).toContain('coverage')
    expect(text).toContain('stations')
    expect(text).toContain('values')
    expect(text).toContain('interpolate')
    expect(text).toContain('summarize')
  })

  it('displays API examples', async () => {
    vi.mocked(globalThis.fetch).mockResolvedValue(
      new Response(JSON.stringify({}), { status: 200 }),
    )

    const wrapper = await mountSuspended(ApiPage)
    const text = wrapper.text()

    expect(text).toContain('Examples')
  })

  it('advertises the MCP endpoint on this origin when the backend serves one', async () => {
    backend = { version: '0.0.0', mcp_enabled: true, mcp_path: '/mcp/v1' }

    const wrapper = await mountSuspended(ApiPage)
    const text = wrapper.text()

    expect(text).toContain('MCP endpoint')
    // the whole point is that the URL follows the origin the page is served from rather than being
    // hard-coded to the hosted instance, so assert the origin this test runs under -- `/mcp/v1` alone
    // would pass on a hard-coded wetterdienst.eobs.org too
    expect(text).toContain(`${window.location.origin}/mcp/v1`)
    // and the config snippet a user pastes carries that same URL
    expect(text).toContain('mcpServers')
    expect(text).toContain(`"url": "${window.location.origin}/mcp/v1"`)
    // its documentation is the page of the app (GH-3419), at the heading the page has
    const docs = wrapper.find('a[href="/docs/usage/restapi#mcp-endpoint"]')
    expect(docs.exists()).toBe(true)
    expect(docs.attributes('target')).toBeUndefined()
    expect(wrapper.html()).not.toContain('readthedocs')
  })

  it('points an older backend, which reports no versioned path, at /mcp', async () => {
    // the backends before /mcp/v1 serve the endpoint at /mcp alone, and the app is the thing a user
    // reads the URL from
    backend = { version: '0.0.0', mcp_enabled: true }

    const wrapper = await mountSuspended(ApiPage)
    const text = wrapper.text()

    expect(text).toContain(`"url": "${window.location.origin}/mcp"`)
    expect(text).not.toContain('/mcp/v1')
  })

  // GH-4668: the page is drawn by the server, whose answer is the payload; where it was none the browser asks once the page is its own
  it('asks the backend again after the page is mounted where the first answer was a failure', async () => {
    backend = { version: '0.0.0', mcp_enabled: true, mcp_path: '/mcp/v1' }
    failures = 1

    const wrapper = await mountSuspended(ApiPage)

    await vi.waitFor(() => expect(wrapper.text()).toContain('MCP endpoint'))
    expect(failures).toBe(0)
  })

  it('says nothing about MCP when the backend has no such endpoint', async () => {
    // an instance installed without the [mcp] extra has no /mcp route, so a paste-ready client
    // config would send every user to a 404
    backend = { version: '0.0.0', mcp_enabled: false }

    const wrapper = await mountSuspended(ApiPage)
    const text = wrapper.text()

    expect(text).toContain('Endpoints')
    expect(text).not.toContain('MCP endpoint')
    expect(text).not.toContain('mcpServers')
  })
})
