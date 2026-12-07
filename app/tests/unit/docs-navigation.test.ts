import { describe, expect, it } from 'vitest'
import { docsNavigation, REST_REFERENCE, SERVER_ROUTES, swaggerDeepLink } from '../../app/utils/docs-navigation'

// The navigation of the documentation (GH-3419): the home first, the pages of the toctrees after it, Swagger UI not in it.

const TREE = [{
  title: 'Overview',
  path: '/docs',
  children: [
    { title: 'Quickstart', path: '/docs/usage/quickstart' },
    { title: 'Usage', path: '/docs/usage', children: [{ title: 'REST API', path: '/docs/usage/restapi' }] },
    { title: 'Data', path: '/docs/data', children: [] },
  ],
}]

describe('the navigation of the documentation', () => {
  it('begins with the home, named by the page', () => {
    expect(docsNavigation(TREE)[0]).toEqual({ title: 'Overview', path: '/docs' })
  })

  it('lists the pages and the folders of the toctrees after it, in their order, with what is below them', () => {
    const nodes = docsNavigation(TREE)
    expect(nodes.map(node => node.path)).toEqual(['/docs', '/docs/usage/quickstart', '/docs/usage', '/docs/data'])
    expect(nodes[2]).toBe(TREE[0]!.children[1])
  })

  it('does not list Swagger UI, which is a page of the server', () => {
    expect(SERVER_ROUTES).toEqual([REST_REFERENCE])
    expect(REST_REFERENCE).toBe('/docs/rest-api/reference')
    const withReference = [{ ...TREE[0]!, children: [...TREE[0]!.children, { title: 'Reference', path: REST_REFERENCE }] }]
    expect(docsNavigation(withReference).map(node => node.path)).not.toContain(REST_REFERENCE)
  })

  it('has no home where the tree has no root of its own, and none with no tree', () => {
    expect(docsNavigation(TREE[0]!.children).map(node => node.path)).toEqual(['/docs/usage/quickstart', '/docs/usage', '/docs/data'])
    expect(docsNavigation(null)).toEqual([])
    expect(docsNavigation(undefined)).toEqual([])
  })
})

describe('an old link to Swagger UI at /docs', () => {
  it('is the reference with the same hash, for a hash that names an operation', () => {
    expect(swaggerDeepLink('/docs', '#/default/values_api_values_get')).toBe('/docs/rest-api/reference#/default/values_api_values_get')
    expect(swaggerDeepLink('/docs/', '#/')).toBe('/docs/rest-api/reference#/')
  })

  it('is none for an anchor of a page, or for another page', () => {
    for (const [path, hash] of [['/docs', ''], ['/docs', '#features'], ['/docs', '#'], ['/docs/usage/restapi', '#/default/values'], ['/docs/rest-api/reference', '#/default/values']] as const)
      expect(swaggerDeepLink(path, hash), `${path}${hash}`).toBeNull()
  })
})
