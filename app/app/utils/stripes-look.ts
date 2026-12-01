import type { StripesKind } from '#shared/types/api'

/**
 * What the climate stripes look like, in a module of no browser's API (GH-4581): the palettes and the colour of a class, and the font of the
 * chart. The chart of the page (`stripes-option.ts`, `StripesChart.vue`) and the picture the app's server answers (`stripes-svg.ts`) take them
 * from here, so that the two cannot differ, and a server that compiles without a DOM has no `stripes.ts` (which measures text on a canvas) to import.
 */

/** The font of the chart, on the page and in a saved image, which has no web font of the page's to draw with */
export const STRIPES_FONT_FAMILY = 'Arial, sans-serif'

/**
 * The 16 colours of the stripes, from the lowest class (0) to the highest (15), which `tests/unit/stripes.test.ts` holds to their sources
 * (the backend's image had the same until it was removed, GH-4258). Temperature: the eight most saturated classes of
 * ColorBrewer's 9-class Blues, below the mean of the reference, and Reds above it, as Ed Hawkins' stripes have them.
 * Precipitation: the two halves of ColorBrewer's BrBG, brown for dry and teal for wet, eight sampled along each.
 */
export const STRIPE_PALETTES: Record<StripesKind, readonly string[]> = {
  temperature: [
    '#08306b',
    '#08519c',
    '#2171b5',
    '#4292c6',
    '#6baed6',
    '#9ecae1',
    '#c6dbef',
    '#deebf7',
    '#fee0d2',
    '#fcbba1',
    '#fc9272',
    '#fb6a4a',
    '#ef3b2c',
    '#cb181d',
    '#a50f15',
    '#67000d',
  ],
  precipitation: [
    '#543005',
    '#744308',
    '#93580f',
    '#b07323',
    '#c89444',
    '#dab972',
    '#e9d29b',
    '#f6e8c3',
    '#c7eae5',
    '#9ed9d0',
    '#75c5ba',
    '#4aa69d',
    '#268981',
    '#086d65',
    '#01544a',
    '#003c30',
  ],
}

/** The colour of a class of the scale, 0 to 15 (a class outside them takes the end it lies at) */
export function stripeColour(kind: StripesKind, stripeClass: number): string {
  const palette = STRIPE_PALETTES[kind]
  return palette[Math.min(palette.length - 1, Math.max(0, Math.round(stripeClass)))]!
}
