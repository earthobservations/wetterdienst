import { describe, expect, it } from 'vitest'
import { isIntegerType, isNumericType, summaryFigure } from '../../app/utils/query-summary'

// The numbers of the Columns view (GH-4554): a number in the language, an integer column's with no thousands separator.

describe('the numbers of a column\'s statistics', () => {
  it.each([
    ['BIGINT', '2019.5', 'en-GB', '2019.5'],
    ['BIGINT', '2020', 'en-GB', '2020'],
    ['INTEGER', '12345678', 'en-GB', '12345678'],
    ['BIGINT', '2019.5', 'de-DE', '2019,5'],
    ['HUGEINT', '1234.5678', 'en-GB', '1234.568'],
    ['UBIGINT', '9999', 'fr-FR', '9999'],
    ['TINYINT', '-3', 'en-GB', '-3'],
  ])('writes the %s %s with no separator, in %s: %s', (type, value, language, written) => {
    expect(summaryFigure(value, type, language)).toBe(written)
  })

  it('keeps the thousands separator of a column of decimals, and writes its decimals in the language', () => {
    expect(summaryFigure('12345.5', 'DOUBLE', 'en-GB')).toBe('12,345.5')
    expect(summaryFigure('11.78', 'DOUBLE', 'de-DE')).toBe('11,78')
    expect(summaryFigure('1234.5', 'DECIMAL(18,3)', 'en-GB')).toBe('1,234.5')
    expect(summaryFigure('0.123456', 'FLOAT', 'en-GB')).toBe('0.123')
  })

  it('leaves the text of any other column as it is: a timestamp, a name', () => {
    expect(summaryFigure('2020-01-01 00:00:00', 'TIMESTAMP', 'en-GB')).toBe('2020-01-01 00:00:00')
    expect(summaryFigure('Potsdam', 'VARCHAR', 'en-GB')).toBe('Potsdam')
    expect(summaryFigure('1234', 'VARCHAR', 'en-GB')).toBe('1234')
    expect(summaryFigure('nan', 'DOUBLE', 'en-GB')).toBe('nan')
  })

  it('writes nothing for nothing', () => {
    expect(summaryFigure(null, 'BIGINT', 'en-GB')).toBe('')
  })

  it('tells the types of numbers, and of whole numbers', () => {
    for (const type of ['TINYINT', 'SMALLINT', 'INTEGER', 'BIGINT', 'HUGEINT', 'UTINYINT', 'UBIGINT', 'INT'])
      expect([isNumericType(type), isIntegerType(type)]).toEqual([true, true])
    for (const type of ['FLOAT', 'DOUBLE', 'DECIMAL(9,2)'])
      expect([isNumericType(type), isIntegerType(type)]).toEqual([true, false])
    for (const type of ['VARCHAR', 'TIMESTAMP', 'DATE', 'BOOLEAN', 'INTERVAL'])
      expect([isNumericType(type), isIntegerType(type)]).toEqual([false, false])
  })
})
