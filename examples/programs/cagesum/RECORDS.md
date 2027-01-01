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

## Propagation

`T<TAB>puzzle` emits a space-separated sequence of forced placements
followed by one terminal word. The work limit belongs to search. A trace
uses only propagation. The Rust command `reference trace` consumes
`puzzle<TAB>trace`, checks each precondition on the grid reconstructed
from earlier accepted words and reports `true` or `false`.

`tag/prev/cell/digit/raw/target/support/mask` gives the previous forced
cell (or incoming branch cell, with 81 for no predecessor), the cell and
digit under consideration, the unused Sudoku unit bits, the cage's
remaining target, its residual union and the intersection of those two
masks. The values describe the state immediately before the move.
Process givens in row-major order. A rejected given produces `G` in this
format with 81 as the predecessor.

1. Scan blanks in row-major order. At the first with zero or one
   candidates, stop with `Z` and digit 0 for the empty set, or place the
   singleton. Use `N` when the unit mask alone forces it and `C` when
   the cage excludes the other candidates. Restart after each placement.
2. With no such cell, scan rows, columns and boxes in that order. Unit
   numbers are consecutive from zero. Within each unit scan missing digits
   in ascending order. At the first with zero locations, end with
   `X/prev/unit/digit`. At the first with one location, record `H` in the
   placement format with an extra `/unit`, place and restart.
3. A completed and validated grid produces `W/grid`. Otherwise
   `B/cell/mask` identifies the first cell with the smallest remaining
   candidate count. This trace alone makes no claim about its children.

For example, row cages summing to ten and givens at cells 5 and 10,
both 1, force a hidden 1 at cell 3 and then another at cell 12. The
trace ends at cell 0 with choices 2, 3 and 4.

## Bounded proof

`P<TAB>puzzle` emits `R1|puzzle|class|body`. The puzzle is the exact
input field, including the work limit and any leading zeros. The body
uses the propagation words above. A `B/cell/mask` now has one
`D/digit` and child body per set bit, from low to high. Visit in
preorder. The incoming branch cell is the child's initial predecessor.
A leaf is a verified `W`, a contradiction (`G`, `X`, `Z`) or `O` for
an unvisited subtree. Use a single ASCII space between words.

Each entered node, including the root, a rejected given or a leaf,
costs one credit. Its entire propagation sequence is included. The
producer can enter at most the lesser of the puzzle limit and 512 nodes.
Once credits run out or two distinct witnesses have appeared, every
remaining required child must be `O`. Zero credits give just `O`.
The original classifier has its own unchanged counting rule.

| Witnesses | Open children | Class |
| --- | --- | --- |
| 0 | none | `none` |
| 1 | none | `unique` |
| 2 | any | `multiple` |
| 0 or 1 | any positive count | `incomplete` |

These are exhaustive rules. Each placement is forced or assigns a
distinct possible digit at the split. Every valid completion extends
one of those children. Only an explicit contradiction closes a branch
without a witness. Missing or damaged evidence cannot establish a class.

Each split assigns at least one new cell, bounding depth by 81 edges.
The producer refuses records over 2,000,000 bytes. A conservative bound
uses 2,000 header bytes, then for each of 512 nodes at most 81 moves of
32 bytes and 144 bytes for its terminal word, edge labels and open
children. Fields in the body use shortest decimal notation. This bounds
a single record. The input stream is held in memory as described in the
[README](README.md).

The Rust command `reference proof` reads `puzzle<TAB>record`. It
reconstructs each parent grid, independently derives the next token,
checks every candidate child and requires the end of the stream. It
returns the verified class, `invalid` or `limit`. The independent
classifier also checks every completed claim without a work limit.

## Independent reader

`K<TAB>bytes<TAB>nodes<TAB>depth<TAB>puzzle<TAB>record` checks a
submitted proof against an external puzzle. Each reader limit uses one
to nine decimal digits. Apply the lesser of each supplied limit and the
format bounds of 2,000,000 proof bytes, 512 entered nodes and 81 edges.
Measure from `R1` through the final word. A root has depth zero. An open
subtree consumes no credit but still has a depth. The processing order
is byte bound, UTF-8, header and puzzle, then depth and credit checks
as each subtree is reached. Edge labels must be complete words before
the child's limits apply.

