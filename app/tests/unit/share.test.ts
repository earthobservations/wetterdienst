import { describe, expect, it } from 'vitest'
import { SHARE_IMAGE_TOOLS, shareImage } from '../../app/utils/share'

// The picture the Share control offers beside the link (GH-4786): worked out from the address of the page alone, so that the link and the
// picture name one view. The parameters are those of the routes (`docs/web-app/embedding.md`, `server/utils/{stripesSvg,meteogramSvg,warningsBadge}.ts`).

describe('the tools that have a picture', () => {
  it('are the forecast, the stripes and the map', () => {
    expect(SHARE_IMAGE_TOOLS).toEqual({ '/meteogram': 'forecast', '/stripes': 'stripes', '/map': 'map' })
  })
})

describe('the stripes', () => {
  it('are the picture of the station, the kind and the window the address names', () => {
    expect(shareImage('stripes', { station: '02290', kind: 'precipitation', start_year: '1900', end_year: '2020', variant: 'bars', show_title: 'true' }, 'en'))
      .toEqual({ kind: 'stripes', path: '/stripes.svg?station=02290&kind=precipitation&start_year=1900&end_year=2020' })
  })

  it('leave out the temperature (the route\'s default) and a year that is no year', () => {
    expect(shareImage('stripes', { station: '02290', kind: 'temperature', start_year: 'abc', end_year: '20' }, 'de')?.path).toBe('/stripes.svg?station=02290')
  })

  it('name the network of NOAA\'s GHCN daily, which the route needs to find the station', () => {
    expect(shareImage('stripes', { station: 'USW00094728', provider: 'noaa', network: 'ghcn' }, 'en')?.path).toBe('/stripes.svg?station=USW00094728&provider=noaa&network=ghcn')
    expect(shareImage('stripes', { station: '02290', provider: 'dwd', network: 'observation' }, 'en')?.path).toBe('/stripes.svg?station=02290')
  })

  it('are none until the address has a station', () => {
    expect(shareImage('stripes', { kind: 'temperature' }, 'en')).toBeNull()
  })
})

describe('the forecast', () => {
  it('is the picture of the station in the language of the page, with the hours and the panels of the address', () => {
    expect(shareImage('forecast', { station: '10147', horizon: '72', panels: 'temp,wind', view: 'chart' }, 'de'))
      .toEqual({ kind: 'forecast', path: '/meteogram.svg?station=10147&hours=72&panels=temp%2Cwind&language=de' })
  })

  it('leaves out English, which is the route\'s language, and hours the route would refuse', () => {
    expect(shareImage('forecast', { station: '10147', horizon: '5' }, 'en')?.path).toBe('/meteogram.svg?station=10147')
    // the snow alone is no panel the picture has: none, not the five that are switched off
    expect(shareImage('forecast', { station: '10147', panels: 'snow' }, 'en')).toBeNull()
    expect(shareImage('forecast', { station: '10147', horizon: '400' }, 'en')?.path).toBe('/meteogram.svg?station=10147')
    expect(shareImage('forecast', { station: '10147', horizon: '48.5' }, 'en')?.path).toBe('/meteogram.svg?station=10147')
  })

  it('keeps the panels the picture can draw where the address names the snow beside them', () => {
    expect(shareImage('forecast', { station: '10147', panels: 'snow,temp' }, 'en')?.path).toBe('/meteogram.svg?station=10147&panels=temp')
  })

  it('is none for a run that is chosen: the route draws the latest', () => {
    expect(shareImage('forecast', { station: '10147', issue: '2026-12-16T09:00:00+00:00' }, 'en')).toBeNull()
  })

  it('is none until the address has a station', () => {
    expect(shareImage('forecast', { lat: '53.5', lon: '10' }, 'en')).toBeNull()
  })
})

describe('the warnings of the map', () => {
  it('are the badge of the place the address names, where the warnings are on', () => {
    expect(shareImage('map', { warnings: '1', lat: '53.55', lon: '9.99' }, 'en')).toEqual({ kind: 'warnings', path: '/warnings.svg?lat=53.5500&lon=9.9900' })
  })

  it('are none with the warnings off, with no place, or with one that is no place', () => {
    expect(shareImage('map', { lat: '53.55', lon: '9.99' }, 'en')).toBeNull()
    expect(shareImage('map', { warnings: '1', station: '10147' }, 'en')).toBeNull()
    expect(shareImage('map', { warnings: '1', lat: '95', lon: '9.99' }, 'en')).toBeNull()
    expect(shareImage('map', { warnings: '1', lat: 'x', lon: '9.99' }, 'en')).toBeNull()
  })

  it('reads the first of a repeated key', () => {
    expect(shareImage('map', { warnings: ['1', '0'], lat: ['53.55'], lon: ['9.99'] }, 'en')?.path).toBe('/warnings.svg?lat=53.5500&lon=9.9900')
  })
})

// the routes' own parsers accept what the control offers, whatever the address says: a picture the route refuses is a broken image in a README
describe('the pictures are what the routes take', () => {
  const paramsOf = (path: string) => Object.fromEntries(new URL(path, 'https://app.example').searchParams)

  it('/stripes.svg takes every picture of the stripes', async () => {
    const { parseStripesSvgQuery } = await import('../../server/utils/stripesSvg')
    const queries = [
      { station: '02290' },
      { station: '2290', kind: 'precipitation', start_year: '1781', end_year: '2020' },
      { station: 'USW00094728', provider: 'noaa', network: 'ghcn', kind: 'temperature' },
      { station: '02290', start_year: '2020', end_year: '1900' },
    ]
    for (const query of queries) {
      const image = shareImage('stripes', query, 'en')!
      const asked = paramsOf(image.path)
      // a window that ends before it starts is what the page's own check refuses too: the picture says so, as the page does
      if (query.start_year === '2020')
        expect(() => parseStripesSvgQuery(asked)).toThrow()
      else
        expect(parseStripesSvgQuery(asked).station.replace(/^0+/, '')).toBe(asked.station!.replace(/^0+/, ''))
    }
  })

  it('/meteogram.svg takes every picture of the forecast, in every language of the app', async () => {
    const { parseMeteogramQuery } = await import('../../server/utils/meteogramSvg')
    const { LOCALES } = await import('../../shared/utils/locales')
    for (const { code } of LOCALES) {
      const asked = paramsOf(shareImage('forecast', { station: '10147', horizon: '72', panels: 'temp,wind,cloud' }, code)!.path)
      const parsed = parseMeteogramQuery(asked)
      expect(parsed.station).toBe('10147')
      expect(parsed.language).toBe(code)
      expect(parsed.hours).toBe(72)
      expect(parsed.panels).toEqual(['temp', 'wind', 'cloud'])
    }
    expect(parseMeteogramQuery(paramsOf(shareImage('forecast', { station: 'P0491' }, 'en')!.path)).panels).toHaveLength(5)
  })

  it('/warnings.svg takes the badge of a place', async () => {
    const { parseWarningsQuery } = await import('../../server/utils/warningsBadge')
    const parsed = parseWarningsQuery(paramsOf(shareImage('map', { warnings: '1', lat: '53.55', lon: '-9.99' }, 'en')!.path))
    expect(parsed.latitude).toBeCloseTo(53.55)
    expect(parsed.longitude).toBeCloseTo(-9.99)
  })
})
