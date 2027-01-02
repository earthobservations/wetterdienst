import { readdirSync, readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { EXAMPLES } from '../../app/utils/examples'
import { TOOLS } from '../../app/utils/sections'

// The "Try an example" links (GH-4789): each is a link of its own tool, with no date in it, and has its words

const en = JSON.parse(readFileSync('i18n/locales/en.json', 'utf8'))

describe('the examples', () => {
  const tools = Object.entries(EXAMPLES)

  it('lead to their own tool', () => {
    for (const [tool, examples] of tools) {
      const path = TOOLS.find(one => one.key === tool)!.to
      for (const example of examples)
        expect(new URL(example.to, 'http://app').pathname, `${tool}.${example.key}`).toBe(path)
    }
  })

  it('name no date, so that none falls out of a record', () => {
    for (const [, examples] of tools) {
      for (const example of examples) {
        const keys = [...new URL(example.to, 'http://app').searchParams.keys()]
        expect(keys.filter(key => /date|timestamp|year|period|issue/i.test(key)), example.to).toEqual([])
      }
    }
  })

  it('have their words, and no word is left over', () => {
    const words = Object.fromEntries(Object.entries(en.toolExamples).filter(([key]) => key !== 'label').map(([tool, labels]) => [tool, Object.keys(labels as object)]))
    expect(words).toEqual(Object.fromEntries(tools.map(([tool, examples]) => [tool, examples.map(example => example.key)])))
  })

  it('name no season in the forecast, which is shown all year', () => {
    expect(Object.values(en.toolExamples.forecast).filter(label => /cold|warm|hot|snow|summer|winter/i.test(label as string))).toEqual([])
  })

  // the years are written out in each language; tests/ui/test_app_examples.py holds those of the examples to DWD's records
  it('name the year of the record in every language', () => {
    for (const locale of readdirSync('i18n/locales')) {
      const words = JSON.parse(readFileSync(`i18n/locales/${locale}`, 'utf8')).toolExamples.stripes
      for (const { key, since } of EXAMPLES.stripes)
        expect(/\d{4}/.exec(words[key])?.[0], `${locale}: ${key}`).toBe(String(since))
    }
  })
})
