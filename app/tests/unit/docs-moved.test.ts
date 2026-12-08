import { describe, expect, it } from 'vitest'
import { docsMovedAddress, MOVED_PAGES } from '../../shared/utils/docs-moved'

// A page of the documentation that was divided among others (GH-4672): where its address and each of its anchors lead. Pure; `docs-cutover.test.ts`
// holds the table to the headings of the real pages.

describe('the address of a page that was divided', () => {
  it('is the page that stands for it, with the anchor kept where it names none the table has', () => {
    expect(docsMovedAddress('/docs/usage/app', '')).toBe('/docs/web-app')
    expect(docsMovedAddress('/docs/usage/app/', '')).toBe('/docs/web-app')
    expect(docsMovedAddress('/docs/usage/app', '#what-is-in-it')).toBe('/docs/web-app#what-is-in-it')
    expect(docsMovedAddress('/docs/usage/app', '#nowhere')).toBe('/docs/web-app#nowhere')
  })

  it('is the heading in its page for an anchor of the old page, from the old address and from where the server sent it', () => {
    for (const path of ['/docs/usage/app', '/docs/web-app']) {
      expect(docsMovedAddress(path, '#rate-limit')).toBe('/docs/web-app/run-your-own#rate-limit')
      expect(docsMovedAddress(path, '#other-origins-cors')).toBe('/docs/web-app/run-your-own#other-origins-cors')
      expect(docsMovedAddress(path, '#weather-warnings')).toBe('/docs/web-app/map#weather-warnings')
      expect(docsMovedAddress(path, '#large-selections')).toBe('/docs/web-app/explorer#large-selections')
      expect(docsMovedAddress(path, '#the-forecast-as-an-image')).toBe('/docs/web-app/embedding#the-forecast-as-an-image')
      expect(docsMovedAddress(path, '#run-your-own')).toBe('/docs/web-app/run-your-own')
    }
  })

  it('reads an anchor that is written percent-encoded, and leaves one that is malformed on the overview', () => {
    expect(docsMovedAddress('/docs/usage/app', '#rate%2Dlimit')).toBe('/docs/web-app/run-your-own#rate-limit')
    expect(docsMovedAddress('/docs/usage/app', '#%E0%A4%A')).toBe('/docs/web-app')
    expect(docsMovedAddress('/docs/web-app', '#%E0%A4%A')).toBeNull()
  })

  it('is none for the overview without an anchor of the old page, and for every other page', () => {
    expect(docsMovedAddress('/docs/web-app', '')).toBeNull()
    expect(docsMovedAddress('/docs/web-app', '#what-is-in-it')).toBeNull()
    expect(docsMovedAddress('/docs/web-app/run-your-own', '#rate-limit')).toBeNull()
    expect(docsMovedAddress('/docs/usage/restapi', '#rate-limit')).toBeNull()
    expect(docsMovedAddress('/docs', '')).toBeNull()
  })

  it('takes no name of Object.prototype for an anchor of the old page', () => {
    for (const id of ['__proto__', 'constructor', 'toString', 'hasOwnProperty'])
      expect(docsMovedAddress('/docs/web-app', `#${id}`), id).toBeNull()
    expect(docsMovedAddress('/docs/usage/app', '#__proto__')).toBe('/docs/web-app#__proto__')
  })

  it('never leads out of the documentation', () => {
    for (const moved of MOVED_PAGES) {
      expect(moved.from.startsWith('/docs/')).toBe(true)
      expect(moved.to.startsWith('/docs/')).toBe(true)
      for (const target of Object.values(moved.anchors))
        expect(target, target).toMatch(/^\/docs\/[\w-]+(?:\/[\w-]+)*(?:#[\w-]+)?$/)
    }
  })
})
