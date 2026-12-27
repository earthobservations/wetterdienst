// How the live example draws the stations (GH-5175): a colour and a shape for each, nearest first, the same on the map, in the chart and in the
// table, so that a station is told apart by more than its colour. The colours are the first five of the validated categorical palette of the
// app's charts guidance, checked against the white and the navy paper (worst adjacent colour-vision distance 9.1 light, 8.4 dark).

export const STATION_COLORS = {
  light: ['#2a78d6', '#eb6834', '#1baf7a', '#eda100', '#e87ba4', '#4a3aa7'],
  dark: ['#3987e5', '#d95926', '#199e70', '#c98500', '#d55181', '#9085e9'],
} as const

/** The outline of each shape in a box of 10 by 10, which the map and the table draw as SVG and the chart as a `path://` symbol */
export const STATION_PATHS = [
  'M5 0a5 5 0 1 0 0 10a5 5 0 1 0 0-10z',
  'M.8 .8h8.4v8.4H.8z',
  'M5 0L10 9.4H0z',
  'M5 0l5 5l-5 5l-5-5z',
  'M3.3 0h3.4v3.3H10v3.4H6.7V10H3.3V6.7H0V3.3h3.3z',
  'M0 0h10L5 9.4z',
] as const

export const colorOf = (slot: number, dark: boolean) => STATION_COLORS[dark ? 'dark' : 'light'][slot % STATION_COLORS.light.length]!
// past the last colour the shapes start one further on, so that no two stations share both
export const pathOf = (slot: number) => STATION_PATHS[(slot + Math.floor(slot / STATION_PATHS.length)) % STATION_PATHS.length]!

/** The mark as markup, for Leaflet's icons; `size` in pixels, `hollow` for a station with no part in the value shown */
export function stationMarkSvg(slot: number, dark: boolean, size: number, hollow = false): string {
  const color = colorOf(slot, dark)
  const paint = hollow ? `fill="#fff" stroke="${color}" stroke-width="2"` : `fill="${color}" stroke="#fff" stroke-width="1"`
  return `<svg width="${size}" height="${size}" viewBox="-1.5 -1.5 13 13" aria-hidden="true"><path d="${pathOf(slot)}" ${paint}/></svg>`
}
