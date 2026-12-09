import { describe, expect, it } from 'vitest'
import { ownImageSrc, withOwnImages } from '../../shared/utils/docs-own-images'

// The images of the app's own site in a page of the documentation are drawn from the origin the page is on (GH-4586). The page the browser runs is
// `tests/e2e/docs-home.spec.ts`.

const STRIPES = 'https://wetterdienst.eobs.org/stripes.svg?station=02290&start_year=1781'

describe('ownImageSrc', () => {
  it('makes an address of the own site a path of the origin the page is on, query and all', () => {
    expect(ownImageSrc(STRIPES)).toBe('/stripes.svg?station=02290&start_year=1781')
    expect(ownImageSrc('https://wetterdienst.eobs.org/warnings.svg')).toBe('/warnings.svg')
    expect(ownImageSrc('https://wetterdienst.eobs.org?x=1')).toBe('/?x=1')
  })

  it('leaves the address of another host, and a path, as it is', () => {
    expect(ownImageSrc('https://wetterdienst.eobs.org.example.net/stripes.svg')).toBe('https://wetterdienst.eobs.org.example.net/stripes.svg')
    expect(ownImageSrc('https://example.org/stripes.svg')).toBe('https://example.org/stripes.svg')
    expect(ownImageSrc('/_doc-assets/summary.png')).toBe('/_doc-assets/summary.png')
    // `//` or `/\` after the host would make another host's address of it
    expect(ownImageSrc('https://wetterdienst.eobs.org//cdn.example/x.png')).toBe('https://wetterdienst.eobs.org//cdn.example/x.png')
    expect(ownImageSrc('https://wetterdienst.eobs.org/\t/cdn.example/x.png')).toBe('https://wetterdienst.eobs.org/\t/cdn.example/x.png')
    expect(ownImageSrc('https://wetterdienst.eobs.org/\\cdn.example/x.png')).toBe('https://wetterdienst.eobs.org/\\cdn.example/x.png')
  })
})

describe('withOwnImages', () => {
  const page = {
    title: 'Home',
    body: {
      type: 'minimark',
      toc: { links: [] },
      value: [
        ['p', {}, ['img', { src: STRIPES, alt: 'stripes' }]],
        ['p', {}, 'text ', ['a', { href: STRIPES }, 'a link is no image']],
        ['ul', {}, ['li', {}, ['img', { src: 'https://example.org/e.png', alt: 'elsewhere' }]]],
      ],
    },
  }

  it('rewrites the images of the own site wherever they are in the tree, and nothing else', () => {
    const drawn = withOwnImages(page)
    expect(drawn.body.value[0]).toEqual(['p', {}, ['img', { src: '/stripes.svg?station=02290&start_year=1781', alt: 'stripes' }]])
    expect(drawn.body.value[1]).toBe(page.body.value[1])
    expect(drawn.body.value[2]).toBe(page.body.value[2])
    expect(drawn.body.toc).toBe(page.body.toc)
    expect(drawn.title).toBe('Home')
  })

  it('leaves the page the data store holds as it is', () => {
    withOwnImages(page)
    expect((page.body.value[0] as [string, object, [string, { src: string }]])[2][1].src).toBe(STRIPES)
  })

  it('hands back the same page where there is nothing to change, or no tree', () => {
    const plain = { body: { type: 'minimark', value: [['p', {}, 'text']] } }
    expect(withOwnImages(plain)).toBe(plain)
    const none = { title: 'x' }
    expect(withOwnImages(none)).toBe(none)
  })
})