A verified proof returns its class. `invalid` rejects an unrecognized
record, altered fact, omitted child, false claim or trailing data.
`limit` means the reader stopped at a resource bound. Neither outcome
certifies a contradiction. `incomplete` accepts the evidence while
leaving its mathematical question open.

The reader has no dependency on propagation, candidate tables or the
proof writer. It chooses cage digits in increasing order to solve each
remaining sum independently. It counts possible locations for each
missing unit digit. The parent grid determines each required child
and a copy of that grid receives the new digit. The input cannot supply
a recursion count. The reader checks the grid at every witness, requires
distinct witnesses and consumes the entire proof.

## Seeded source

`G<TAB>width<TAB>seed<TAB>limit` emits
`S1|seed|fully given puzzle|deletion order`. Width is 4 or 9. All
numbers use one to nine decimal digits on input and shortest decimal
on output. The limit is copied into the puzzle for later proof work.
The last field is a comma-separated permutation of zero-based cells.

1. Initialize a 64-bit unsigned state to `seed + 1`. For each draw of
   size `k`, replace the state with `(48271 * state) % 2147483647`
   then return `state % k`. These products fit. A permutation starts
   at `0,1,...,length-1`. For `k` from length down to 2, swap
   positions `k-1` and `draw(k)`.
2. With `side` the box width, permute the row bands then independently
   permute the rows within each band in that order. Repeat for columns.
   Permute the digit indices last. At original row `r` and column `c`
   put `1 + digits[(r * side + floor(r / side) + c) % width]`.
3. Start a cage at the lowest unclaimed cell. Index `[1,2,2,2,3,4]`
   with `draw(6)` for the desired size. List unclaimed orthogonal
   neighbours of any member once each in increasing cell order, skipping
   digits already in the cage. If empty stop growing. Otherwise use one
   draw of that list's size, even for a single option. Append that
   neighbour and repeat until the desired size. Emit the actual digit
   sum and members in growth order. Repeat until every cell is used.
4. Permute all cell indices for the deletion order.

The Rust command `reference source` checks the solved grid, partition,
sums, size, connectivity by graph reachability and the permutation.
Reproducing the numeric stream is checked separately by byte comparison.

## Removal journal

`J<TAB>width<TAB>seed<TAB>limit` runs every proposed removal in the
seeded order. The per-trial limit is 0 through 8 inclusive. The output
is `J1~source~final puzzle~cell/tag/proof~...`. The source is an entire
`S1`. Each proof is an entire `R1` whose binding contains the attempted
puzzle. Start from the complete source. For each cell in order, try a
dot in the current grid, check the proof independently and act as follows.

| Tag | Checked evidence | Action |
| --- | --- | --- |
| A | Unique with the original solved grid | Keep the dot |
| R | Two distinct witnesses | Restore the given |
| E | Open search with fewer than two witnesses | Restore the given |

An invalid proof, a different unique grid or a contradiction makes the
entire operation fail. An E leaves the need for that clue undecided.
A limit of zero keeps all givens. The last accepted removal, if any,
carries a uniqueness proof for the final puzzle.

Bound the journal by 2,000,000 bytes. The bound on `R1` above gives
at most `2000 + 8 * 2736` bytes per trial. There are at most 81 trials
with six bytes of framing each. The generated source and final puzzle
together need fewer than 4,000 more bytes.

The Rust command `reference journal` expects the three tab-separated
generator arguments followed by a tab and the whole journal. It checks
the seed, order, proof and subsequent grid for each trial. It re-solves
completed decisions by assigning whole cage tuples under row, column
and box constraints. This independent search ignores the work limit
and stops after finding two complete grids or exhausting the choices.

## Difficulty and bounded minimality

`M<TAB>credits<TAB>puzzle` returns
`M1~credits~N/C/H/depth/fanout/necessary~label~root proof~cell/tag/proof~...`.
The root uses the puzzle's own budget. N, C and H count ordinary singles,
cage singles and hidden singles in the root tree, including failed branches.
Depth counts edges to the deepest entered node. Fanout counts all candidate
children of the widest split, including explicit open work. Both default
to zero.

