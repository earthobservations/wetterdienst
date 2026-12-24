import type { Reading } from '../../app/utils/answers'
import type { Provider } from '../../shared/types/api'
import { DateTime } from 'luxon'
import { describe, expect, it } from 'vitest'
import {
  beaufort,
  dayWindow,
  hourlyNetworks,
  hourlyTemperatureIn,
  lastSeason,
  mapLimited,
  RAIN_AMOUNT,
  RAIN_CHANCE,
  rainTomorrow,
  sameDayLastYear,
  windOnDay,
} from '../../app/utils/answers'
import { run10382Values } from '../helpers/mosmix-run'

// The answers of the home page's questions are worked out from what the backend answers, and say nothing the
// data does not: these hold each to a few readings whose answer is known by hand.

const BERLIN = 'Europe/Berlin'
const NOW = DateTime.fromISO('2026-10-29T10:00:00', { zone: BERLIN })

/** MOSMIX's hourly readings from `from` on (UTC), the value at a full hour being the hour before it */
function hourly(parameter: string, from: string, values: number[]): Reading[] {
  const start = DateTime.fromISO(from, { zone: 'utc' })
  return values.map((value, index) => ({ parameter, timestamp: start.plus({ hours: index }).toISO()!, value }))
}

describe('will it rain tomorrow', () => {
  // tomorrow in Berlin is 30 October, 23:00 UTC on the 29th to 23:00 UTC on the 30th; its first hour's reading is at 00:00 UTC
  const dry = () => hourly(RAIN_AMOUNT, '2026-10-29T12:00:00Z', Array.from<number>({ length: 48 }).fill(0))

  it('keeps the second decimal of a total under 0.1 (GH-4870)', () => {
    const drizzle = dry().map(reading => reading.timestamp.startsWith('2026-10-30T14:00') || reading.timestamp.startsWith('2026-10-30T15:00') ? { ...reading, value: 0.02 } : reading)
    expect(rainTomorrow(drizzle, BERLIN, NOW)!.total).toBe(0.04)
  })

  it('says no for a dry day, and the hours of the day in the place\'s time', () => {
    const answer = rainTomorrow(dry(), BERLIN, NOW)!
    expect(answer.verdict).toBe('no')
    expect(answer.day).toBe('2026-10-30')
    expect(answer.total).toBe(0)
    expect(answer.hours).toHaveLength(24)
    expect(answer.hours[0]!.label).toBe('00')
    expect(answer.wettest).toBeNull()
    expect(answer.maxChance).toBeNull()
  })

  it('says yes for a millimetre, and names the wettest hour', () => {
    const readings = dry().map(reading => reading.timestamp.startsWith('2026-10-30T14:00') ? { ...reading, value: 0.8 } : reading.timestamp.startsWith('2026-10-30T15:00') ? { ...reading, value: 0.4 } : reading)
    const answer = rainTomorrow(readings, BERLIN, NOW)!
    expect(answer.verdict).toBe('yes')
    expect(answer.total).toBe(1.2)
    expect(answer.wetHours).toBe(2)
    // 14:00 UTC is 15:00 in Berlin and closes the hour from 14:00
    expect(answer.wettest).toEqual({ hour: 14, amount: 0.8 })
  })

  it('says maybe for a little rain, and for a fair chance of it', () => {
    const little = dry().map(reading => reading.timestamp.startsWith('2026-10-30T10:00') ? { ...reading, value: 0.3 } : reading)
    expect(rainTomorrow(little, BERLIN, NOW)!.verdict).toBe('maybe')
    const chance = [...dry(), ...hourly(RAIN_CHANCE, '2026-10-30T00:00:00Z', [0.1, 0.4, 0.2])]
    const answer = rainTomorrow(chance, BERLIN, NOW)!
    expect(answer.verdict).toBe('maybe')
    expect(answer.maxChance).toBe(0.4)
  })

  it('takes the rain of a late day from the 6, 12 and 24 hour totals where the hourly amounts are 0.0, as the day rows do (GH-4175)', () => {
    // 10382, the run of 2026-11-17 03 UTC: on the 25th the hourly amounts are all 0.0 and DWD's 12 hour totals have 1.2 mm
    const run = run10382Values().map(value => ({ parameter: value.parameter, timestamp: value.timestamp, value: value.value }))
    const late = DateTime.fromISO('2026-11-24T10:00:00', { zone: BERLIN })
    const hourlyOnly = rainTomorrow(run.filter(reading => reading.parameter === RAIN_AMOUNT), BERLIN, late)!
    expect(hourlyOnly.verdict).toBe('no')
    const answer = rainTomorrow(run, BERLIN, late)!
    expect(answer.day).toBe('2026-11-25')
    expect(answer.verdict).toBe('yes')
    expect(answer.total).toBe(1.2)
    // the hours of a total are not wet hours of their own, and no hour is the wettest
    expect(answer.wetHours).toBe(0)
    expect(answer.wettest).toBeNull()
    expect(answer.hours).toHaveLength(24)
  })

  it('gives no answer where the forecast does not reach most of the day', () => {
    expect(rainTomorrow(hourly(RAIN_AMOUNT, '2026-10-29T12:00:00Z', Array.from<number>({ length: 20 }).fill(0)), BERLIN, NOW)).toBeNull()
  })
})

