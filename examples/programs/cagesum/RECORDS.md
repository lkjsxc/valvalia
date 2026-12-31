# Cagesum evidence records

The classifier accepts the original puzzle grammar in [README.md](README.md).
The additional operations share its stdin and stdout. Each line starts with
a one-letter operation and a tab. Fields in the descriptions below use
`<TAB>` for one ASCII byte 9. All cell and cage indices start at zero.

## Completed grids

`V<TAB>puzzle<TAB>grid` checks the literal answer against the literal puzzle.
The grid has exactly 16 or 81 digits. Each valid record produces `ok`.
Otherwise the result is a rule name, a space and an index. Checks stop at
the first error in this order.

| Rule | Index and ordering |
| --- | --- |
| `shape` | A malformed header or cage field gives 0. Check the given grid, then the answer, before reading cages. Wrong length reports the first missing or extra cell. An invalid digit reports its cell. |
| `partition` | First out-of-range, repeated or excess member in input order, then the lowest unowned cell. Cages are parsed left to right, so a syntax error in a later cage cannot hide a prior duplicate. |
| `given` | First supplied digit that the answer changes. |
| `row`, `column`, `box` | Check each family in that order. Within a family, report the first cell in row-major order repeating a digit in its unit. |
| `repeat` | First repeated digit's cell in cage and member order. |
| `sum` | First cage with the wrong total. |

The validator computes fresh unit sets and cage totals. Rust separately
compares pairs of indices. Neither search order nor candidate tables determine
these results. The fixture driver applies every single and paired rule change
to 20 distinct solutions of each width. It also checks parser edges and all
witness instances from both classifier searches.
