import type { SideLetter } from './compare-link'

// How each side of a comparison is told apart without colour (GH-4826, GH-4871): its line's dashes and the shape of its mark, one set for the charts and the
// legends. The colours are `--compare-a` to `--compare-d` (`main.css`).

export type MarkShape = 'circle' | 'square' | 'triangle' | 'diamond'

export const SIDE_MARKS: Record<SideLetter, { dash: string | undefined, shape: MarkShape }> = {
  A: { dash: undefined, shape: 'circle' },
  B: { dash: '5 3', shape: 'square' },
  C: { dash: '1.5 2.5', shape: 'triangle' },
  D: { dash: '8 2.5 1.5 2.5', shape: 'diamond' },
}

/** The outline of a mark that is no circle and no square, as an SVG path around its middle: half a width of `r`, a little more for the pointed ones to weigh the same */
export function markPath(shape: 'triangle' | 'diamond', x: number, y: number, r: number): string {
  const s = r * 1.3
  return shape === 'triangle'
    ? `M${x} ${y - s}L${x + s} ${y + s * 0.8}L${x - s} ${y + s * 0.8}Z`
    : `M${x} ${y - s}L${x + s} ${y}L${x} ${y + s}L${x - s} ${y}Z`
}
