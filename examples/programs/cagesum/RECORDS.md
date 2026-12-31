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

## Residual sets and undo

The evidence operations use bit `d-1` for digit `d`. They share a table
throughout one process. The legacy classifier retains its own mask encoding
and work accounting. A residual cage is described by unused digit bits, open
cell count and remaining sum. Group the 512 sets by count and sum. Within a
group, retain the subsets of the unused bits and cache their union. The four
low bits suffice at width four. The table has 460 count and sum slots and at
most 512 cached unions per slot. Only queried nonempty groups allocate a cache.

`C<TAB>width<TAB>unused` prints all feasible groups in increasing order of
count and sum, separated by a space. A group is
`count/sum/union=set,...` with masks in ascending decimal order. The
empty set gives `0/0/0=0`. An impossible pair has no entry. A digit in
this union is compatible with the cage's remaining count and sum. A
placement also requires absence from its row, column and box.

`U<TAB>blank puzzle<TAB>grid<TAB>order` requires an ungiven puzzle, a
valid solution and a comma-separated permutation of cell indices. It fills
the cells in that order and reverses every placement. A successful line
starts with `undo N` for N placements, then one space and
`cell/row/column/box/unused/count/sum/union/candidates` per restored
cell, in undo order. The three unit fields are used digit masks. A bad
input or restoration gives `error`. The audit stores and compares every
mutable board field around each placement. The table contains only
functions of a residual key and survives undo. Rust recomputes the fields
from each prefix without any undo state. Python also checks all sets by
walking submasks, including zero.
