/**
 * The names of Leaflet's two zoom buttons (GH-4776, WCAG 3.1.2, 4.1.2). Leaflet writes its default "Zoom in" and "Zoom out" once, when it makes the
 * control, and never again; the page is not mounted anew when the visitor picks another language (GH-4669), so the maps (`MapStations.vue`,
 * `StationMap.vue`) call this when their control is made and whenever the two texts of the catalog change.
 *
 * @param root The element that holds the control, the map's container
 * @param zoomIn The name of the button that zooms in, in the language of the page
 * @param zoomOut The name of the button that zooms out
 */
export function nameZoomButtons(root: ParentNode | null | undefined, zoomIn: string, zoomOut: string): void {
  for (const [selector, name] of [['.leaflet-control-zoom-in', zoomIn], ['.leaflet-control-zoom-out', zoomOut]] as const) {
    const button = root?.querySelector(selector)
    if (!button)
      continue
    // Leaflet gives the button both, with the same text
    button.setAttribute('title', name)
    button.setAttribute('aria-label', name)
  }
}
