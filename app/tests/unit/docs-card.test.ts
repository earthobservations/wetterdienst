import { describe, expect, it } from 'vitest'
import { cardDescription } from '../../app/utils/docs-card'

describe('the description on the card of a neighbouring page (GH-5123)', () => {
  it.each([
    ['It reads data. The rest is cut off...', 'It reads data.'],
    ['One sentence only.', 'One sentence only.'],
    ['Is it? Yes.', 'Is it?'],
    ['It reads a reading. wetterdienst then keeps it.', 'It reads a reading.'],
    ['Kept for a time (e.g. An hour) and dropped. Then more.', 'Kept for a time (e.g. An hour) and dropped.'],
    ['From 0.139.0 to 0.209.0, the changes. More.', 'From 0.139.0 to 0.209.0, the changes.'],
    ['It says "no data". "Why" follows.', 'It says "no data".'],
    ['It is whole where the cut falls after it....', 'It is whole where the cut falls after it.'],
    ['A first sentence that the cut reaches, and...', 'A first sentence that the cut reaches, and…'],
    ['A first sentence that the cut reaches,...', 'A first sentence that the cut reaches…'],
    ['A list of things:', 'A list of things:'],
    ['', ''],
  ])('of "%s" is "%s"', (description, card) => {
    expect(cardDescription(description)).toBe(card)
  })
})
