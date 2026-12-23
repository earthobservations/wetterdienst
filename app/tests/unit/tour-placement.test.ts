import { describe, expect, it } from 'vitest'
import { placeTour, roomBottom, scrollDistance, unionBox } from '../../app/utils/tour-placement'

// Where a step of a guided tour stands (GH-5035): the hint never covers what it is about

interface Box { left: number, top: number, width: number, height: number }
const overlaps = (a: Box, b: Box) => a.left < b.left + b.width && b.left < a.left + a.width && a.top < b.top + b.height && b.top < a.top + a.height

const view = { width: 1280, height: 900 }
const hint = { width: 350, height: 220 }

describe('placeTour', () => {
  it.each([
    ['a card on the left', { left: 40, top: 100, width: 370, height: 500 }],
    ['a card on the right', { left: 800, top: 100, width: 440, height: 500 }],
    ['a wide card at the top', { left: 20, top: 40, width: 1240, height: 300 }],
    ['a wide card at the bottom', { left: 20, top: 500, width: 1240, height: 390 }],
    ['the whole window', { left: 0, top: 0, width: 1280, height: 900 }],
    ['a card taller than the window', { left: 20, top: 60, width: 1240, height: 2000 }],
  ])('keeps the hint off %s, inside the window', (_, target) => {
    const found = placeTour(target, hint, view, null)
    const box = { ...found.hint!, ...hint }
    expect(found.hole).not.toBeNull()
    expect(overlaps(box, found.hole!)).toBe(false)
    expect(box.left).toBeGreaterThanOrEqual(0)
    expect(box.left + box.width).toBeLessThanOrEqual(view.width)
    expect(box.top).toBeGreaterThanOrEqual(0)
    expect(box.top + box.height).toBeLessThanOrEqual(view.height)
  })

  it('ends the hole of a phone above the sheet and leaves the sheet to the style sheet', () => {
    const found = placeTour({ left: 0, top: 100, width: 390, height: 700 }, { width: 390, height: 250 }, { width: 390, height: 780 }, 470)
    expect(found.hint).toBeNull()
    expect(found.hole!.top + found.hole!.height).toBeLessThanOrEqual(470)
  })

  it('dims everything and puts the hint at the bottom where there is nothing to mark', () => {
    const found = placeTour(null, hint, view, null)
    expect(found.hole).toBeNull()
    expect(found.hint!.top + hint.height).toBeLessThanOrEqual(view.height)
  })
})

describe('unionBox', () => {
  it('is the box around all, and null for none', () => {
    expect(unionBox([{ left: 10, top: 20, width: 5, height: 5 }, { left: 30, top: 10, width: 10, height: 30 }])).toEqual({ left: 10, top: 10, width: 30, height: 30 })
    expect(unionBox([])).toBeNull()
  })
})

describe('roomBottom', () => {
  const hint = { width: 352, height: 230 }

  it('takes the whole window where the hint stands beside the target', () => {
    expect(roomBottom({ left: 40, top: 0, width: 600, height: 450 }, hint, { width: 1280, height: 900 })).toBe(900)
  })

  it('keeps room for the hint below a target as wide as the window, which is then all in view', () => {
    const view = { width: 1024, height: 768 }
    const target = { left: 24, top: 1000, width: 976, height: 420 }
    const scrolled = { ...target, top: target.top - scrollDistance(target, 80, roomBottom(target, hint, view) - 16) }
    const { hole } = placeTour(scrolled, hint, view, null)
    expect(hole!.top + hole!.height).toBeGreaterThanOrEqual(scrolled.top + scrolled.height)
  })
})

describe('scrollDistance', () => {
  it('centres what fits and puts the top of what does not at the top of the room', () => {
    expect(scrollDistance({ left: 0, top: 500, width: 10, height: 100 }, 100, 900)).toBe(50)
    expect(scrollDistance({ left: 0, top: 500, width: 10, height: 1000 }, 100, 900)).toBe(400)
  })
})
