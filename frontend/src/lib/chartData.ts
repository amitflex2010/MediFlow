export type Cell = string | number | null
export interface Part { name: string; colour: string; values: number[] }

/** Checked together for colour-blind separation, in this stacking order. */
export const GREEN = '#178a50', BLUE = '#2a78d6', RED = '#d03b3b', AMBER = '#c98500'

/**
 * The series of a report table. A table with a "Completed" column is split into parts that add up to
 * the total in column `value`; any other table is the one series in that column.
 */
export function seriesFrom(columns: string[], rows: Cell[][], value: number): Part[] {
  const column = (i: number) => rows.map((r) => Number(r[i]) || 0)
  const at = (name: string) => columns.indexOf(name)
  if (at('Completed') < 0) return [{ name: columns[value], colour: BLUE, values: column(value) }]
  const known = ([['Completed', GREEN], ['Cancelled', RED], ['No-show', AMBER]] as const)
    .filter(([name]) => at(name) >= 0)
    .map(([name, colour]) => ({ name: name as string, colour: colour as string, values: column(at(name)) }))
  const rest = column(value).map((total, i) => Math.max(0, total - known.reduce((sum, s) => sum + s.values[i], 0)))
  return [known[0], { name: 'Open', colour: BLUE, values: rest }, ...known.slice(1)]
}
