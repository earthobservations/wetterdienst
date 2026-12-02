import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { coastalWatersAt } from '../../app/utils/coastal-waters'
import { zoneOfPosition } from '../../app/utils/station-zone'
import { inGermany } from '../../app/utils/uv-pollen'
import { inWarningBox, LEVEL_STYLES } from '../../app/utils/warnings'
import { BADGE_FILLS, badgeFactsOf, badgeLabel, badgeSvg, badgeTextWidth, coastalAreasOf, contrastRatio, failureBadge, inkOn, LEVEL_FILLS, MAX_BADGE_VALUE, outsideBadge, placeInCoverage, placeText, pointZone, warningsBadge, withCoastalWaters } from '../../app/utils/warnings-badge'
import { ALERTS, alertsAnswer } from '../helpers/warnings-answer'

// The badge of DWD's warnings as an SVG (GH-4582), made of the app's own reading of the answer of `alerts` and in DWD's colours.

const NOW = Date.parse('2026-12-01T12:00:00Z')
const [WIND, THUNDER, FOG, PRELIMINARY] = [0, 1, 2, 4].map(index => ALERTS[index]!) as [typeof ALERTS[number], typeof ALERTS[number], typeof ALERTS[number], typeof ALERTS[number]]
const POINT = { latitude: 53.55, longitude: 9.99 }
/** A point of the German Bight, which no country's zone holds */
const SEA = { latitude: 54.5, longitude: 7.0 }
const facts = (alerts: typeof ALERTS, language = 'en') => badgeFactsOf(alertsAnswer({ now: NOW, alerts }), language)

