// A reader of the query for the Query page's planner (GH-4554): which tables a SELECT names, how they are joined and which conditions
// of its WHERE and its joins' ON the planner may read, as the tree the planner takes (`utils/query-planner.ts`).
//
// DuckDB-wasm could read the query itself (`json_serialize_sql`), but that function is in DuckDB's JSON extension, which this build
// does not link: DuckDB-wasm fetches it from extensions.duckdb.org, and the page loads no extension (`query-hardening.ts`). So the
// page reads the part of the query it needs for itself, and DuckDB checks the whole of it (`EXPLAIN`, on empty tables, before
// anything is asked of the server, and again as it runs).
//
// It is safe by what it is for. The planner may only *narrow what is fetched* and the whole query still runs in DuckDB with every
// condition it was written with, so a reading that misses a condition (it gives it as `OPAQUE`) costs a refusal at most, never a
// wrong answer. What must not happen is reading a condition into a place it is not in: a condition of a subquery as one of the outer
// query, one under an OR as one that always holds, or a name of one table as another's. So the reader follows the structure of the
// text (a query in brackets is a scope of its own, a CASE and a BETWEEN swallow their ANDs) and takes a condition as a condition only
// where the whole of it is one of a few forms; anything else, anything it does not know, is opaque.

/** A node of the tree, in the shapes of DuckDB's JSON of a parsed query, which the planner reads */
export type Node = Record<string, any>

type Kind = 'word' | 'ident' | 'string' | 'number' | 'op' | 'punct'

interface Token {
  kind: Kind
  /** The text: a word upper-cased as DuckDB matches its keywords is `upper`; a string's and a quoted name's is what they hold */
  text: string
  upper: string
  /** Where the token is in the text of the query, as offsets of its first character and past its last */
  start: number
  end: number
}

export type { Token as SqlToken }

/** A property the planner reads by name, kept out of what a walk over the tree visits (the tokens of a name are no nodes) */
function hide(node: Node, key: string, value: unknown) {
  Object.defineProperty(node, key, { value, enumerable: false })
}

/** The text could not be read as a query (a bracket or a quote is never closed): DuckDB says what is wrong with it */
export class UnreadableQuery extends Error {}

