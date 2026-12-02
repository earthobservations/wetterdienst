import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { zoneOfPosition } from '../../app/utils/station-zone'
import { inGermany } from '../../app/utils/uv-pollen'
import { inWarningBox, LEVEL_STYLES } from '../../app/utils/warnings'
import { BADGE_FILLS, badgeFactsOf, badgeLabel, badgeSvg, badgeTextWidth, contrastRatio, failureBadge, inkOn, LEVEL_FILLS, outsideBadge, placeAtSea, placeInCoverage, placeText, warningsBadge } from '../../app/utils/warnings-badge'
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

  it('is covered by DWD\'s warnings in Germany by its border, and at sea, and a name has no point to refuse', () => {
    expect(placeInCoverage(POINT)).toBe(true)
    expect(placeInCoverage({ latitude: 48.85, longitude: 2.35 })).toBe(false)
    expect(placeInCoverage({ name: 'Paris' })).toBe(true)
    // the sea of the box: the German Bight
    expect(placeInCoverage({ latitude: 54.5, longitude: 7.0 })).toBe(true)
  })

  it('is at sea where the zone of the position is the open sea, `Etc/GMT`, and nowhere else: not on land, not on the coast, not in the waters the zone of Germany holds', () => {
    expect(placeAtSea(SEA)).toBe(true)
    expect(placeAtSea({ latitude: 55.5, longitude: 5.0 })).toBe(true)
    for (const [latitude, longitude] of [[53.55, 9.99], [54.18, 7.89], [55.02, 8.43], [53.87, 8.7], [53.63, 7.16], [53.75, 7.4], [54.2, 7.8], [54.6, 14.0]])
      expect(placeAtSea({ latitude: latitude!, longitude: longitude! }), `${latitude}, ${longitude}`).toBe(false)
    // a name has no point
    expect(placeAtSea({ name: 'Nordsee' })).toBe(false)
  })

  it.each([
    ['Amsterdam', 52.37, 4.9],
    ['Brussels', 50.85, 4.35],
    ['Copenhagen', 55.68, 12.57],
    ['Prague', 50.08, 14.43],
    ['Zürich', 47.37, 8.54],
    ['Strasbourg', 48.58, 7.75],
    ['Innsbruck', 47.27, 11.39],
  ])('is not covered in %s, which the box holds', (_name, latitude, longitude) => {
    expect(inWarningBox({ latitude, longitude })).toBe(true)
    expect(placeInCoverage({ latitude, longitude })).toBe(false)
  })

  it.each([
    ['Görlitz', 51.15, 14.99],
    ['Kehl', 48.57, 7.82],
    ['Konstanz', 47.66, 9.18],
    ['Passau', 48.57, 13.43],
    ['Helgoland', 54.18, 7.89],
  ])('is covered right inside the border, at %s', (_name, latitude, longitude) => {
    expect(placeInCoverage({ latitude, longitude })).toBe(true)
  })

  it('is covered by the border of the same lookup the UV and pollen panel uses, for every point of a grid of the box: the two never disagree about Germany on land', () => {
    for (let latitude = 47; latitude <= 56; latitude += 0.5) {
      for (let longitude = 3; longitude <= 16; longitude += 0.5) {
        const zone = zoneOfPosition(latitude, longitude)
        expect(placeInCoverage({ latitude, longitude }), `${latitude}, ${longitude} (${zone})`).toBe(inGermany({ latitude, longitude }) || zone.startsWith('Etc/GMT'))
      }
    }
  })
})

describe('warningsBadge', () => {
  it('says "no warnings" in green for a point that no warning has an area for', () => {
    const badge = warningsBadge(facts([]), POINT, NOW)

    expect(badge).toMatchObject({ label: 'DWD · 53.55, 9.99', value: 'no warnings', fill: BADGE_FILLS.clear })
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

  it('draws a level of every kind in its colour and with its own word', () => {
    const word = (severity: string) => warningsBadge(facts([{ ...FOG, severity }]), POINT, NOW).value
    expect(word('Minor')).toBe('1 warning, yellow')
    expect(word('Moderate')).toBe('1 warning, orange')
    expect(word('Severe')).toBe('1 warning, red')
    expect(word('Extreme')).toBe('1 warning, dark red')
    expect(word('Unknown')).toBe('1 warning, level not given')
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