/** Monthly means of June, July and August from `first` to `last`, each summer `base(year)` */
function summers(first: number, last: number, base: (year: number) => number): Reading[] {
  return Array.from({ length: last - first + 1 }, (_, index) => first + index).flatMap(year => [6, 7, 8].map(month => ({
    parameter: 'temperature_air_mean_2m',
    timestamp: `${year}-0${month}-01T00:00:00.000000+00:00`,
    value: base(year),
  })))
}

/** The question the chip always asked: the last summer against the newest normal (1991 to 2020 in 2026) */
const lastSummer = (readings: Reading[], now: DateTime, unit?: string) => lastSeason(readings, now, { season: 'summer', normal: '1991-2020' }, unit)

describe('was last summer warmer than usual', () => {
  it('compares the last complete summer with 1991 to 2020', () => {
    const readings = summers(1986, 2026, year => year === 2026 ? 18 : 16)
    const answer = lastSummer(readings, NOW)!
    expect(answer.year).toBe(2026)
    expect(answer.normal).toBe(16)
    expect([answer.normalFrom, answer.normalTo]).toEqual([1991, 2020])
    expect(answer.anomaly).toBe(2)
    expect(answer.verdict).toBe('warmer')
    expect(answer.rank).toBe(1)
    expect(answer.seasons).toBe(41)
    expect(answer.bars.at(-1)).toMatchObject({ label: '2026', value: 2, highlight: true })
  })

  it('does not count a summer that is not over, or one with a month missing', () => {
    const july = DateTime.fromISO('2026-07-15T12:00:00', { zone: BERLIN })
    expect(lastSummer(summers(1986, 2026, () => 16), july)!.year).toBe(2025)
    const gap = summers(1986, 2026, () => 16).filter(reading => !reading.timestamp.startsWith('2026-07'))
    expect(lastSummer(gap, NOW)!.year).toBe(2025)
  })

  it('calls half a degree either way usual, and below it cooler', () => {
    expect(lastSummer(summers(1986, 2026, year => year === 2026 ? 16.4 : 16), NOW)!.verdict).toBe('usual')
    expect(lastSummer(summers(1986, 2026, year => year === 2026 ? 15.2 : 16), NOW)!.verdict).toBe('cooler')
  })

  it('compares with the record before it where 1991 to 2020 is not covered, and gives no answer for a short one', () => {
    const answer = lastSummer(summers(2005, 2026, () => 16), NOW)!
    expect([answer.normalFrom, answer.normalTo]).toEqual([2005, 2025])
    expect(lastSummer(summers(2020, 2026, () => 16), NOW)).toBeNull()
  })
})

