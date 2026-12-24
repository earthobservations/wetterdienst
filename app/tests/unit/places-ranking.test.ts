import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { PLACES_PHOTON_LIMIT } from '../../server/utils/placesSearch'
import { MAX_PLACES, placesOfPhoton } from '../../shared/utils/places'

// The order of the places (GH-4867), held to what Photon answered (limit=30, saved 2026-12-24 and trimmed to the hits that are places; the streets and shops
// that the app leaves out anyway are not in the file), by the text and the language it was asked in
const ANSWERS = JSON.parse(readFileSync(new URL('../fixtures/photon-ranking.json', import.meta.url), 'utf8')) as Record<string, unknown>

/** The first three places of an answer as `name, kind, country` */
function top(key: string): string[] {
  const [query] = key.split('|') as [string]
  return placesOfPhoton(ANSWERS[key], MAX_PLACES, query)!
    .slice(0, 3)
    .map(place => `${place.name}, ${place.kind}, ${place.region?.split(', ').at(-1)}`)
}

describe('the order of the places', () => {
  it.each([
    // the large German city first, where the search ranked a small place or none of it
    ['Freiburg|de', ['Freiburg im Breisgau, city, Deutschland', 'Freiburg, town, Schweiz', 'Freiburg, region, Schweiz']],
    ['Freiburg|en', ['Freiburg im Breisgau, city, Germany', 'Fribourg, region, Switzerland', 'Fribourg, town, Switzerland']],
    ['Halle|de', ['Halle (Saale), city, Deutschland', 'Halle, town, Belgien', 'Halle, village, Deutschland']],
    ['Halle|en', ['Halle (Saale), city, Germany', 'Halle, town, Belgium', 'Halle, village, Germany']],
    ['Frankfurt|de', ['Frankfurt am Main, city, Deutschland', 'Frankfurt (Oder), city, Deutschland', 'Frankfurt, village, Deutschland']],
    ['Neustadt|de', ['Neustadt, town, Deutschland', 'Neustadt, village, Deutschland', 'Neustadt, district, Tschechien']],
    ['Cologne|de', ['Köln, city, Deutschland', 'Cologne, village, Italien', 'Cologne, village, Frankreich']],
    // the search's own order stays where the text is already answered: places abroad, a village of its own name, other languages
    ['Halle Belgien|de', ['Halle, town, Belgien', 'Halle-Vilvoorde, county, Belgien', 'Halle, village, Belgien']],
    ['Paris|en', ['Paris, city, France', 'Paris, town, United States', 'Paris, city, United States']],
    ['London|en', ['London, city, United Kingdom', 'London, city, Canada', 'London, city, United States']],
    ['Vienna|en', ['Vienna, city, Austria', 'Vienna, town, United States', 'Vienna, village, United States']],
    ['Wien|de', ['Wien, city, Österreich', 'Wien, water, Österreich', 'Wien, hamlet, Vereinigte Staaten von Amerika']],
    ['Zurich|en', ['Zurich, city, Switzerland', 'Zurich, region, Switzerland', 'Zurich, village, United States']],
    ['Zürich|de', ['Zürich, city, Schweiz', 'Zürich, region, Schweiz', 'Zürichberg, mountain, Schweiz']],
    ['Bern|de', ['Bern, city, Schweiz', 'Bern, region, Schweiz', 'Bern, village, Vereinigte Staaten von Amerika']],
    ['Bergen|en', ['Bergen, town, Norway', 'Bergen, village, Netherlands', 'Bergen, county, United States']],
    ['Fribourg|en', ['Fribourg, town, Switzerland', 'Fribourg, region, Switzerland', 'Fribourg, village, France']],
    ['Fribourg|fr', ['Fribourg, town, Suisse', 'Fribourg, region, Suisse', 'Fribourg, village, France']],
    ['Schliersee|de', ['Schliersee, village, Deutschland', 'Schlierseespitz, mountain, Deutschland', 'Schlieren, town, Schweiz']],
    ['Freiberg|de', ['Freiberg, town, Deutschland', 'Freiberg, hamlet, Italien', 'Freiberg, village, Polen']],
    ['Kiel|de', ['Kiel, city, Deutschland', 'Kiel, town, Vereinigte Staaten von Amerika', 'Kiel, district, Belgien']],
    ['Cologne|fr', ['Cologne, city, Allemagne', 'Cologne, village, Italie', 'Cologne, village, France']],
    ['Francfort|fr', ['Francfort-sur-le-Main, city, Allemagne', 'Francfort, hamlet, France', 'Francfort-sur-l\'Oder, city, Allemagne']],
    ['Munich|fr', ['Munich, city, Allemagne', 'Munich, village, États-Unis d\'Amérique', 'Aéroport Franz-Josef-Strauss de Munich, airport, Allemagne']],
    // Photon does not know the Polish name of München in its English answers: nothing to move up
    ['Monachium|en', ['Monachil, city, Spain', 'Monachil, village, Spain', 'Monachi, hamlet, Greece']],
  ])('%s', (key, expected) => {
    expect(top(key)).toEqual(expected)
  })

  it('asks Photon for enough hits to reach a city that is far down its answer', () => {
    // Köln is the twenty-fourth of Photon's hits for "Cologne" in German
    expect(PLACES_PHOTON_LIMIT).toBeGreaterThanOrEqual(30)
  })
})

