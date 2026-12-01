// The numbers of a column's statistics (GH-4554), as the Columns view writes them. DuckDB's SUMMARIZE gives the smallest, the largest, the
// mean and the spread as text.
//
// The smallest and the largest of a column are the values of its own type and are written as they are: an integer (a BIGINT, a HUGEINT
// of 38 digits) through BigInt, so that no digit is lost, a number with a fraction in the language, all its digits, and a decimal of
// more than 15 significant digits (which a double cannot hold) as DuckDB's text. The mean and the spread are doubles, whatever the
// column, and are written in the language with their decimals cut to three.
//
// An integer column's numbers (a year from `year(timestamp)`, an id, a count of days) are written with no thousands separator, so that
// the year 2019 and the mean of two years, 2019.5, are not "2,019" and "2,019.5"; the counts of rows, of values with none and of
// different values keep it, and so do the values of a column of decimals, which a quantity is.

const NUMERIC = /^(?:U?(?:TINY|SMALL|BIG|HUGE)?INT(?:EGER)?|FLOAT|DOUBLE|DECIMAL)\b/i
const INTEGER = /^U?(?:TINY|SMALL|BIG|HUGE)?INT(?:EGER)?\b/i
const DECIMAL = /^DECIMAL\b/i

/** Whether DuckDB's type is a number, and whether a whole number */
export const isNumericType = (type: string) => NUMERIC.test(type)
export const isIntegerType = (type: string) => INTEGER.test(type)

/** The significant digits of a number written out: its digits but the zeros before the first and the exponent */
const significantDigits = (text: string) => text.replace(/e.*$/i, '').replace(/\D/g, '').replace(/^0+/, '').length

/**
 * The smallest or the largest of a column, which is a value of its type, `null` as nothing: an integer exactly, a decimal of more than
 * 15 significant digits as DuckDB wrote it, any other number in the language (an integer column's with no grouping), any other text as it is
 */
export function summaryFigure(value: string | null, type: string, formatLanguage: string): string {
  if (value === null)
    return ''
  if (!isNumericType(type))
    return value
  if (isIntegerType(type) && /^-?\d+$/.test(value))
    return new Intl.NumberFormat(formatLanguage, { useGrouping: false }).format(BigInt(value))
  const number = Number(value)
  if (!Number.isFinite(number) || (DECIMAL.test(type) && significantDigits(value) > 15))
    return value
  return new Intl.NumberFormat(formatLanguage, { maximumFractionDigits: 20, useGrouping: !isIntegerType(type) }).format(number)
}

/** The mean or the spread of a column, which is a double: in the language, three decimals at most, an integer column's with no grouping */
export function summaryEstimate(value: string | null, type: string, formatLanguage: string): string {
  if (value === null)
    return ''
  const number = Number(value)
  if (!isNumericType(type) || !Number.isFinite(number))
    return value
  return new Intl.NumberFormat(formatLanguage, { maximumFractionDigits: 3, useGrouping: !isIntegerType(type) }).format(number)
}
