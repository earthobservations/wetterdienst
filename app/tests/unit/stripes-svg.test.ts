import { describe, expect, it } from 'vitest'
import { stripeColour } from '../../app/utils/stripes-look'
import { stripesErrorSvg, stripesSvg } from '../../app/utils/stripes-svg'
import { tidyText } from '../../app/utils/svg-text'
import { recordOf, stripesAnswer } from '../helpers/stripes-answer'

// The document of the climate stripes as an SVG (GH-4581), made of the years the page draws and in its colours.

const STATION = { station_id: '02290', name: 'Hohenpeißenberg' }
function series(kind: 'temperature' | 'precipitation' = 'temperature') {
  const { values, reference } = stripesAnswer(recordOf(1900, 1999, year => 8 + 0.02 * (year - 1900), [1950, 1951]))
  return { series: { station: STATION, resolution: 'annual', dataset: 'x', parameter: kind, unit: '°C', method: null }, values, reference }
}
const rects = (svg: string) => [...svg.matchAll(/<rect x="(\d+)" y="0" width="(\d+)" height="(\d+)" fill="(#\w+)"\/>/g)].map(m => ({ x: +m[1]!, width: +m[2]!, height: +m[3]!, fill: m[4]! }))

describe('stripesSvg', () => {
  it('draws one stripe for each year with a value, in the colour of its class, and nothing for a year without one', () => {
    const data = series()
    const drawn = rects(stripesSvg(data, { kind: 'temperature', width: 1000, height: 100 })!)

    expect(drawn).toHaveLength(98)
    drawn.forEach((stripe, index) => {
      const item = data.values.filter(value => value.value !== null)[index]!
      expect(stripe.fill).toBe(stripeColour('temperature', item.stripe_class!))
    })
    // 100 years of 10 px; the two years of the gap, 1950 and 1951, are blank
    const xs = drawn.map(stripe => stripe.x)
    expect(xs).not.toContain(500)
    expect(xs).not.toContain(510)
    expect(xs).toContain(490)
    expect(xs).toContain(520)
  })

  it('covers the width to the pixel with stripes that meet, whatever the number of years does to it', () => {
    const drawn = rects(stripesSvg(series(), { kind: 'temperature', width: 333, height: 50 })!)

    expect(drawn[0]!.x).toBe(0)
    expect(drawn.at(-1)!.x + drawn.at(-1)!.width).toBe(333)
    drawn.slice(1).forEach((stripe, index) => {
      const before = drawn[index]!
      // the one before it ends where it starts, or the gap is of years without a value
      expect(stripe.x).toBeGreaterThanOrEqual(before.x + before.width)
    })
    expect(drawn.every(stripe => stripe.width >= 3)).toBe(true)
  })

  it('has the default size of the committed image, 1600 by 200, and keeps a size asked for in its range', () => {
    expect(stripesSvg(series(), { kind: 'temperature' })).toMatch(/width="1600" height="200" viewBox="0 0 1600 200"/)
    expect(stripesSvg(series(), { kind: 'temperature', width: 50, height: 5000 })).toMatch(/width="100" height="2000"/)
  })

  it('is null where no year has a value', () => {
    expect(stripesSvg({ ...series(), values: [{ timestamp: '2000-01-01T00:00:00+00:00', value: null, anomaly: null, stripe_class: null }] }, { kind: 'temperature' })).toBeNull()
  })

  it('cuts a label that does not fit the width, and drops the control characters of one', () => {
    const svg = stripesSvg(series(), { kind: 'temperature', width: 200, height: 100, label: `${'long '.repeat(40)}\n\tend` })!

    const text = svg.match(/<text[^>]*>(.*)<\/text>/)![1]!
    expect(text.endsWith('…')).toBe(true)
    expect([...text].length).toBeLessThanOrEqual(30)
    expect(svg).not.toMatch(/[\n\t]/)
  })

  it('says in the title which station and years, and in the description what the colours are relative to', () => {
    const svg = stripesSvg(series(), { kind: 'temperature' })!

    expect(svg).toContain('Climate stripes of Hohenpeißenberg (02290)')
    expect(svg).toContain('1900 to 1999')
    // 1971-2000 holds 29 years of this record, enough for the period's own mean
    expect(svg).toContain('relative to the mean of 1971 to 2000')
  })

  it('keeps the credit line and the licence of the data in the description, where the answer has them', () => {
    const credited = stripesSvg({ ...series(), metadata: { provider: { attribution: 'Source: Deutscher Wetterdienst', license: { name: 'Creative Commons Attribution 4.0 International', url: 'https://creativecommons.org/licenses/by/4.0/', spdx_id: 'CC-BY-4.0' } } } }, { kind: 'temperature' })!

    expect(credited).toContain('A year with no value is left blank. Source: Deutscher Wetterdienst (Creative Commons Attribution 4.0 International).</desc>')
    expect(stripesSvg(series(), { kind: 'temperature' })).toContain('is left blank.</desc>')
  })
})

describe('tidyText', () => {
  it('keeps a text of the length allowed, and cuts a longer one with an ellipsis', () => {
    expect(tidyText('abc', 3)).toBe('abc')
    expect(tidyText('abcd', 3)).toBe('ab…')
    expect(tidyText('  a\u0000b  ', 10)).toBe('a b')
  })
})

describe('stripesErrorSvg', () => {
  it('is an image of the size asked for that says what is wrong in two lines, in colours that read on any page', () => {
    const svg = stripesErrorSvg({ width: 640, height: 80, detail: 'No station with this id' })

    expect(svg).toContain('width="640" height="80" viewBox="0 0 640 80"')
    expect(svg).toContain('Climate stripes unavailable')
    expect(svg).toContain('No station with this id')
    expect(svg).toContain('fill="#f6f8fa"')
  })

  it('writes a detail as text and not as markup', () => {
    const svg = stripesErrorSvg({ detail: '<script>alert(1)</script>' })

    expect(svg).not.toContain('<script>')
    expect(svg).toContain('&lt;script&gt;')
  })
})