// a German city whose name only holds the text was found under its own name: what is named exactly stays first
describe('a text that a German city only holds in its name', () => {
  const hit = (name: string, key: string, value: string, countrycode = 'DE') => ({ geometry: { coordinates: [8, 50] }, properties: { name, osm_key: key, osm_value: value, countrycode, country: countrycode } })
  it.each([
    ['Main', hit('Main', 'waterway', 'river'), hit('Mainz', 'place', 'city')],
    ['Wies', hit('Wies', 'place', 'village', 'AT'), hit('Wiesbaden', 'place', 'city')],
    ['Saar', hit('Saar', 'waterway', 'river'), hit('Saarbrücken', 'place', 'city')],
  ])('%s', (query, exact, city) => {
    expect(placesOfPhoton({ features: [exact, city] }, MAX_PLACES, query)!.map(place => place.name)).toEqual([query, city.properties.name])
  })
})

// what the search puts first stays first where it is the place asked for: a city under its name in another language, a state by its name
describe('a first place that a namesake abroad does not pass', () => {
  const hit = (name: string, key: string, value: string, countrycode: string, type?: string) => ({ geometry: { coordinates: [8, 50] }, properties: { name, type, osm_key: key, osm_value: value, countrycode, country: countrycode } })
  it.each([
    ['Vienna', hit('Wien', 'place', 'city', 'AT'), hit('Vienna', 'place', 'town', 'US')],
    ['Prague', hit('Prag', 'place', 'city', 'CZ'), hit('Prague', 'place', 'town', 'US')],
    ['Brandenburg', hit('Brandenburg', 'place', 'state', 'DE', 'state'), hit('Brandenburg', 'place', 'city', 'US')],
    ['Kansas', hit('Kansas', 'place', 'state', 'US', 'state'), hit('Kansas City', 'place', 'city', 'US')],
    ['California', hit('Kalifornien', 'place', 'state', 'US', 'state'), hit('California', 'place', 'town', 'US')],
    ['Elba', hit('Elba', 'place', 'island', 'IT'), hit('Elba', 'place', 'town', 'US')],
    ['Rhine', hit('Rhine', 'waterway', 'river', 'DE'), hit('Rhine', 'place', 'town', 'US')],
    ['Jersey', hit('Jersey', 'place', 'island', 'JE'), hit('Jersey City', 'place', 'city', 'US')],
  ])('%s', (query, first, namesake) => {
    expect(placesOfPhoton({ features: [first, namesake] }, MAX_PLACES, query)!.map(place => place.name)).toEqual([first.properties.name, namesake.properties.name])
  })
})

// a city found under another name passes only a namesake abroad of exactly the text
describe('a German city found under another name', () => {
  const hit = (name: string, key: string, value: string, countrycode: string, type?: string) => ({ geometry: { coordinates: [8, 50] }, properties: { name, type, osm_key: key, osm_value: value, countrycode, country: countrycode } })
  it.each([
    ['Fribourg', hit('Freiburg', 'place', 'town', 'CH'), hit('Freiburg im Breisgau', 'place', 'city', 'DE')],
    ['Giesen', hit('Giesen', 'place', 'village', 'DE'), hit('Gießen', 'place', 'city', 'DE')],
    ['Hille', hit('Hille', 'place', 'village', 'DE'), hit('Halle (Saale)', 'place', 'city', 'DE')],
    ['Nordrhein-Westfalen', hit('North Rhine-Westphalia', 'place', 'state', 'DE', 'state'), hit('Cologne', 'place', 'city', 'DE')],
    ['Rhine', hit('Rhein', 'waterway', 'river', 'DE'), hit('Rheine', 'place', 'city', 'DE')],
  ])('%s', (query, first, city) => {
    expect(placesOfPhoton({ features: [first, city] }, MAX_PLACES, query)!.map(place => place.name)).toEqual([first.properties.name, city.properties.name])
  })
})

// the administrative boundary of a village is of the kind `city` and is none: a city of the name passes it
it('lists a city above the boundary of a village that the search has first', () => {
  const hit = (key: string, value: string, countrycode: string, type?: string) => ({ geometry: { coordinates: [countrycode === 'NO' ? 5 : 8, countrycode === 'NO' ? 60 : 50] }, properties: { name: 'Bergen', type, osm_key: key, osm_value: value, countrycode, country: countrycode } })
  const places = placesOfPhoton({ features: [hit('boundary', 'administrative', 'NL', 'city'), hit('place', 'city', 'NO')] }, MAX_PLACES, 'Bergen')!
  expect(places.map(place => place.region)).toEqual(['NO', 'NL'])
})