const SPACE = /\s/
const WORD_START = /[A-Z_\P{ASCII}]/iu
const WORD = /[\w$\P{ASCII}]/u
const OPERATOR = /[+\-*/%<>=!~^&|@#?:]/

/** The tokens of a query, as DuckDB's lexer cuts them as far as the planner needs: a comment is none, a string is one, a quoted name is one */
export function tokenizeSql(sql: string): Token[] {
  const tokens: Token[] = []
  let i = 0
  const push = (kind: Kind, text: string, end: number) => tokens.push({ kind, text, upper: kind === 'word' ? text.replace(/[a-z]+/g, ascii => ascii.toUpperCase()) : text, start: i, end })
  while (i < sql.length) {
    const char = sql[i]!
    if (SPACE.test(char)) {
      i++
    }
    else if (sql.startsWith('--', i)) {
      const end = sql.slice(i).search(/[\n\r]/)
      i = end === -1 ? sql.length : i + end
    }
    else if (sql.startsWith('/*', i)) {
      let depth = 0
      let j = i
      for (; j < sql.length; j++) {
        if (sql.startsWith('/*', j)) {
          depth++
          j++
        }
        else if (sql.startsWith('*/', j)) {
          depth--
          j++
          if (depth === 0)
            break
        }
      }
      if (depth !== 0)
        throw new UnreadableQuery('comment')
      i = j + 1
    }
    else if (char === '\'' || ((char === 'e' || char === 'E') && sql[i + 1] === '\'')) {
      const escapes = char !== '\''
      let j = i + (escapes ? 2 : 1)
      let text = ''
      for (;;) {
        if (j >= sql.length)
          throw new UnreadableQuery('string')
        if (escapes && sql[j] === '\\') {
          text += sql[j + 1] ?? ''
          j += 2
        }
        else if (sql[j] === '\'' && sql[j + 1] === '\'') {
          text += '\''
          j += 2
        }
        else if (sql[j] === '\'') {
          j++
          break
        }
        else {
          text += sql[j]
          j++
        }
      }
      push('string', text, j)
      i = j
    }
    else if (char === '"') {
      let j = i + 1
      let text = ''
      for (;;) {
        if (j >= sql.length)
          throw new UnreadableQuery('identifier')
        if (sql[j] === '"' && sql[j + 1] === '"') {
          text += '"'
          j += 2
        }
        else if (sql[j] === '"') {
          j++
          break
        }
        else {
          text += sql[j]
          j++
        }
      }
      push('ident', text, j)
      i = j
    }
    else if (char === '$' && /^\$(?:[A-Z_]\w*)?\$/i.test(sql.slice(i))) {
      const tag = /^\$(?:[A-Z_]\w*)?\$/i.exec(sql.slice(i))![0]
      const end = sql.indexOf(tag, i + tag.length)
      if (end === -1)
        throw new UnreadableQuery('string')
      push('string', sql.slice(i + tag.length, end), end + tag.length)
      i = end + tag.length
    }
    else if (WORD_START.test(char) || (/\d/.test(char) && followsDot(tokens))) {
      // a part of a dotted name may begin with a digit (`wetterdienst.dwd.observation.10_minutes.climate`): after a `.` that follows a name
      let j = i + 1
      while (j < sql.length && WORD.test(sql[j]!))
        j++
      push('word', sql.slice(i, j), j)
      i = j
    }
    else if (char === '.' && /\d/.test(sql[i + 1] ?? '') && endsName(tokens, i)) {
      push('punct', char, i + 1)
      i++
    }
    else if (/\d/.test(char) || (char === '.' && /\d/.test(sql[i + 1] ?? ''))) {
      const match = /^(?:\d(?:_?\d)*(?:\.(?!\.)(?:\d(?:_?\d)*)?)?|\.\d(?:_?\d)*)(?:e[-+]?\d(?:_?\d)*)?/i.exec(sql.slice(i))![0]
      push('number', match, i + match.length)
      i += match.length
    }
    else if ('(),;.[]{}'.includes(char)) {
      push('punct', char, i + 1)
      i++
    }
    else if (OPERATOR.test(char)) {
      let j = i + 1
      while (j < sql.length && OPERATOR.test(sql[j]!) && !(sql.startsWith('--', j) || sql.startsWith('/*', j)))
        j++
      push('op', sql.slice(i, j), j)
      i = j
    }
    else {
      // a character DuckDB's lexer has a meaning for that the planner has none for: one token that nothing matches
      push('op', char, i + 1)
      i++
    }
  }
  return tokens
}

/** Whether the token before `at` is a name that ends where `at` begins (no space between), as `observation` of `observation.10_minutes` does */
function endsName(tokens: Token[], at: number): boolean {
  const last = tokens.at(-1)
  return !!last && (last.kind === 'word' || last.kind === 'ident') && last.end === at
}

/** Whether a `.` that follows a name is the last token before `at`: what follows it is a part of a dotted name, which may begin with a digit */
function followsDot(tokens: Token[]): boolean {
  const dot = tokens.at(-1)
  const before = tokens.at(-2)
  return !!dot && dot.kind === 'punct' && dot.text === '.' && (before?.kind === 'word' || before?.kind === 'ident')
}

const isWord = (token: Token | undefined, ...words: string[]) => token?.kind === 'word' && words.includes(token.upper)
const isPunct = (token: Token | undefined, text: string) => token?.kind === 'punct' && token.text === text

/** The index of the bracket that closes the one at `open`, or throws where there is none */
function closing(tokens: Token[], open: number): number {
  let depth = 0
  for (let i = open; i < tokens.length; i++) {
    if (isPunct(tokens[i], '('))
      depth++
    else if (isPunct(tokens[i], ')') && --depth === 0)
      return i
  }
  throw new UnreadableQuery('bracket')
}

/**
 * Where the tokens split at a word of the top level (not inside brackets, not inside a CASE, and for AND not the AND of a BETWEEN),
 * as the slices between
 */
function splitAt(tokens: Token[], word: 'AND' | 'OR' | ','): Token[][] {
  const parts: Token[][] = []
  let from = 0
  let depth = 0
  let cases = 0
  let between = 0
  for (let i = 0; i < tokens.length; i++) {
    const token = tokens[i]!
    if (isPunct(token, '(')) {
      depth++
    }
    else if (isPunct(token, ')')) {
      depth--
    }
    else if (depth === 0) {
      if (isWord(token, 'CASE'))
        cases++
      else if (isWord(token, 'END') && cases > 0)
        cases--
      else if (cases === 0 && isWord(token, 'BETWEEN'))
        between++
      const at = cases === 0 && (word === ',' ? isPunct(token, ',') : isWord(token, word))
      if (at && word === 'AND' && between > 0) {
        between--
      }
      else if (at) {
        parts.push(tokens.slice(from, i))
        from = i + 1
      }
    }
  }
  parts.push(tokens.slice(from))
  return parts
}

// -- values and columns ---------------------------------------------------------------------------------------------------

const TYPES = new Set(['DATE', 'TIMESTAMP', 'TIMESTAMPTZ', 'TIMESTAMP_S', 'TIMESTAMP_MS', 'TIMESTAMP_NS'])

const varchar = (value: string): Node => ({ class: 'CONSTANT', type: 'VALUE_CONSTANT', value: { type: { id: 'VARCHAR' }, is_null: false, value } })
const double = (value: number): Node => ({ class: 'CONSTANT', type: 'VALUE_CONSTANT', value: { type: { id: 'DOUBLE' }, is_null: false, value } })
const cast = (child: Node, type: string): Node => ({ class: 'CAST', type: 'OPERATOR_CAST', child, cast_type: { id: type }, try_cast: false })

/** The words of SQL that a condition has where a column would be, and are none (`DATE` and `TIMESTAMP` are, as the names of columns, and are not here) */
const NOT_A_COLUMN = new Set(['NULL', 'TRUE', 'FALSE', 'AND', 'OR', 'NOT', 'IN', 'IS', 'LIKE', 'ILIKE', 'BETWEEN', 'CASE', 'WHEN', 'THEN', 'ELSE', 'END', 'CAST', 'SELECT', 'FROM', 'WHERE', 'INTERVAL', 'EXISTS', 'ANY', 'ALL', 'SOME', 'DISTINCT'])

/** A column: a name, or names joined by dots (not `a.*`) */
function columnOf(tokens: Token[]): Node | null {
  if (!tokens.length || tokens.length % 2 === 0)
    return null
  const names: string[] = []
  for (const [index, token] of tokens.entries()) {
    if (index % 2 === 1) {
      if (!isPunct(token, '.'))
        return null
    }
    else if (token.kind === 'ident') {
      names.push(token.text)
    }
    else if (token.kind === 'word' && !NOT_A_COLUMN.has(token.upper)) {
      names.push(token.text)
    }
    else {
      return null
    }
  }
  return { class: 'COLUMN_REF', type: 'COLUMN_REF', column_names: names }
}

/** A value written out: a text, a number, a date or a timestamp as `DATE '…'`, `'…'::DATE` or `CAST('…' AS DATE)` */
function valueOf(tokens: Token[]): Node | null {
  const [first, second, third] = tokens
  if (tokens.length === 1 && first!.kind === 'string')
    return varchar(first!.text)
  if (tokens.length === 1 && first!.kind === 'number')
    return double(Number(first!.text.replace(/_/g, '')))
  if (tokens.length === 2 && first!.kind === 'op' && (first!.text === '-' || first!.text === '+') && second!.kind === 'number')
    return double(Number(`${first!.text}${second!.text.replace(/_/g, '')}`))
  if (tokens.length === 2 && first!.kind === 'word' && TYPES.has(first!.upper) && second!.kind === 'string')
    return cast(varchar(second!.text), first!.upper)
  if (tokens.length === 3 && first!.kind === 'string' && second!.kind === 'op' && second!.text === '::' && third!.kind === 'word' && TYPES.has(third!.upper))
    return cast(varchar(first!.text), third!.upper)
  if (tokens.length === 6 && isWord(first, 'CAST') && isPunct(second, '(') && third!.kind === 'string' && isWord(tokens[3], 'AS') && tokens[4]!.kind === 'word' && TYPES.has(tokens[4]!.upper) && isPunct(tokens[5], ')'))
    return cast(varchar(third!.text), tokens[4]!.upper)
  return null
}

/** `year(column)` */
function yearOf(tokens: Token[]): Node | null {
  if (tokens.length < 4 || !isWord(tokens[0], 'YEAR') || !isPunct(tokens[1], '(') || !isPunct(tokens.at(-1), ')'))
    return null
  const column = columnOf(tokens.slice(2, -1))
  return column ? { class: 'FUNCTION', type: 'FUNCTION', function_name: 'year', children: [column] } : null
}

const operand = (tokens: Token[]): Node | null => columnOf(tokens) ?? valueOf(tokens) ?? yearOf(tokens)

const COMPARISONS: Record<string, string> = {
  '=': 'COMPARE_EQUAL',
  '==': 'COMPARE_EQUAL',
  '<>': 'COMPARE_NOTEQUAL',
  '!=': 'COMPARE_NOTEQUAL',
  '<': 'COMPARE_LESSTHAN',
  '<=': 'COMPARE_LESSTHANOREQUALTO',
  '>': 'COMPARE_GREATERTHAN',
  '>=': 'COMPARE_GREATERTHANOREQUALTO',
}

const KEYWORDS = new Set(['AND', 'OR', 'NOT', 'IN', 'IS', 'NULL', 'TRUE', 'FALSE', 'LIKE', 'ILIKE', 'BETWEEN', 'CASE', 'WHEN', 'THEN', 'ELSE', 'END', 'AS', 'CAST', 'DATE', 'TIMESTAMP', 'INTERVAL', 'ANY', 'ALL', 'SOME', 'EXISTS', 'DISTINCT', 'FROM', 'SELECT', 'ESCAPE', 'SIMILAR', 'GLOB', 'ASC', 'DESC'])

/** A condition no form of which the planner reads: what it is about is kept for the plan's words (the columns it names, whether a subquery is in it) */
function opaque(tokens: Token[], type = 'OPAQUE'): Node {
  const children: Node[] = []
  for (let i = 0; i < tokens.length; i++) {
    const token = tokens[i]!
    if (isPunct(token, '(') && isWord(tokens[i + 1], 'SELECT', 'WITH', 'FROM', 'VALUES'))
      children.push({ class: 'SUBQUERY', type: 'SUBQUERY' })
    if (token.kind === 'word' || token.kind === 'ident') {
      let j = i
      while (isPunct(tokens[j + 1], '.') && (tokens[j + 2]?.kind === 'word' || tokens[j + 2]?.kind === 'ident'))
        j += 2
      // a name, not a keyword or a function: a word before a bracket is a function's, one after AS a type's
      if (!isPunct(tokens[j + 1], '(') && !(token.kind === 'word' && KEYWORDS.has(token.upper)) && !isWord(tokens[i - 1], 'AS', 'FROM', 'JOIN')) {
        const column = columnOf(tokens.slice(i, j + 1))
        if (column)
          children.push(column)
      }
      i = j
    }
  }
  return { class: 'OPAQUE', type, children }
}

/** One condition, whole: `column op value`, `value op column`, `column IN (values)`, `column BETWEEN value AND value`, `column LIKE text`, and `year(column)` for the comparisons and BETWEEN */
function leafOf(tokens: Token[]): Node {
  // a condition in brackets is the condition
  if (isPunct(tokens[0], '(') && closing(tokens, 0) === tokens.length - 1 && !isWord(tokens[1], 'SELECT', 'WITH', 'FROM', 'VALUES'))
    return conditionOf(tokens.slice(1, -1))

  const depth0 = (predicate: (token: Token) => boolean) => {
    let depth = 0
    return tokens.flatMap((token, index) => {
      if (isPunct(token, '('))
        depth++
      else if (isPunct(token, ')'))
        depth--
      else if (depth === 0 && predicate(token))
        return [index]
      return []
    })
  }

  // column op value
  const comparisons = depth0(token => token.kind === 'op' && token.text in COMPARISONS)
  if (comparisons.length === 1) {
    const at = comparisons[0]!
    const [left, right] = [operand(tokens.slice(0, at)), operand(tokens.slice(at + 1))]
    if (left && right && (left.class === 'COLUMN_REF' || right.class === 'COLUMN_REF' || left.class === 'FUNCTION' || right.class === 'FUNCTION'))
      return { class: 'COMPARISON', type: COMPARISONS[tokens[at]!.text], left, right }
    return opaque(tokens)
  }

  // [NOT] IN, BETWEEN, LIKE and ILIKE: the word of the form, and the negation before it
  const words = depth0(token => token.kind === 'word' && ['IN', 'BETWEEN', 'LIKE', 'ILIKE'].includes(token.upper))
  if (words.length !== 1)
    return opaque(tokens)
  const at = words[0]!
  const negated = isWord(tokens[at - 1], 'NOT')
  const subject = tokens.slice(0, negated ? at - 1 : at)
  const word = tokens[at]!.upper
  const column = columnOf(subject)
  const rest = tokens.slice(at + 1)

  if (word === 'IN' && column && isPunct(rest[0], '(') && closing(rest, 0) === rest.length - 1 && !isWord(rest[1], 'SELECT', 'WITH', 'FROM', 'VALUES')) {
    const values = splitAt(rest.slice(1, -1), ',').map(valueOf)
    if (values.length && values.every(value => value !== null))
      return { class: 'OPERATOR', type: negated ? 'COMPARE_NOT_IN' : 'COMPARE_IN', children: [column, ...values] }
  }
  else if (word === 'BETWEEN' && !negated) {
    const [low, high, ...extra] = splitAt(rest, 'AND')
    const input = column ?? yearOf(subject)
    const [lower, upper] = [low && operand(low), high && operand(high)]
    if (input && lower && upper && !extra.length && lower.class !== 'COLUMN_REF' && upper.class !== 'COLUMN_REF')
      return { class: 'BETWEEN', type: 'COMPARE_BETWEEN', input, lower, upper }
  }
  else if ((word === 'LIKE' || word === 'ILIKE') && column && rest.length === 1 && rest[0]!.kind === 'string') {
    const name = `${negated ? '!' : ''}~~${word === 'ILIKE' ? '*' : ''}`
    return { class: 'FUNCTION', type: 'FUNCTION', function_name: name, children: [column, varchar(rest[0]!.text)] }
  }
  return opaque(tokens)
}

/** A condition: its ORs, each its ANDs, each one condition; what is none of these forms is opaque */
function conditionOf(tokens: Token[]): Node {
  if (!tokens.length)
    return opaque(tokens)
  const ors = splitAt(tokens, 'OR')
  if (ors.length > 1)
    return { class: 'CONJUNCTION', type: 'CONJUNCTION_OR', children: ors.map(conditionOf) }
  const ands = splitAt(tokens, 'AND')
  if (ands.length > 1)
    return { class: 'CONJUNCTION', type: 'CONJUNCTION_AND', children: ands.map(conditionOf) }
  return leafOf(tokens)
}

// -- the structure of the query -------------------------------------------------------------------------------------------

/** The words that begin a clause of a SELECT, or a new SELECT of a set operation */
const CLAUSES = new Set(['SELECT', 'FROM', 'WHERE', 'GROUP', 'HAVING', 'QUALIFY', 'WINDOW', 'ORDER', 'LIMIT', 'OFFSET', 'UNION', 'INTERSECT', 'EXCEPT', 'USING', 'SAMPLE', 'FETCH'])

/** The words that start a join in a FROM, or end the name of a table (so are no alias) */
const JOINERS = new Set(['JOIN', 'INNER', 'LEFT', 'RIGHT', 'FULL', 'CROSS', 'NATURAL', 'ASOF', 'POSITIONAL', 'SEMI', 'ANTI', 'OUTER', 'LATERAL'])

/** The first word of the names of the page's tables, which no table, alias or CTE of a query may be called */
export const TABLE_NAME_ROOT = 'wetterdienst'

const NO_ALIAS = new Set([...JOINERS, ...CLAUSES, 'ON', 'PIVOT', 'UNPIVOT', 'TABLESAMPLE', 'AS'])

interface Reader {
  /** The SELECTs found, each with the tables and conditions of its own scope */
  nodes: Node[]
  ctes: { key: string }[]
  /** The names of the page's tables that stand as a source of a FROM or a JOIN, by the offset of the first token */
  sources: Map<number, TableSource>
}

/** A source of a FROM or a JOIN that is named by the page's own names: where its name ends, and whether the query gave it an alias */
export interface TableSource {
  end: number
  aliased: boolean
}

const QUERY_START = ['SELECT', 'WITH', 'FROM', 'VALUES', 'PIVOT', 'UNPIVOT', 'TABLE']

/** The queries in brackets inside the tokens (a subquery of an expression or of a FROM's function), each read as a scope of its own */
function nested(reader: Reader, tokens: Token[]) {
  for (let i = 0; i < tokens.length; i++) {
    if (isPunct(tokens[i], '(') && isWord(tokens[i + 1], ...QUERY_START)) {
      const end = closing(tokens, i)
      readQuery(reader, tokens.slice(i + 1, end))
      i = end
    }
  }
}

/** A query's tokens: its WITH, then its SELECTs, each with its clauses, and what is in brackets in them */
function readQuery(reader: Reader, tokens: Token[]) {
  let at = 0
  // WITH [RECURSIVE] name [(columns)] AS [[NOT] MATERIALIZED] (query), ...
  if (isWord(tokens[0], 'WITH') && !isWord(tokens[1], 'ORDINALITY')) {
    at = 1
    if (isWord(tokens[at], 'RECURSIVE'))
      at++
    for (;;) {
      const name = tokens[at]
      if (!name || (name.kind !== 'word' && name.kind !== 'ident'))
        throw new UnreadableQuery('with')
      at++
      if (isPunct(tokens[at], '('))
        at = closing(tokens, at) + 1
      if (!isWord(tokens[at], 'AS'))
        throw new UnreadableQuery('with')
      at++
      while (isWord(tokens[at], 'NOT', 'MATERIALIZED'))
        at++
      if (!isPunct(tokens[at], '('))
        throw new UnreadableQuery('with')
      const end = closing(tokens, at)
      reader.ctes.push({ key: name.text })
      readQuery(reader, tokens.slice(at + 1, end))
      at = end + 1
      if (isPunct(tokens[at], ','))
        at++
      else
        break
    }
  }

  // the clauses of the SELECT, cut at the words that begin one at the top level; a set operation ends the SELECT, and the next one begins
  // a new one. What stands before the first clause is a bracketed operand of a set operation, `(SELECT …) UNION (SELECT …)`
  let node: Node | null = null
  let clause: string | null = null
  let from = at
  let depth = 0
  const close = (to: number) => {
    if (clause === null)
      nested(reader, tokens.slice(from, to))
    else if (node)
      readClause(reader, node, clause, tokens.slice(from, to))
    else
      nested(reader, tokens.slice(from, to))
  }
  for (let i = at; i < tokens.length; i++) {
    const token = tokens[i]!
    if (isPunct(token, '(')) {
      depth++
    }
    else if (isPunct(token, ')')) {
      depth--
    }
    else if (depth === 0 && token.kind === 'word' && CLAUSES.has(token.upper)) {
      // `IS DISTINCT FROM` and the USING of a join are no clause
      if (token.upper === 'FROM' && isWord(tokens[i - 1], 'DISTINCT'))
        continue
      if (token.upper === 'USING' && clause === 'FROM')
        continue
      close(i)
      const setOperation = token.upper === 'UNION' || token.upper === 'INTERSECT' || token.upper === 'EXCEPT'
      if (setOperation)
        node = null
      else if (!node && (token.upper === 'SELECT' || token.upper === 'FROM'))
        node = { type: 'SELECT_NODE', from_table: { type: 'EMPTY' }, where_clause: null, implicit_select: token.upper === 'FROM' }
      clause = token.upper
      from = i + 1
    }
  }
  close(tokens.length)
}

/** The words after which a `*` is the star of a SELECT and not a multiplication */
const STAR_AFTER = new Set(['SELECT', 'DISTINCT', 'ALL'])
/** What may follow a `*` that comes after a bracket (`DISTINCT ON (a) *`) and is a star, not a multiplication */
const AFTER_STAR = new Set(['FROM', 'EXCLUDE', 'REPLACE', 'RENAME', 'LIKE', 'ILIKE', 'SIMILAR'])

/**
 * Where a clause expands to the columns of tables without naming them: `*` and `t.*` (also in `count(*)`, which no more names a column),
 * `COLUMNS(…)` and `count()`. `all` where any table of the scope is expanded, `of` the names of the tables a `t.*` expands (the last
 * part of a qualifier); a subquery is a scope of its own and left out. A `*` that might be a multiplication is read as a star: that
 * only makes the planner read more columns, never fewer.
 */
function starsOf(tokens: Token[]): { all: boolean, of: string[] } {
  let all = false
  const of: string[] = []
  for (let i = 0; i < tokens.length; i++) {
    const token = tokens[i]!
    if (isPunct(token, '(') && isWord(tokens[i + 1], ...QUERY_START)) {
      i = closing(tokens, i)
    }
    else if (isWord(token, 'COLUMNS', 'UNPACK') && isPunct(tokens[i + 1], '(')) {
      all = true
    }
    else if (isWord(token, 'COUNT') && isPunct(tokens[i + 1], '(') && isPunct(tokens[i + 2], ')')) {
      all = true
    }
    else if (token.kind === 'op' && token.text === '*') {
      const before = tokens[i - 1]
      const after = tokens[i + 1]
      if (isPunct(before, '.')) {
        const qualifier = tokens[i - 2]
        if (qualifier && (qualifier.kind === 'word' || qualifier.kind === 'ident'))
          of.push(qualifier.text.toLowerCase())
        else
          all = true
      }
      else if (!before || isPunct(before, '(') || isPunct(before, ',') || isPunct(before, '{') || (before.kind === 'word' && STAR_AFTER.has(before.upper))) {
        all = true
      }
      else if ((isPunct(before, ')') || isPunct(before, ']')) && (!after || isPunct(after, ',') || isPunct(after, ')') || (after.kind === 'word' && AFTER_STAR.has(after.upper)))) {
        all = true
      }
    }
  }
  return { all, of }
}

/** What a clause of a SELECT holds, as far as the planner reads it */
function readClause(reader: Reader, node: Node, clause: string, tokens: Token[]) {
  if (!reader.nodes.includes(node))
    reader.nodes.push(node)
  if (clause === 'SELECT')
    node.implicit_select = false
  if (clause !== 'FROM') {
    // what expands to every column of a table (`*`, `t.*`, `COLUMNS(…)`) is none that a name says, so the planner reads all of its columns
    const found = starsOf(tokens)
    node.star_all = Boolean(node.star_all) || found.all
    node.star_of = [...(node.star_of ?? []), ...found.of]
  }
  if (clause === 'FROM') {
    node.from_table = readFrom(reader, tokens)
  }
  else if (clause === 'WHERE') {
    node.where_clause = conditionOf(tokens)
    nested(reader, tokens)
  }
  else {
    nested(reader, tokens)
  }
}

/** The FROM of a SELECT: tables, subqueries and functions, joined by commas and JOINs */
function readFrom(reader: Reader, tokens: Token[]): Node {
  let at = 0
  const item = (): Node => {
    while (isWord(tokens[at], 'LATERAL'))
      at++
    const token = tokens[at]
    if (!token)
      throw new UnreadableQuery('from')
    let result: Node
    if (isPunct(token, '(')) {
      const end = closing(tokens, at)
      const inner = tokens.slice(at + 1, end)
      if (isWord(inner[0], ...QUERY_START)) {
        readQuery(reader, inner)
        result = { type: 'SUBQUERY' }
      }
      else {
        // a bracketed join: `(a JOIN b ON …)`
        result = readFrom(reader, inner)
      }
      at = end + 1
    }
    else if (token.kind === 'word' || token.kind === 'ident') {
      const path: string[] = [token.text]
      at++
      while (isPunct(tokens[at], '.') && (tokens[at + 1]?.kind === 'word' || tokens[at + 1]?.kind === 'ident')) {
        path.push(tokens[at + 1]!.text)
        at += 2
      }
      const tableToken = tokens[at - 1]
      if (isPunct(tokens[at], '(')) {
        const end = closing(tokens, at)
        nested(reader, tokens.slice(at, end + 1))
        at = end + 1
        result = { type: 'TABLE_FUNCTION', function_name: path.at(-1) }
      }
      else {
        const [table, schema = '', catalog = ''] = [...path].reverse()
        result = { type: 'BASE_TABLE', catalog_name: catalog, schema_name: schema, table_name: table, alias: '' }
        hide(result, 'table_token', tableToken)
        if (path.length > 3)
          result.table_name = path.join('.')
        // `wetterdienst.dwd.observation.daily.climate_summary`: the parts after the first word are the name of a table of the page
        if (path.length > 1 && path[0]!.toLowerCase() === TABLE_NAME_ROOT) {
          result.catalog_name = ''
          result.schema_name = ''
          result.table_name = path.join('.')
          result.wetterdienst = path.slice(1)
          hide(result, 'source_at', [token.start, tableToken!.end])
        }
      }
    }
    else {
      throw new UnreadableQuery('from')
    }
    // [AS] alias [(columns)], then what changes the columns of the table (PIVOT, UNPIVOT), which makes it opaque
    if (isWord(tokens[at], 'AS'))
      at++
    const alias = tokens[at]
    if (alias && (alias.kind === 'ident' || (alias.kind === 'word' && !NO_ALIAS.has(alias.upper)))) {
      result.alias = alias.text
      hide(result, 'alias_token', alias)
      at++
      // a list of column names renames the table's columns: none of a condition's is then read as one of it
      if (isPunct(tokens[at], '(')) {
        at = closing(tokens, at) + 1
        result.opaque_columns = true
      }
    }
    while (isWord(tokens[at], 'PIVOT', 'UNPIVOT', 'TABLESAMPLE')) {
      if (isWord(tokens[at], 'PIVOT', 'UNPIVOT'))
        result.opaque_columns = true
      at++
      while (tokens[at] && !isPunct(tokens[at], '('))
        at++
      if (isPunct(tokens[at], '(')) {
        const end = closing(tokens, at)
        nested(reader, tokens.slice(at, end + 1))
        at = end + 1
      }
      const next = tokens[at]
      if (next && (next.kind === 'ident' || (next.kind === 'word' && !NO_ALIAS.has(next.upper)))) {
        result.alias = next.text
        hide(result, 'alias_token', next)
        at++
      }
    }
    if (result.source_at)
      reader.sources.set(result.source_at[0], { end: result.source_at[1], aliased: Boolean(result.alias) })
    return result
  }

  let left = item()
  while (at < tokens.length) {
    const token = tokens[at]!
    if (isPunct(token, ',')) {
      at++
      left = { type: 'JOIN', left, right: item(), condition: null, join_type: 'INNER', ref_type: 'CROSS', using_columns: [] }
      continue
    }
    if (!(token.kind === 'word' && JOINERS.has(token.upper) && token.upper !== 'LATERAL'))
      throw new UnreadableQuery('from')
    const words: string[] = []
    while (tokens[at] && !isWord(tokens[at], 'JOIN')) {
      words.push(tokens[at]!.upper)
      at++
    }
    at++
    const join: Node = {
      type: 'JOIN',
      left,
      right: item(),
      condition: null,
      join_type: words.includes('LEFT') ? 'LEFT' : words.includes('RIGHT') ? 'RIGHT' : words.includes('FULL') ? 'FULL' : 'INNER',
      ref_type: words.includes('CROSS') ? 'CROSS' : words.includes('NATURAL') ? 'NATURAL' : words.some(word => ['ASOF', 'POSITIONAL', 'SEMI', 'ANTI'].includes(word)) ? words.find(word => ['ASOF', 'POSITIONAL', 'SEMI', 'ANTI'].includes(word)) : 'REGULAR',
      using_columns: [],
    }
    if (isWord(tokens[at], 'ON')) {
      at++
      const start = at
      let depth = 0
      let cases = 0
      while (at < tokens.length) {
        const next = tokens[at]!
        if (isPunct(next, '('))
          depth++
        else if (isPunct(next, ')'))
          depth--
        else if (depth === 0 && isWord(next, 'CASE'))
          cases++
        else if (depth === 0 && isWord(next, 'END') && cases > 0)
          cases--
        else if (depth === 0 && cases === 0 && (isPunct(next, ',') || (next.kind === 'word' && JOINERS.has(next.upper) && !(['LEFT', 'RIGHT'].includes(next.upper) && isPunct(tokens[at + 1], '(')))))
          break
        at++
      }
      const condition = tokens.slice(start, at)
      join.condition = conditionOf(condition)
      nested(reader, condition)
    }
    else if (isWord(tokens[at], 'USING') && isPunct(tokens[at + 1], '(')) {
      const end = closing(tokens, at + 1)
      join.using_columns = tokens.slice(at + 2, end).filter(token => token.kind !== 'punct').map(token => token.text)
      at = end + 1
    }
    left = join
  }
  return left
}

/**
 * The query as a tree the planner reads: `nodes`, one for each SELECT (its `from_table`, with the joins and their conditions, and its
 * `where_clause`), and the names of the CTEs. Throws {@link UnreadableQuery} for a text with a bracket or a quote never closed.
 */
export function readSql(sql: string): Node {
  const reader: Reader = { nodes: [], ctes: [], sources: new Map() }
  const tokens = tokenizeSql(sql)
  readQuery(reader, tokens)
  const tree: Node = { type: 'QUERY', cte_map: { map: reader.ctes }, nodes: reader.nodes }
  hide(tree, 'tokens', tokens)
  hide(tree, 'sources', reader.sources)
  // `#8` is the eighth column of the table by its place, which no name says: anywhere in the statement (a join's ON and a subquery
  // included, which the clauses the reader takes the stars of do not all hold) it takes every column of every table. `ORDER BY 1`
  // and `GROUP BY 1` are places of the output and are no column of a table.
  hide(tree, 'positional', tokens.some((token, index) => token.kind === 'op' && token.text.endsWith('#') && tokens[index + 1]?.kind === 'number'))
  return tree
}