For a unique root, try erasing each given separately in increasing cell order.
Use 0 through 8 credits for each fresh trial. Write the width and trial limit
in shortest decimal form and preserve the other grid bytes and cage text.
Restore the original grid before the next trial.

| Tag | Meaning | Required evidence |
| --- | --- | --- |
| N | Necessary | Two distinct solutions after erasure |
| R | Redundant | The same unique solution after erasure |
| U | Unknown | Incomplete evidence |

Count only N trials as necessary. A redundant clue proves the puzzle is
`redundant`. Otherwise, any unknown trial leaves the answer `unknown`.
The label `minimal` requires every given to be necessary and also holds
for a unique puzzle with no givens. This is single-given minimality with
the cages fixed. A nonunique or unsatisfiable root is `inapplicable`.
An incomplete root is `unknown`. Only unique roots have trials.

`A<TAB>credits<TAB>puzzle<TAB>report` returns `ok` for an exact report or
`error` on refusal. The valvalia route regenerates the verified record.
Rust replays the submitted proofs and recounts their tree recursively.
The 4,000,000-byte report limit covers a 2,000,000-byte root, 81 eight-node
trial proofs with framing and the score.

### Two hand audits

* In the 4×4 from seed 94906 (`HARD` in [branches.py](branches.py)), cell
  2 belongs to `4:15,2`, leaving digits 1 and 3. Start with 1. Cage singles
  set cells 6 and 5 to 2 and 4. Ordinary singles set 7, 3 and 4 to 3, 4 and 1.
  Cell 8 needs 1 to finish `3:8,6`, but column zero now has 1 at cell 4.
  Start instead with 3. The cage singles at 15, 3, 5, 8 and 9 and ten
  ordinary singles give `1234341221434321`. Both children close. The
  score is `13/7/0/1/2/0`. No givens remain.
* Seed 97001 with limit 8 leaves `.1............3.`. Cage singles fix
  2, 0, 5 and 8 to 2, 3, 2 and 2. Ten ordinary singles complete
  `3124421323411432`. Erasing cell 1 permits `3214412323411432`
  as well. Erasing 14 instead permits `3124421324311342`. These exchanges
  preserve each affected cage sum, unit and remaining given. The score is
  `10/4/0/0/0/2`. With just one trial credit both searches stop at their
  splits and the label becomes `unknown`.

## Puzzle packs

Use one LF-terminated seed line per board. Its tab-separated fields are
width (4 or 9), seed (0 through 999999999) and trial credits (1 through 8).
Write decimal integers without leading zeros. Seed order and repetitions
are significant. A pack contains one LF-terminated record per seed line.

```text
B1<TAB>ordinal<TAB>width<TAB>seed<TAB>credits<TAB>J1 journal<TAB>R1 final proof
```

The ordinal starts at 1. The library checks it and the seed fields against
the external list. It generates the journal with `J`, solves its final
puzzle with `P`, then checks the complete uniqueness claim with `K`.
Every accepted deletion has already passed its independent reader.

`L<TAB>width<TAB>seed<TAB>credits<TAB>journal<TAB>proof` replays a record
and returns `ok` or `error`. The valvalia replay module regenerates the
source and order, checks each trial proof against the previous accepted
grid, checks every transition, and checks that the final puzzle and its
unique witness match. It uses no search stack. Rust independently
re-solves the completed trials as part of this operation.

A complete record ends at LF. Resume replays each completed record before
extending the file. If the final line lacks LF, generate that one record
again and append only a matching fragment's missing suffix. Extra data,
wrong keys and mismatched fragments fail. A completed prefix can therefore
be checked without the original producer. Use a single writer per pack.
The file is flushed per line. Crash durability depends on its filesystem.

The library reads at most 15 seed bytes and 4,000,065 pack bytes per
`readline`. It refuses records over 4,000,064 bytes including LF and
ordinals above 999999999. With the bounded commands above, a constant
number of single-record buffers suffice independently of pack length.
Python and engine overhead are additional. The command reports peak
record bytes and Linux maximum resident sizes for its process and largest
child separately. These measurements include startup. They do not imply
a hard process memory limit.
