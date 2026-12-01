// The numbers of a column's statistics (GH-4554), as the Columns view writes them. DuckDB's SUMMARIZE gives the smallest, the largest, the
// mean and the spread as text; a number is written in the reader's language, with its decimals cut to three. An integer column's values
// (a year from `year(timestamp)`, an id, a count of days) are written with no thousands separator, so that the year 2019 and the mean of
// two years, 2019.5, are not "2,019" and "2,019.5"; the counts of rows, of values with none and of different values keep it, and so do
// the values of a column of decimals, which a quantity is.

const NUMERIC = /^(?:U?(?:TINY|SMALL|BIG|HUGE)?INT(?:EGER)?|FLOAT|DOUBLE|DECIMAL)\b/i
const INTEGER = /^U?(?:TINY|SMALL|BIG|HUGE)?INT(?:EGER)?\b/i

/** Whether DuckDB's type is a number, and whether a whole number */
export const isNumericType = (type: string) => NUMERIC.test(type)
export const isIntegerType = (type: string) => INTEGER.test(type)

/** A value of a column's statistics, `null` as nothing: a number in the language to format in, an integer column's with no grouping, any other text as it is */
export function summaryFigure(value: string | null, type: string, formatLanguage: string): string {
  if (value === null)
    return ''
  const number = Number(value)
  if (!isNumericType(type) || !Number.isFinite(number))
    return value
  return new Intl.NumberFormat(formatLanguage, { maximumFractionDigits: 3, useGrouping: !isIntegerType(type) }).format(number)
}