/** The tags of a document are all closed in order, and an `&` begins an entity of the five XML has: the document is well-formed text */
function wellFormed(svg: string): boolean {
  if (/&(?!(?:amp|lt|gt|quot|apos);)/.test(svg))
    return false
  const stack: string[] = []
  for (const part of svg.split('<').slice(1)) {
    const tag = part.slice(0, part.indexOf('>'))
    const closing = tag.startsWith('/')
    const name = tag.replace(/^\//, '').split(/[\s/]/)[0]!
    if (tag.endsWith('/'))
      continue
    if (closing) {
      if (stack.pop() !== name)
        return false
    }
    else {
      stack.push(name)
    }
  }
  return stack.length === 0
}

describe('badgeFactsOf', () => {
  it('keeps what the badge needs of each warning and nothing of its outline', () => {
    const kept = facts([THUNDER, FOG])

    expect(kept.warnings).toEqual([
      expect.objectContaining({ level: 3, kind: 'warning', event: 'thunderstorm' }),
      expect.objectContaining({ level: 1, kind: 'warning', event: 'fog' }),
    ])
    expect(JSON.stringify(kept)).not.toContain('coordinates')
    expect(kept.issuedAt).toBe('2026-12-01T11:45:00.000000+00:00')
    expect(kept.credit?.attribution).toBe('Source: Deutscher Wetterdienst')
    expect(kept.complete).toBe(true)
  })

  it('tells the preliminary information from a warning, as the page does', () => {
    expect(facts([PRELIMINARY]).warnings[0]).toMatchObject({ kind: 'preliminary' })
  })

  it('reads the events in the language of the product, `mul` in the German of its first block', () => {
    expect(facts([WIND], 'en').warnings[0]!.event).toBe('wind gusts')
    expect(badgeFactsOf(alertsAnswer({ now: NOW, alerts: [WIND], language: 'de' }), 'de').warnings[0]!.event).toBe('WINDBÖEN')
    expect(badgeFactsOf(alertsAnswer({ now: NOW, alerts: [WIND], language: 'mul' }), 'mul').warnings[0]!.event).toBe('WINDBÖEN')
  })

  it('is not whole where the backend carries a warning of its own but that no warning is for the place', () => {
    const answer = alertsAnswer({ now: NOW, alerts: [] })
    expect(badgeFactsOf(answer, 'en').complete).toBe(true)
    answer.metadata.warnings = [{ code: 'no-alerts-for-place', message: 'm' }] as never
    expect(badgeFactsOf(answer, 'en').complete).toBe(true)
    answer.metadata.warnings = [{ code: 'no-alerts-for-place', message: 'm' }, { code: 'file-skipped', message: 'm' }] as never
    expect(badgeFactsOf(answer, 'en').complete).toBe(false)
    answer.metadata.warnings = [null] as never
    expect(badgeFactsOf(answer, 'en').complete).toBe(false)
  })

  it('reads how many warnings the backend says have no polygon, from its message for a point: 0 where it says none', () => {
    const answer = alertsAnswer({ now: NOW, alerts: [] })
    expect(badgeFactsOf(answer, 'en').unmatched).toBe(0)
    answer.metadata.warnings = [{ code: 'no-alerts-for-place', message: 'No warning of the snapshot has an area that contains the point 1, 2 (28 are for other places). That is the answer, not an error: no warning with a polygon covers it. 12 of them have no polygon (the sea), which a point cannot find: ask for them by name.' }] as never
    expect(badgeFactsOf(answer, 'en').unmatched).toBe(12)
    answer.metadata.warnings = [{ code: 'no-alerts-for-place', message: 'No warning in force anywhere' }] as never
    expect(badgeFactsOf(answer, 'en').unmatched).toBe(0)
    // only the message of that code is read
    answer.metadata.warnings = [{ code: 'other', message: '5 of them have no polygon' }, null, { code: 'no-alerts-for-place' }] as never
    expect(badgeFactsOf(answer, 'en').unmatched).toBe(0)
  })

  it('holds the words it reads the warnings without a polygon from to the backend\'s own source: a change of its wording fails here and is not a green badge at sea', () => {
    const source = readFileSync(new URL('../../../src/wetterdienst/provider/dwd/alerts/api.py', import.meta.url), 'utf8')

    expect(source).toContain('NO_ALERTS_FOR_PLACE = "no-alerts-for-place"')
    // `_none_for_place`: f"{without_polygon} of them have no polygon (the sea), which a point cannot find: ..."
    expect(source).toMatch(/\{without_polygon\} of them have no polygon/)
    expect(source).toContain('if without_polygon and self.latitude is not None')
  })

  it('refuses an answer with no list of warnings: it is no snapshot, and no all-clear', () => {
    expect(() => badgeFactsOf({ metadata: {} }, 'en')).toThrow(TypeError)
    expect(() => badgeFactsOf({ alerts: 'none' }, 'en')).toThrow(TypeError)
  })
})

describe('the place', () => {
  it('is told as the backend tells it: the point, the name or both', () => {
    expect(placeText(POINT)).toBe('the point 53.55, 9.99')
    expect(placeText({ name: 'Hamburg' })).toBe('an area named \'Hamburg\'')
    expect(placeText({ ...POINT, name: 'Hamburg' })).toBe('the point 53.55, 9.99 and an area named \'Hamburg\'')
  })

  it('is the label of the badge: DWD and the name, or the point, unless the request gives a label', () => {
    expect(badgeLabel(POINT)).toBe('DWD · 53.55, 9.99')
    expect(badgeLabel({ name: 'Hamburg' })).toBe('DWD · Hamburg')
    expect(badgeLabel({ ...POINT, name: 'Hamburg' })).toBe('DWD · Hamburg')
    expect(badgeLabel({ ...POINT, label: 'Home' })).toBe('Home')
    expect(badgeLabel({ ...POINT, label: ' \n ' })).toBe('DWD · 53.55, 9.99')
    expect(badgeLabel({ name: 'x'.repeat(100) })).toHaveLength(32)
    expect(badgeLabel({ name: 'x'.repeat(100) }).endsWith('…')).toBe(true)
  })

  it('is covered inside the box of the network and nowhere outside it, and a name has no point to refuse', () => {
    expect(placeInCoverage(POINT)).toBe(true)
    expect(placeInCoverage({ latitude: 48.85, longitude: 2.35 })).toBe(false)
    expect(placeInCoverage({ latitude: 57, longitude: 7 })).toBe(false)
    expect(placeInCoverage({ name: 'Paris' })).toBe(true)
    // the box's edges are in
    expect(placeInCoverage({ latitude: 47, longitude: 3 })).toBe(true)
    expect(placeInCoverage({ latitude: 56, longitude: 16 })).toBe(true)
    expect(placeInCoverage({ latitude: 56.01, longitude: 16 })).toBe(false)
  })

  it.each([
    ['Amsterdam', 52.37, 4.9],
    ['Zürich', 47.37, 8.54],
    ['Prague', 50.08, 14.43],
    ['Heringsdorf, which the zone reads as Warsaw', 53.95, 14.17],
    ['Füssen, which it reads as Vienna', 47.57, 10.7],
    ['Furth im Wald, which it reads as Prague', 49.31, 12.84],
  ])('is covered at %s: the box holds it, and the backend is asked whatever the zone says', (_name, latitude, longitude) => {
    expect(inWarningBox({ latitude, longitude })).toBe(true)
    expect(placeInCoverage({ latitude, longitude })).toBe(true)
  })

  it('is told by the zone of its position: Germany\'s, the open sea, or any other', () => {
    expect(pointZone(POINT)).toBe('germany')
    expect(pointZone({ latitude: 47.69, longitude: 8.69 })).toBe('other')
    expect(pointZone(SEA)).toBe('sea')
    expect(pointZone({ latitude: 55.5, longitude: 5.0 })).toBe('sea')
    expect(pointZone({ latitude: 52.37, longitude: 4.9 })).toBe('other')
    expect(pointZone({ latitude: 53.95, longitude: 14.17 })).toBe('other')
    // Helgoland, the island (a hole of its area), List, Cuxhaven, Norddeich: the lookup's Germany, and no coastal water
    for (const [latitude, longitude] of [[54.18, 7.89], [55.02, 8.43], [53.87, 8.7], [53.6247, 7.1608]])
      expect(pointZone({ latitude: latitude!, longitude: longitude! }), `${latitude}, ${longitude}`).toBe('germany')
    // a point in DWD's outline of a coastal water is `coast`, whichever zone the lookup puts it in: Europe/Berlin at the Ostfriesische Küste, Europe/Copenhagen east of Fehmarn
    for (const [latitude, longitude] of [[53.75, 7.4], [54.2, 7.8], [54.6, 14.0], [54.6, 10.4], [54.3, 12.0]])
      expect(pointZone({ latitude: latitude!, longitude: longitude! }), `${latitude}, ${longitude}`).toBe('coast')
    expect(zoneOfPosition(53.75, 7.4)).toBe('Europe/Berlin')
    expect(zoneOfPosition(54.6, 10.4)).toBe('Europe/Copenhagen')
    // a name has no point
    expect(pointZone({ name: 'Nordsee' })).toBeNull()
  })

  it('is Germany\'s by the zone where the UV and pollen panel\'s inGermany says so, for every point of a grid of the box, and the open sea where the zone is Etc/GMT', () => {
    for (let latitude = 47; latitude <= 56; latitude += 0.5) {
      for (let longitude = 3; longitude <= 16; longitude += 0.5) {
        const zone = zoneOfPosition(latitude, longitude)
        const found = pointZone({ latitude, longitude })
        // DWD's outline of a coastal water goes first, whichever zone the lookup gives the place there; every other point is as the lookup says
        expect(found === 'coast', `${latitude}, ${longitude} (${zone})`).toBe(coastalWatersAt(latitude, longitude).length > 0)
        if (found === 'coast')
          continue
        expect(found === 'germany', `${latitude}, ${longitude} (${zone})`).toBe(inGermany({ latitude, longitude }))
        expect(found === 'sea', `${latitude}, ${longitude} (${zone})`).toBe(zone.startsWith('Etc/GMT'))
      }
    }
  })
})

describe('warningsBadge', () => {
  it('says "no warnings" in green for a point that no warning has an area for', () => {
    const badge = warningsBadge(facts([]), POINT, NOW)

    expect(badge).toMatchObject({ label: 'DWD · 53.55, 9.99', value: 'no warnings', fill: BADGE_FILLS.clear })
  })

  it.each([
    ['Amsterdam', { latitude: 52.37, longitude: 4.9 }],
    ['Zürich', { latitude: 47.37, longitude: 8.54 }],
    ['Prague', { latitude: 50.08, longitude: 14.43 }],
    ['Heringsdorf, which the zone reads as Warsaw', { latitude: 53.95, longitude: 14.17 }],
    ['Hiddensee, as Copenhagen', { latitude: 54.57, longitude: 13.1 }],
    ['Füssen, as Vienna', { latitude: 47.57, longitude: 10.7 }],
    ['Furth im Wald, as Prague', { latitude: 49.31, longitude: 12.84 }],
    ['the Pomeranian Bay', { latitude: 54.0, longitude: 14.3 }],
  ])('says "none found" in blue, never green and never "Germany only", for %s where nothing matched: the point may lie outside DWD\'s area', (_name, point) => {
    const badge = warningsBadge(facts([]), point, NOW)

    expect(badge).toMatchObject({ value: 'none found', fill: BADGE_FILLS.info })
    expect(badge.desc).toContain('The point may lie outside DWD\'s area')
    expect(badge.desc).toContain('this is no all-clear')
    // with no matter of unmatched warnings
    expect(warningsBadge({ ...facts([]), unmatched: 3 }, point, NOW).value).toBe('none found')
  })

  it('shows the warnings found for a point whatever its zone says: a red warning in Heringsdorf is shown, not "Germany only"', () => {
    const badge = warningsBadge(facts([THUNDER]), { latitude: 53.95, longitude: 14.17 }, NOW)

    expect(badge.value).toBe('1 warning, red')
    expect(badge.fill).toBe(LEVEL_FILLS[3])
    expect(warningsBadge(facts([PRELIMINARY]), { latitude: 52.37, longitude: 4.9 }, NOW).value).toBe('preliminary info')
  })

  it('is green for Kleinwalsertal and Jungholz, which the zone reads as Germany\'s: Austrian places reached from Germany only, an accepted fuzz of the border', () => {
    expect(warningsBadge(facts([]), { latitude: 47.35, longitude: 10.15 }, NOW).value).toBe('no warnings')
    expect(warningsBadge(facts([]), { latitude: 47.52, longitude: 10.43 }, NOW).value).toBe('no warnings')
  })

  it('says "none found" in blue, not "no warnings", for a point at sea where the backend counts warnings in force that have no polygon', () => {
    const badge = warningsBadge({ ...facts([]), unmatched: 2 }, SEA, NOW)

    expect(badge).toMatchObject({ value: 'none found', fill: BADGE_FILLS.info })
    expect(badge.desc).toContain('2 warnings in force name only an area (the sea, a coast) and have no polygon')
    expect(warningsBadge({ ...facts([]), unmatched: 1 }, SEA, NOW).desc).toContain('1 warning in force names only an area')
    expect(warningsBadge({ ...facts([]), unmatched: 0 }, SEA, NOW).value).toBe('no warnings')
  })

  it('ignores the warnings without a polygon for a point on land: green, with the caveat in the description', () => {
    const badge = warningsBadge({ ...facts([]), unmatched: 2 }, POINT, NOW)

    expect(badge).toMatchObject({ value: 'no warnings', fill: BADGE_FILLS.clear })
    expect(badge.desc).toContain('Warnings that name only an area (the sea, a coast) are not matched to a point.')
    // a point with a name is a name's: none found, whatever the count
    expect(warningsBadge({ ...facts([]), unmatched: 0 }, { ...POINT, name: 'Hamburg' }, NOW).value).toBe('none found')
  })

  it('says "none found" in blue, and that it is no all-clear, for a name that no warning lists', () => {
    const badge = warningsBadge(facts([]), { name: 'Munich' }, NOW)

    expect(badge).toMatchObject({ value: 'none found', fill: BADGE_FILLS.info })
    expect(badge.desc).toContain('no all-clear')
  })

  it('counts, and gives the highest level in DWD\'s colour of the page\'s map', () => {
    const badge = warningsBadge(facts([FOG, THUNDER, WIND]), POINT, NOW)

    expect(badge.value).toBe('3 warnings, red')
    expect(badge.fill).toBe(LEVEL_FILLS[3])
  })

  it('does not count a warning that has ended, and tells an announced one', () => {
    const ended = facts([{ ...FOG, endHours: -1 }])
    expect(warningsBadge(ended, POINT, NOW).value).toBe('no warnings')
    // one minute before it ends it is counted
    expect(warningsBadge(facts([{ ...FOG, endHours: 1 / 60 + 0.001 }]), POINT, NOW).value).toBe('1 warning, yellow')
    const announced = facts([{ ...FOG, onsetHours: 2 }])
    expect(warningsBadge(announced, POINT, NOW).value).toBe('1 announced, yellow')
    // the clock decides: two hours on, it is in force
    expect(warningsBadge(announced, POINT, NOW + 2 * 3_600_000).value).toBe('1 warning, yellow')
  })

  it('counts the phases of the warnings only: preliminary information is in force or announced for itself', () => {
    const announcedRed = warningsBadge(facts([{ ...THUNDER, onsetHours: 2 }, { ...PRELIMINARY, onsetHours: -1 }]), POINT, NOW)
    expect(announcedRed.value).toBe('1 announced, red')
    expect(announcedRed.desc).toContain('1 warning for the point 53.55, 9.99: 0 in force, 1 announced.')
    const inForce = warningsBadge(facts([WIND, { ...PRELIMINARY, onsetHours: -1 }]), POINT, NOW)
    expect(inForce.value).toBe('1 warning, orange')
    expect(inForce.desc).toContain('1 warning for the point 53.55, 9.99: 1 in force, 0 announced.')
  })

  it('tells a higher level that is announced after the count in force, and only a higher one', () => {
    expect(warningsBadge(facts([FOG, { ...THUNDER, onsetHours: 2 }]), POINT, NOW).value).toBe('1 warning, yellow · red announced')
    expect(warningsBadge(facts([FOG, { ...THUNDER, severity: 'Extreme', onsetHours: 2 }]), POINT, NOW).value).toBe('1 warning, yellow · dark red announced')
    expect(warningsBadge(facts([WIND, { ...FOG, onsetHours: 2 }]), POINT, NOW).value).toBe('1 warning, orange')
    expect(warningsBadge(facts([WIND, { ...WIND, alert_id: 'b', onsetHours: 2 }]), POINT, NOW).value).toBe('1 warning, orange')
    // the fill is the level in force
    expect(warningsBadge(facts([FOG, { ...THUNDER, onsetHours: 2 }]), POINT, NOW).fill).toBe(LEVEL_FILLS[1])
    // announced alone keeps its form
    expect(warningsBadge(facts([{ ...THUNDER, onsetHours: 2 }]), POINT, NOW).value).toBe('1 announced, red')
    // the clock moves it in force: two hours on, the red one is the count
    expect(warningsBadge(facts([FOG, { ...THUNDER, onsetHours: 2, endHours: 8 }]), POINT, NOW + 2 * 3_600_000).value).toBe('2 warnings, red')
  })

  it('writes a level DWD gives none of as `level n/a` in the value, so that the longest value, with a higher level announced after it, is not cut', () => {
    const unknown = Array.from({ length: 12 }, (_, index) => ({ ...FOG, alert_id: `u-${index}`, severity: 'Unknown' }))
    const badge = warningsBadge(facts([...unknown, { ...THUNDER, severity: 'Extreme', onsetHours: 2 }]), POINT, NOW)

    expect(badge.value).toBe('12 warnings, level n/a · dark red announced')
    expect(badge.value.length).toBeLessThanOrEqual(MAX_BADGE_VALUE)
    // drawn whole, not cut with an ellipsis
    expect(badgeSvg(badge)).toContain('>12 warnings, level n/a · dark red announced</text>')
    // and the description keeps the long words
    expect(badge.desc).toContain('The highest level in force: the level is not given.')
    // announced alone, with no level: `level n/a` too, and the description says the long words
    const announcedUnknown = warningsBadge(facts([{ ...FOG, severity: 'Unknown', onsetHours: 2 }]), POINT, NOW)
    expect(announcedUnknown.value).toBe('1 announced, level n/a')
    expect(announcedUnknown.desc).toContain('The highest level announced: the level is not given.')
    // the most that a value can be: three digits of warnings of no level and a dark red announced
    const longest = warningsBadge(facts([...Array.from({ length: 100 }, (_, index) => ({ ...FOG, alert_id: `u-${index}`, severity: 'Unknown' })), { ...THUNDER, severity: 'Extreme', onsetHours: 2 }]), POINT, NOW)
    expect(longest.value).toBe('100 warnings, level n/a · dark red announced')
    expect(longest.value.length).toBeLessThanOrEqual(MAX_BADGE_VALUE)
    expect(badgeSvg(longest)).not.toContain('…')
  })

  it('draws a level of every kind in its colour and with its own word', () => {
    const word = (severity: string) => warningsBadge(facts([{ ...FOG, severity }]), POINT, NOW).value
    expect(word('Minor')).toBe('1 warning, yellow')
    expect(word('Moderate')).toBe('1 warning, orange')
    expect(word('Severe')).toBe('1 warning, red')
    expect(word('Extreme')).toBe('1 warning, dark red')
    expect(word('Unknown')).toBe('1 warning, level n/a')
  })

  it('has the issue\'s time and DWD\'s credit line and licence in the description', () => {
    const { desc } = warningsBadge(facts([FOG]), POINT, NOW)

    expect(desc).toContain('DWD last issued a warning at 2026-12-01 11:45 UTC.')
    expect(desc.endsWith('Source: Deutscher Wetterdienst (Creative Commons Attribution 4.0 International).')).toBe(true)
  })

  it('leaves the credit out where the answer has none, and does not invent an issue time', () => {
    const bare = { ...facts([FOG]), credit: null, issuedAt: null }
    const { desc } = warningsBadge(bare, POINT, NOW)

    expect(desc).not.toContain('Source')
    expect(desc).not.toContain('last issued')
  })
})

describe('outsideBadge and failureBadge', () => {
  it('says that DWD\'s warnings cover Germany only, in blue', () => {
    expect(outsideBadge({ latitude: 48.85, longitude: 2.35 })).toEqual({
      label: 'DWD · 48.85, 2.35',
      value: 'Germany only',
      fill: BADGE_FILLS.info,
      desc: 'DWD\'s warnings cover Germany only. No warnings source covers the point 48.85, 2.35.',
    })
  })

  it('is grey, and names no place', () => {
    expect(failureBadge('unavailable', 'later')).toEqual({ label: 'DWD warnings', value: 'unavailable', fill: BADGE_FILLS.failure, desc: 'later' })
  })
})

describe('the colours', () => {
  const FILLS = [BADGE_FILLS.clear, BADGE_FILLS.info, BADGE_FILLS.failure, ...Object.values(LEVEL_FILLS)]

  it.each(FILLS)('read at 4.5:1 or better in the ink chosen for %s (WCAG 1.4.3)', (fill) => {
    expect(contrastRatio(inkOn(fill), fill)).toBeGreaterThanOrEqual(4.5)
  })

  it('reads the white of the label on its dark grey at 4.5:1 or better', () => {
    const label = /<rect width="\d+" height="20" fill="(#[0-9a-f]{6})"/.exec(badgeSvg(warningsBadge(facts([]), POINT, NOW)))![1]!
    expect(contrastRatio('#ffffff', label)).toBeGreaterThanOrEqual(4.5)
  })

  it('keeps a badge apart from a page of either colour: the lightest and the darkest part are each 1.5:1 or better from white and from the page\'s black', () => {
    // the edges of the badge meet the page: a part nearer white than 1.2:1 would vanish on a light page, one nearer black on a dark one
    for (const fill of FILLS) {
      expect(contrastRatio(fill, '#ffffff'), fill).toBeGreaterThan(1.1)
      expect(contrastRatio(fill, '#0d1117'), fill).toBeGreaterThan(2)
    }
  })

  it('has DWD\'s colours of the levels of the profile, as the map draws them, but for the red of level 3, a shade darker so that white reads on it at 4.5:1', () => {
    expect([1, 2, 3, 4].map(level => LEVEL_FILLS[level as 1])).toEqual(['#ffeb3b', '#fb8c00', '#d32f2f', '#880e4f'])
    expect(LEVEL_FILLS[1]).toBe(LEVEL_STYLES[1].fill)
    expect(LEVEL_FILLS[2]).toBe(LEVEL_STYLES[2].fill)
    expect(LEVEL_FILLS[4]).toBe(LEVEL_STYLES[4].fill)
    expect(LEVEL_FILLS.preliminary).toBe(LEVEL_STYLES.preliminary.fill)
    // still DWD's red: the same hue to within a few degrees
    expect(contrastRatio(LEVEL_FILLS[3], LEVEL_STYLES[3].fill)).toBeLessThan(1.3)
  })
})

describe('badgeSvg', () => {
  const badge = warningsBadge(facts([THUNDER]), POINT, NOW)

  it('is 20 px high, as a badge of shields.io is, with the label on dark grey and the value on its colour', () => {
    const svg = badgeSvg(badge)

    expect(svg).toMatch(/^<svg xmlns="http:\/\/www\.w3\.org\/2000\/svg" width="\d+" height="20" viewBox="0 0 \d+ 20" role="img" aria-labelledby="title desc">/)
    expect(svg).toContain(`fill="${LEVEL_FILLS[3]}"`)
    expect(wellFormed(svg)).toBe(true)
  })

  it('says its words in the text, in the title and in the description, the title holding the words that are seen', () => {
    const svg = badgeSvg(badge)

    expect(svg).toContain('>DWD · 53.55, 9.99</text>')
    expect(svg).toContain('>1 warning, red</text>')
    expect(svg).toContain('<title id="title">DWD · 53.55, 9.99: 1 warning, red</title>')
    expect(svg).toContain('<desc id="desc">DWD has 1 warning for the point 53.55, 9.99')
  })

  it('takes nothing from the page: no media query, no script, no image, no link', () => {
    const svg = badgeSvg(badge)

    expect(svg).not.toContain('prefers-color-scheme')
    expect(svg).not.toMatch(/<(script|image|a|foreignObject|style)\b/)
  })

  it('sets the width of both texts, and the badge is as wide as they and their space', () => {
    const svg = badgeSvg(badge)
    const [labelLength, valueLength] = [...svg.matchAll(/textLength="(\d+)"/g)].map(match => Number(match[1]))

    expect(labelLength).toBe(badgeTextWidth('DWD · 53.55, 9.99'))
    expect(valueLength).toBe(badgeTextWidth('1 warning, red'))
    expect(svg).toContain(`width="${labelLength! + valueLength! + 24}"`)
  })

  it('is wider for more text and narrower for narrow letters', () => {
    expect(badgeTextWidth('mmmm')).toBeGreaterThan(badgeTextWidth('iiii'))
    expect(badgeTextWidth('no warnings')).toBeLessThan(badgeTextWidth('no warnings, but more'))
    expect(badgeTextWidth('')).toBe(0)
    // a wide character of another script takes a full em
    expect(badgeTextWidth('語')).toBe(11)
  })

  it('keeps the width of a badge with the longest label and value below 900 px', () => {
    const wide = badgeSvg({ label: 'W'.repeat(60), value: 'W'.repeat(60), fill: '#d32f2f', desc: 'd' })

    expect(Number(/ width="(\d+)"/.exec(wide)![1])).toBeLessThan(900)
    expect(wide).toContain('…')
  })

  it('escapes what it is given and leaves out what XML does not allow, in every place', () => {
    const hostile = '</text><script>alert(1)</script>&"\'\u0001￾'
    const svg = badgeSvg({ label: hostile, value: hostile, fill: '#e53935', desc: hostile })

    expect(svg).not.toContain('<script')
    expect(svg).not.toContain('\u0001')
    expect(svg).not.toContain('￾')
    expect(svg.match(/&lt;script&gt;/g)).toHaveLength(5)
    expect(wellFormed(svg)).toBe(true)
  })
})

describe('a point in DWD\'s coastal waters (GH-4589)', () => {
  const NEAR_GALE = ALERTS[3]!
  /** A point in the water of the Ostfriesische Küste, and one on its coast, Norddeich, which is land */
  const OSTFRIESISCHE = { latitude: 53.75, longitude: 7.4 }
  const NORDDEICH = { latitude: 53.6247, longitude: 7.1608 }
  const seaWarning = (alert_id: string, id: string, name: string) => ({ ...NEAR_GALE, alert_id, area_names: [name], warncell_ids: [id] })
  /** What the two reads of the route make of a point: the point's own and the area's by its warn cell */
  const read = (point: typeof ALERTS, ...areas: Array<[string, typeof ALERTS]>) =>
    withCoastalWaters(facts(point), areas.map(([id, warnings]) => ({ id, facts: facts(warnings) })))

  it('is told by DWD\'s outline, not by the zone: Europe/Berlin at the Ostfriesische Küste is the area\'s water, and Norddeich on its shore is land', () => {
    expect(coastalAreasOf(OSTFRIESISCHE).map(area => area.name)).toEqual(['Ostfriesische Küste'])
    expect(coastalAreasOf(NORDDEICH)).toEqual([])
    expect(pointZone(OSTFRIESISCHE)).toBe('coast')
    expect(pointZone(NORDDEICH)).toBe('germany')
    // a place with no point, and one with a name too (which the backend matches by name and polygon both), has no area
    expect(coastalAreasOf({ name: 'Ostfriesische Küste' })).toEqual([])
    expect(coastalAreasOf({ ...OSTFRIESISCHE, name: 'Ostfriesische Küste' })).toEqual([])
  })

  it('is matched to the warnings of its area: a warning with no polygon, issued for the Ostfriesische Küste, is counted for a point in it', () => {
    const badge = warningsBadge(read([], ['501000001', [NEAR_GALE]]), OSTFRIESISCHE, NOW)

    expect(badge).toMatchObject({ value: '1 warning, yellow', fill: LEVEL_FILLS[1] })
    expect(badge.desc).toContain('near gale (level 1)')
    expect(badge.desc).toContain('the coastal water Ostfriesische Küste')
    expect(badge.desc).not.toContain('are not matched to a point')
  })

  it('is green where its area has no warning in force, though other warnings with no polygon are: the point read is told by the area\'s own', () => {
    const covered = { ...read([], ['501000001', []]), unmatched: 6 }
    const badge = warningsBadge(covered, OSTFRIESISCHE, NOW)

    expect(badge).toMatchObject({ value: 'no warnings', fill: BADGE_FILLS.clear })
    expect(badge.desc).toContain('DWD\'s outline of the coastal water Ostfriesische Küste')
  })

  it('is never green where the warnings of its area were not read: blue "none found", and no all-clear', () => {
    for (const unread of [facts([]), read([], ['501000002', []]), { ...facts([]), unmatched: 0 }]) {
      const badge = warningsBadge(unread, OSTFRIESISCHE, NOW)

      expect(badge).toMatchObject({ value: 'none found', fill: BADGE_FILLS.info })
      expect(badge.desc).toContain('whose warnings name only the area (no polygon) and were not read for it')
      expect(badge.desc).toContain('no all-clear')
    }
  })

  it('needs every area it is in: a corner of three areas is green only where the facts hold all three', () => {
    const corner = { latitude: 54, longitude: 7.925 }
    expect(coastalAreasOf(corner)).toHaveLength(3)

    expect(warningsBadge(read([], ['501000001', []], ['501000002', []]), corner, NOW).value).toBe('none found')
    const all = read([], ['501000001', []], ['501000002', []], ['501000003', []])
    expect(warningsBadge(all, corner, NOW).value).toBe('no warnings')
    expect(warningsBadge(all, corner, NOW).desc).toContain('the coastal waters Ostfriesische Küste and Helgoland and Elbe-/Wesermündung')
    // the warning of one of them is counted
    const one = read([], ['501000001', []], ['501000002', [seaWarning('x.2', '501000002', 'Helgoland')]], ['501000003', []])
    expect(warningsBadge(one, corner, NOW).value).toBe('1 warning, yellow')
  })

  it('counts the warning of a point and the warnings of its area together, a warning both name once', () => {
    const both = read([WIND], ['501000001', [NEAR_GALE, { ...WIND, warncell_ids: ['501000001'] }]])

    expect(both.warnings.map(warning => warning.event).sort()).toEqual(['near gale', 'wind gusts'])
    expect(warningsBadge(both, OSTFRIESISCHE, NOW).value).toBe('2 warnings, orange')
  })

  it('counts a warning once that is issued for two areas the point is in: one message with two warn cells is read by each', () => {
    const corner = { latitude: 54, longitude: 7.925 }
    const twoCells = { ...NEAR_GALE, area_names: ['Ostfriesische Küste', 'Helgoland'], warncell_ids: ['501000001', '501000002'] }
    const merged = read([], ['501000001', [twoCells]], ['501000002', [twoCells]], ['501000003', []])

    expect(merged.warnings).toHaveLength(1)
    expect(warningsBadge(merged, corner, NOW).value).toBe('1 warning, yellow')
  })

  it('never takes a warning with no alert_id for another\'s: the stand-in id of the first warning of every answer is the same, and no warning is dropped by it', () => {
    const noId = { ...THUNDER, alert_id: '' }
    const [kept] = facts([noId]).warnings
    expect(kept).toMatchObject({ id: 'alert-0', identified: false })
    expect(facts([THUNDER]).warnings[0]).toMatchObject({ identified: true, id: THUNDER.alert_id })

    const merged = read([noId], ['501000001', [{ ...NEAR_GALE, alert_id: '' }]])

    expect(merged.warnings.map(warning => warning.event).sort()).toEqual(['near gale', 'thunderstorm'])
    expect(warningsBadge(merged, OSTFRIESISCHE, NOW).value).toBe('2 warnings, red')
  })

  it('takes only the warnings of the area that have no polygon: the polygon of the others is the point\'s read to judge', () => {
    // a warning that has a polygon and lists the area's cell, which does not hold the point: the point's read did not find it, so it is not the point's
    const merged = read([], ['501000001', [{ ...WIND, warncell_ids: ['501000001'] }, NEAR_GALE]])

    expect(merged.warnings.map(warning => warning.event)).toEqual(['near gale'])
  })

  it('is not whole where one of its reads is not, and names the areas it holds', () => {
    const incomplete = { ...facts([]), complete: false }
    const merged = withCoastalWaters(facts([]), [{ id: '501000001', facts: incomplete }, { id: '501000003', facts: facts([]) }])

    expect(merged.complete).toBe(false)
    expect(merged.coastal).toEqual(['501000001', '501000003'])
    expect(withCoastalWaters({ ...facts([]), complete: false }, []).complete).toBe(false)
    expect(facts([]).coastal).toEqual([])
  })

  it.each([
    ['54.002, 7.498, just south of the area of Helgoland', 54.002, 7.498],
    ['54.4, 7.898, just north of it', 54.4, 7.898],
  ])('leaves water outside every outline, %s, to the zone of the lookup: Europe/Berlin there, so the land rule', (_name, latitude, longitude) => {
    expect(coastalAreasOf({ latitude, longitude })).toEqual([])
    expect(zoneOfPosition(latitude, longitude)).toBe('Europe/Berlin')
    expect(pointZone({ latitude, longitude })).toBe('germany')
    expect(warningsBadge({ ...facts([]), unmatched: 6 }, { latitude, longitude }, NOW).value).toBe('no warnings')
  })

  it.each([
    ['Baltrum', 53.7306, 7.3714, '501000001'],
    ['Vitte on Hiddensee', 54.5617, 13.1136, '501000007'],
    ['Scharhörn', 53.96, 8.43, '501000003'],
  ])('reads the island town of %s, which DWD\'s outline does not cut out, as in the water: the limit of the outlines, towards more warnings', (_name, latitude, longitude, id) => {
    expect(coastalAreasOf({ latitude, longitude }).map(area => area.id)).toEqual([id])
    expect(pointZone({ latitude, longitude })).toBe('coast')
  })

  it('leaves a town on the coast on the land rule: green, and its warnings with no polygon are not counted for it', () => {
    const badge = warningsBadge({ ...facts([]), unmatched: 6 }, NORDDEICH, NOW)

    expect(badge).toMatchObject({ value: 'no warnings', fill: BADGE_FILLS.clear })
    expect(badge.desc).toContain('Warnings that name only an area (the sea, a coast) are not matched to a point.')
    expect(warningsBadge(facts([NEAR_GALE]), NORDDEICH, NOW).value).toBe('1 warning, yellow')
  })

  it('leaves the open sea as it was: blue where a warning with no polygon is in force, green where none is', () => {
    expect(warningsBadge({ ...facts([]), unmatched: 2 }, SEA, NOW)).toMatchObject({ value: 'none found', fill: BADGE_FILLS.info })
    expect(warningsBadge({ ...facts([]), unmatched: 0 }, SEA, NOW).value).toBe('no warnings')
  })

  it('knows the warn cell of every area: the same ids as the warnings carry', () => {
    const ids = ['501000001', '501000002', '501000003', '501000004', '501000005', '501000006', '501000007', '501000008']
    expect(ids.every(id => coastalWatersAt(54, 7.925).concat(coastalWatersAt(53.85, 9.0), coastalWatersAt(54.7, 8.0), coastalWatersAt(54.6, 10.4), coastalWatersAt(54.3, 12.0), coastalWatersAt(54.6, 14.0)).some(area => area.id === id))).toBe(true)
  })
})