describe('how windy was it on a day', () => {
  function days(gusts: Record<string, number>, means: Record<string, number> = {}): Reading[] {
    return [
      ...Object.entries(gusts).map(([day, value]) => ({ parameter: 'wind_gust_max', timestamp: `${day}T00:00:00+00:00`, value })),
      ...Object.entries(means).map(([day, value]) => ({ parameter: 'wind_speed_mean', timestamp: `${day}T00:00:00+00:00`, value })),
    ]
  }

  it('knows the Beaufort scale at its edges', () => {
    expect([0, 0.3, 3.3, 3.4, 10.8, 17.1, 17.2, 32.7, 40].map(beaufort)).toEqual([0, 1, 2, 3, 6, 7, 8, 12, 12])
  })

  it('judges a day by its strongest gust, and against the days around it', () => {
    const answer = windOnDay(days({ '2025-12-25': 12, '2025-12-26': 22, '2025-12-27': 9 }, { '2025-12-26': 9.5 }), '2025-12-26')!
    expect(answer.verdict).toBe('stormy')
    expect(answer.gustBeaufort).toBe(9)
    expect(answer.beaufort).toBe(5)
    expect([answer.stronger, answer.around]).toEqual([0, 2])
    expect(answer.bars.map(bar => bar.highlight)).toEqual([false, true, false])
    expect(answer.barsAreGusts).toBe(true)
  })

  it('judges by the mean where no gust is published, and gives no answer for a day without readings', () => {
    const answer = windOnDay(days({}, { '2025-12-26': 3 }), '2025-12-26')!
    expect(answer.verdict).toBe('calm')
    expect(answer.barsAreGusts).toBe(false)
    expect(windOnDay(days({ '2025-12-25': 12 }), '2025-12-26')).toBeNull()
  })

  it('means the same date last year, and fetches no day of the future', () => {
    expect(sameDayLastYear(NOW)).toBe('2025-10-29')
    expect(sameDayLastYear(DateTime.fromISO('2026-12-28T09:00:00'))).toBe('2025-12-28')
    expect(sameDayLastYear(DateTime.fromISO('2027-01-01T00:30:00'))).toBe('2026-01-01')
    expect(dayWindow('2025-12-26', NOW)).toEqual({ from: '2025-12-19', to: '2026-01-02' })
    expect(dayWindow('2026-10-27', NOW)).toEqual({ from: '2026-10-20', to: '2026-10-28' })
  })

  it('has no 29 February last year, and takes the day before it: 28 February', () => {
    // 2028 is a leap year, the year before it is not: today's 29 February has no date a year ago
    expect(sameDayLastYear(DateTime.fromISO('2028-02-29T12:00:00', { zone: BERLIN }))).toBe('2027-02-28')
    // the day after a leap day is a plain date; and a 29 February that did exist last year (2028 asked in 2029) is not asked for
    expect(sameDayLastYear(DateTime.fromISO('2028-03-01T12:00:00', { zone: BERLIN }))).toBe('2027-03-01')
    expect(sameDayLastYear(DateTime.fromISO('2029-02-28T12:00:00', { zone: BERLIN }))).toBe('2028-02-28')
    expect(sameDayLastYear(DateTime.fromISO('2029-03-01T12:00:00', { zone: BERLIN }))).toBe('2028-03-01')
    // it is a day the question can ask about: a day before today
    for (const now of ['2028-02-29T00:05:00', '2026-11-22T23:59:00', '2027-03-01T08:00:00'])
      expect(sameDayLastYear(DateTime.fromISO(now, { zone: BERLIN })) < DateTime.fromISO(now, { zone: BERLIN }).toISODate()!).toBe(true)
  })
})

describe('where can I download hourly temperatures', () => {
  const network = (name: string, kind: Provider['networks'][number]['kind']) => ({
    network: name,
    kind,
    url: '',
    copyright: '',
    auth: false,
    configured: true,
    date_required: false,
    parameters: 1,
  })

  it('asks only the measurement networks: the list of providers does not say which have an hourly resolution', () => {
    const providers = [
      { provider: 'dwd', networks: [network('observation', 'observation'), network('mosmix', 'forecast'), network('radar', 'radar')] },
      { provider: 'aemet', networks: [network('observation', 'observation')] },
    ] as unknown as Provider[]
    expect(hourlyNetworks(providers).map(({ provider, network }) => `${provider.provider}/${network}`)).toEqual(['dwd/observation', 'aemet/observation'])
  })

  it('finds the hourly air temperature, the dataset named for it first', () => {
    const parameter = (name: string) => ({ name, name_original: name, unit_type: 'temperature', unit: 'degree_celsius', unit_source: undefined, description: '' })
    expect(hourlyTemperatureIn({
      hourly: {
        description: null,
        datasets: {
          moisture: { description: null, parameters: [parameter('temperature_air_2m')] },
          temperature_air: { description: null, parameters: [parameter('temperature_air_2m')] },
        },
      },
    } as any)).toEqual({ dataset: 'temperature_air', parameter: 'temperature_air_2m' })
    expect(hourlyTemperatureIn({ hourly: { description: null, datasets: { data: { description: null, parameters: [parameter('temperature_air_mean_2m')] } } } } as any))
      .toEqual({ dataset: 'data', parameter: 'temperature_air_mean_2m' })
    expect(hourlyTemperatureIn({ daily: { description: null, datasets: {} } } as any)).toBeNull()
  })
})

