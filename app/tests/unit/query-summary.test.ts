import { describe, expect, it } from 'vitest'
import { isIntegerType, isNumericType, summaryEstimate, summaryFigure } from '../../app/utils/query-summary'

// The numbers of the Columns view (GH-4554): the smallest and the largest as the values they are, the mean and the spread as doubles, an
// integer column's with no thousands separator.

describe('the smallest and the largest of a column', () => {
  it.each([
    ['BIGINT', '2020', 'en-GB', '2020'],
    ['INTEGER', '12345678', 'en-GB', '12345678'],
    ['UBIGINT', '9999', 'fr-FR', '9999'],
    ['TINYINT', '-3', 'en-GB', '-3'],
    // no digit is lost: past 2^53 an integer goes through BigInt, which a number cannot hold
    ['BIGINT', '9007199254740993', 'de-DE', '9007199254740993'],
    ['BIGINT', '-9007199254740993', 'de-DE', '-9007199254740993'],
    ['BIGINT', '9223372036854775807', 'de-DE', '9223372036854775807'],
    ['UBIGINT', '18446744073709551615', 'de-DE', '18446744073709551615'],
    ['HUGEINT', '170141183460469231731687303715884105727', 'de-DE', '170141183460469231731687303715884105727'],
    ['HUGEINT', '-170141183460469231731687303715884105727', 'en-GB', '-170141183460469231731687303715884105727'],
  ])('writes the %s %s with every digit, in %s', (type, value, language, written) => {
    expect(summaryFigure(value, type, language)).toBe(written)
  })

  it('writes a decimal of more than 15 significant digits as DuckDB wrote it, since a number would round it', () => {
    expect(summaryFigure('12345678901234567.891', 'DECIMAL(38,3)', 'de-DE')).toBe('12345678901234567.891')
    expect(summaryFigure('-12345678901234567.891', 'DECIMAL(38,3)', 'en-GB')).toBe('-12345678901234567.891')
    expect(summaryFigure('0.1234567890123456', 'DECIMAL(18,16)', 'de-DE')).toBe('0.1234567890123456')
  })

  it('writes a decimal of up to 15 significant digits in the language, with all its digits and the separator a quantity has', () => {
    expect(summaryFigure('123456789012.345', 'DECIMAL(18,3)', 'en-GB')).toBe('123,456,789,012.345')
    expect(summaryFigure('1234.5678', 'DECIMAL(18,4)', 'de-DE')).toBe('1.234,5678')
    expect(summaryFigure('0.000001', 'DECIMAL(18,6)', 'en-GB')).toBe('0.000001')
  })

  it('writes the doubles in the language, with the digits DuckDB wrote', () => {
    expect(summaryFigure('12345.5', 'DOUBLE', 'en-GB')).toBe('12,345.5')
    expect(summaryFigure('11.78', 'DOUBLE', 'de-DE')).toBe('11,78')
    expect(summaryFigure('0.0001234', 'FLOAT', 'en-GB')).toBe('0.0001234')
    expect(summaryFigure('0.30000000000000004', 'DOUBLE', 'en-GB')).toBe('0.30000000000000004')
  })

  it('leaves the text of any other column as it is: a timestamp, a name', () => {
    expect(summaryFigure('2020-01-01 00:00:00', 'TIMESTAMP', 'en-GB')).toBe('2020-01-01 00:00:00')
    expect(summaryFigure('Potsdam', 'VARCHAR', 'en-GB')).toBe('Potsdam')
    expect(summaryFigure('1234', 'VARCHAR', 'en-GB')).toBe('1234')
    expect(summaryFigure('nan', 'DOUBLE', 'en-GB')).toBe('nan')
  })

  it('writes nothing for nothing', () => {
    expect(summaryFigure(null, 'BIGINT', 'en-GB')).toBe('')
    expect(summaryEstimate(null, 'DOUBLE', 'en-GB')).toBe('')
  })
})

describe('the mean and the spread of a column', () => {
  it.each([
    ['BIGINT', '2019.5', 'en-GB', '2019.5'],
    ['BIGINT', '2019.5', 'de-DE', '2019,5'],
    ['BIGINT', '2019.1428571428572', 'en-GB', '2019.143'],
    ['HUGEINT', '1234.5678', 'en-GB', '1234.568'],
    ['DOUBLE', '12345.5', 'en-GB', '12,345.5'],
    ['DOUBLE', '11.78', 'de-DE', '11,78'],
    ['DECIMAL(18,3)', '1234.5', 'en-GB', '1,234.5'],
    ['FLOAT', '0.123456', 'en-GB', '0.123'],
  ])('writes the %s %s in %s as %s', (type, value, language, written) => {
    expect(summaryEstimate(value, type, language)).toBe(written)
  })

  it('leaves what is no number of a number column, and the mean of no column that is none', () => {
    expect(summaryEstimate('nan', 'DOUBLE', 'en-GB')).toBe('nan')
    expect(summaryEstimate('2020-01-01 09:36:00', 'TIMESTAMP', 'en-GB')).toBe('2020-01-01 09:36:00')
  })
})

describe('the types of numbers', () => {
  it('tells the types of numbers, and of whole numbers', () => {
    for (const type of ['TINYINT', 'SMALLINT', 'INTEGER', 'BIGINT', 'HUGEINT', 'UTINYINT', 'UBIGINT', 'INT'])
      expect([isNumericType(type), isIntegerType(type)]).toEqual([true, true])
    for (const type of ['FLOAT', 'DOUBLE', 'DECIMAL(9,2)'])
      expect([isNumericType(type), isIntegerType(type)]).toEqual([true, false])
    for (const type of ['VARCHAR', 'TIMESTAMP', 'DATE', 'BOOLEAN', 'INTERVAL'])
      expect([isNumericType(type), isIntegerType(type)]).toEqual([false, false])
  })
})
