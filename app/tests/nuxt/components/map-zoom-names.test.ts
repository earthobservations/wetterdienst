import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import process from 'node:process'
import { mockNuxtImport, mountSuspended } from '@nuxt/test-utils/runtime'
import * as L from 'leaflet'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { nextTick } from 'vue'
import MapStations from '~/components/MapStations.vue'
import StationMap from '~/components/StationMap.vue'

// The names of Leaflet's zoom buttons (GH-4776, WCAG 3.1.2): Leaflet writes "Zoom in" and "Zoom out" once, when it makes the control, so the maps
// set the catalog's names on them, and again when the visitor picks another language (the page is not mounted anew, GH-4669).

const { markerCluster } = vi.hoisted(() => ({
  markerCluster: vi.fn(async ({ leafletObject, markers }: { leafletObject: { addLayer: (layer: object) => unknown }, markers: unknown[] }) => {
    const cluster = { refreshClusters: () => {} }
    leafletObject.addLayer(cluster)
    return { markerCluster: cluster, markers: markers.map(() => ({ on: () => {}, setIcon: () => {} })) }
  }),
}))
mockNuxtImport('useLMarkerCluster', () => markerCluster)
// LMap imports marker images, which Node cannot, and draws through Leaflet: the test hands the picker's map over itself
vi.mock('@vue-leaflet/vue-leaflet', async () => {
  const { defineComponent, h } = await import('vue')
  return {
    LMap: defineComponent({ setup: (_, { slots }) => () => h('div', slots.default?.()) }),
    LTileLayer: defineComponent({ setup: () => () => null }),
  }
})

// the catalogs as they are written (the test's own import of a catalog is the compiled one)
const catalog = (code: string) => JSON.parse(readFileSync(join(process.cwd(), 'i18n', 'locales', `${code}.json`), 'utf8')).mapTool as { zoomIn: string, zoomOut: string }
const NAMES = { en: catalog('en'), de: catalog('de'), fr: catalog('fr') }

/** The names of the two buttons as a screen reader gets them: the `aria-label`, and the `title` a pointer shows */
function names(root: Element) {
  const read = (selector: string) => {
    const button = root.querySelector(selector)
    return [button?.getAttribute('aria-label'), button?.getAttribute('title')]
  }
  return { zoomIn: read('.leaflet-control-zoom-in'), zoomOut: read('.leaflet-control-zoom-out') }
}
const named = (text: { zoomIn: string, zoomOut: string }) => ({ zoomIn: [text.zoomIn, text.zoomIn], zoomOut: [text.zoomOut, text.zoomOut] })

describe('the zoom buttons of the station picker', () => {
  let wrapper: Awaited<ReturnType<typeof mountSuspended>> | undefined
  let leaflet: L.Map | undefined

  afterEach(async () => {
    wrapper?.unmount()
    wrapper = undefined
    leaflet?.remove()
    leaflet = undefined
    await useNuxtApp().$i18n.setLocale('en')
  })

  /** The picker with a real Leaflet map in its place, whose default zoom control is in English as Leaflet makes it */
  async function mountPicker() {
    wrapper = await mountSuspended(MapStations, { props: { stations: [{ station_id: '00001', name: 'Test Station', region: null, latitude: 52.5, longitude: 13.4 }], selectedStations: [] } })
    const container = document.createElement('div')
    document.body.append(container)
    leaflet = L.map(container, { zoomControl: true }).setView([52.5, 13.4], 6)
    const vm = wrapper.vm as any
    vm.map = { leafletObject: Object.assign(Object.create(leaflet), { addLayer: () => {}, removeLayer: () => {}, fitBounds: () => {} }) }
    await vm.onMapReady()
    return container
  }

  it('are named in the language of the page, not Leaflet\'s English in every one', async () => {
    await useNuxtApp().$i18n.setLocale('de')
    const container = await mountPicker()

    expect(names(container)).toEqual(named(NAMES.de))
    expect(NAMES.de.zoomIn).not.toBe('Zoom in')
  })

  it('are named in English in English', async () => {
    const container = await mountPicker()

    expect(names(container)).toEqual(named(NAMES.en))
  })

  it('follow a language picked on the page, which is not mounted anew', async () => {
    const container = await mountPicker()
    expect(names(container)).toEqual(named(NAMES.en))

    await useNuxtApp().$i18n.setLocale('fr')
    await nextTick()
    expect(names(container)).toEqual(named(NAMES.fr))

    await useNuxtApp().$i18n.setLocale('de')
    await nextTick()
    expect(names(container)).toEqual(named(NAMES.de))
  })
})

describe('the zoom buttons of the map tool', () => {
  let wrapper: Awaited<ReturnType<typeof mountSuspended>> | undefined

  afterEach(async () => {
    wrapper?.unmount()
    wrapper = undefined
    await useNuxtApp().$i18n.setLocale('en')
  })

  async function mountMap() {
    wrapper = await mountSuspended(StationMap, { props: { stations: [], selected: null, place: null, label: 'Map' }, attachTo: document.body })
    return wrapper.element as Element
  }

  it('are named in the language of the page', async () => {
    await useNuxtApp().$i18n.setLocale('de')
    expect(names(await mountMap())).toEqual(named(NAMES.de))
  })

  it('follow a language picked on the page, which is not mounted anew', async () => {
    const root = await mountMap()
    expect(names(root)).toEqual(named(NAMES.en))

    await useNuxtApp().$i18n.setLocale('fr')
    await nextTick()
    expect(names(root)).toEqual(named(NAMES.fr))

    await useNuxtApp().$i18n.setLocale('de')
    await nextTick()
    expect(names(root)).toEqual(named(NAMES.de))
  })
})