describe('the coverages the download question asks for', () => {
  it('are asked for a few at a time, and the results come back in the order of the networks', async () => {
    let underWay = 0
    let most = 0
    const results = await mapLimited(Array.from({ length: 27 }, (_, index) => index), 4, async (item) => {
      underWay++
      most = Math.max(most, underWay)
      await new Promise(resolve => setTimeout(resolve, item % 3))
      underWay--
      return item * 2
    })

    expect(most).toBe(4)
    expect(results).toEqual(Array.from({ length: 27 }, (_, index) => index * 2))
  })

  it('answer nothing for no network, and no more at once than there are', async () => {
    expect(await mapLimited([], 4, async () => 1)).toEqual([])
    expect(await mapLimited(['a'], 4, async item => item)).toEqual(['a'])
  })
})

// The units the app settings choose (GH-3980): the same weather, written in each unit, gets the same verdict, and the
// numbers and the unit it says are those of the answer
describe('the answers in the unit of the settings', () => {
  const fahrenheit = (celsius: number) => celsius * 1.8 + 32

  describe('was last summer warmer than usual', () => {
    const inFahrenheit = (readings: Reading[]) => readings.map(reading => ({ ...reading, value: reading.value === null ? null : fahrenheit(reading.value) }))
    const inKelvin = (readings: Reading[]) => readings.map(reading => ({ ...reading, value: reading.value === null ? null : reading.value + 273.15 }))

    it.each([
      ['warmer', 18],
      ['warmer', 16.5],
      ['usual', 16.4],
      ['usual', 15.6],
      ['cooler', 15.4],
      ['cooler', 15.2],
    ])('says %s for a summer of %d degrees against 16 in degrees Celsius, Fahrenheit and Kelvin', (verdict, summer) => {
      const celsius = summers(1986, 2026, year => year === 2026 ? summer : 16)
      const answers = [lastSummer(celsius, NOW), lastSummer(inFahrenheit(celsius), NOW, '°F'), lastSummer(inKelvin(celsius), NOW, 'K')]
      expect(answers.map(answer => answer!.verdict)).toEqual([verdict, verdict, verdict])
      expect(answers.map(answer => answer!.unit)).toEqual(['°C', '°F', 'K'])
    })

    it('writes the temperatures in the unit and the difference as degrees of it, not as a temperature', () => {
      const celsius = summers(1986, 2026, year => year === 2026 ? 18 : 16)
      const answer = lastSummer(inFahrenheit(celsius), NOW, '°F')!
      // 18 °C is 64.4 °F, 16 °C is 60.8 °F: 2 K are 3.6 degrees Fahrenheit
      expect([answer.mean, answer.normal, answer.anomaly]).toEqual([64.4, 60.8, 3.6])
      expect(answer.bars.at(-1)!.value).toBe(3.6)
      // the same summers in the same order, whatever the unit
      expect(answer.rank).toBe(1)
      expect(answer.seasons).toBe(41)
      const kelvin = lastSummer(inKelvin(celsius), NOW, 'K')!
      expect([kelvin.mean, kelvin.normal, kelvin.anomaly]).toEqual([291.2, 289.2, 2])
    })
  })

  describe('will it rain tomorrow', () => {
    const dry = () => hourly(RAIN_AMOUNT, '2026-10-29T12:00:00Z', Array.from<number>({ length: 48 }).fill(0))
    const withHour = (readings: Reading[], at: string, value: number) => readings.map(reading => reading.timestamp.startsWith(at) ? { ...reading, value } : reading)

    it('says the same in millimetres and in litres per square metre, and writes the unit of the answer', () => {
      const readings = withHour(withHour(dry(), '2026-10-30T14:00', 0.8), '2026-10-30T15:00', 0.4)
      const metric = rainTomorrow(readings, BERLIN, NOW, { precipitation: 'mm' })!
      const litres = rainTomorrow(readings, BERLIN, NOW, { precipitation: 'l/m²' })!
      expect([metric.verdict, litres.verdict]).toEqual(['yes', 'yes'])
      expect([metric.unit, litres.unit]).toEqual(['mm', 'l/m²'])
      expect(litres.total).toBe(1.2)
    })

    it('reads the chance of rain by its unit, a share from 0 to 1 whatever the unit it comes in', () => {
      const chances = (values: number[], parameter = RAIN_CHANCE) => hourly(parameter, '2026-10-30T00:00:00Z', values)
      // 40 percent in the unit the answer gives it in: a decimal, as the app asks, or a percentage, as a source writes it
      const decimal = rainTomorrow([...dry(), ...chances([0.1, 0.4, 0.2])], BERLIN, NOW, { fraction: '-' })!
      const percent = rainTomorrow([...dry(), ...chances([10, 40, 20])], BERLIN, NOW, { fraction: '%' })!
      expect([decimal.verdict, percent.verdict]).toEqual(['maybe', 'maybe'])
      expect([decimal.maxChance, percent.maxChance]).toEqual([0.4, 0.4])
      expect(rainTomorrow([...dry(), ...chances([10, 80, 20])], BERLIN, NOW, { fraction: '%' })!.verdict).toBe('yes')
    })
  })

  describe('how windy was it on a day', () => {
    // a day's gust and mean in m/s, written in each unit of speed, rounded to four decimals as the backend rounds a value it
    // converts (`UnitConverter.decimals`): 13.9 m/s comes back as 27.0194 kn, and 17.2 m/s as 7.5084 Beaufort
    const round4 = (v: number) => Math.round(v * 1e4) / 1e4
    const speeds = {
      'm/s': (v: number) => v,
      'km/h': (v: number) => round4(v * 3.6),
      'kn': (v: number) => round4(v / (1852 / 3600)),
      'bft': (v: number) => round4((v / 0.836) ** (2 / 3)),
    } as const
    const day = (unit: keyof typeof speeds, gust: number, mean: number): Reading[] => [
      { parameter: 'wind_gust_max', timestamp: '2025-12-26T00:00:00+00:00', value: speeds[unit](gust) },
      { parameter: 'wind_speed_mean', timestamp: '2025-12-26T00:00:00+00:00', value: speeds[unit](mean) },
    ]

    it.each([
      ['calm', 4, 1],
      ['breezy', 10, 4],
      ['windy', 15, 6],
      ['stormy', 22, 9.5],
      // the edges of the scale: 17.2 m/s is Beaufort 8, 20.8 m/s Beaufort 9
      ['windy', 17.2, 5],
      ['stormy', 20.8, 5],
    ])('says %s for a gust of %d m/s and a mean of %d m/s in each unit of speed', (verdict, gust, mean) => {
      const answers = (Object.keys(speeds) as (keyof typeof speeds)[]).map(unit => windOnDay(day(unit, gust, mean), '2025-12-26', unit)!)
      expect(answers.map(answer => answer.verdict)).toEqual([verdict, verdict, verdict, verdict])
      // the same Beaufort force, which is a range of m/s, whatever the speed is written in
      expect(new Set(answers.map(answer => answer.gustBeaufort)).size).toBe(1)
      expect(new Set(answers.map(answer => answer.beaufort)).size).toBe(1)
      expect(answers.map(answer => answer.unit)).toEqual(['m/s', 'km/h', 'kn', 'bft'])
    })

    // the lower edges of the scale (WMO), in m/s: the same force in every unit, though the backend rounds a converted speed,
    // which puts 13.9 m/s at 13.89998 m/s once it is converted back from 27.0194 kn
    it.each([
      [5.5, 4],
      [8.0, 5],
      [10.8, 6],
      [13.9, 7],
      [17.2, 8],
      [20.8, 9],
      [32.7, 12],
    ])('gives a gust of %d m/s Beaufort %d in each unit of speed, at the edge of its force', (gust, force) => {
      for (const unit of Object.keys(speeds) as (keyof typeof speeds)[])
        expect(windOnDay(day(unit, gust, 1), '2025-12-26', unit)!.gustBeaufort, unit).toBe(force)
    })

    it('writes the speed as the answer gives it', () => {
      const answer = windOnDay(day('km/h', 22, 9.5), '2025-12-26', 'km/h')!
      expect([answer.gust, answer.mean]).toEqual([79.2, 34.2])
      expect(answer.bars.map(bar => bar.value)).toEqual([79.2])
    })
  })
})
