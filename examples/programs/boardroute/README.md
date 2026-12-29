# Board Route

From the repository root with a compiler and its sibling library, Rust 1.97
and Python 3.11 on PATH, run the cumulative checks.

```sh
export VALVALIA_COMPILER=/home/coder/workspace/vva-compilers/main-68b1964e6/valvalia
for engine in interpreter native; do
    python3 -B examples/programs/boardroute/check.py "$engine" --through 12
done
```

One request per line on standard input. `board TOP BOTTOM` expands slash-separated
rows of dots and hashes. A dash denotes an empty row and a tilde no rows.
`cell TOP BOTTOM LAYER ROW COLUMN` prints the zero-based layer-major, row-major
index and tile. Each dimension is at most 16, each layer at most 64 cells.
Input is bounded at 64 KiB per run and 4096 bytes per line. Replies share
a 1 MiB budget plus a final error line. Only input and out are granted.

## Grid and input

This is a small offline grid model. It produces no fabrication files. It
has no clearance, diagonal moves or constraints on bends. A cell number is
`(layer * height + row) * width + column`. Layer 0 comes first. Rows run from
top to bottom and columns from left to right. A hash blocks a cell. Both
layers must have the same positive row count. The longest row determines
the positive width. Missing cells at the right are free. A short row and
an actual empty tile give the same answer inside the rectangle.

Commands below start with the command name, the two layers and a net list.
Separate fields with ASCII spaces. Each of up to eight comma-separated nets
has an ASCII alphanumeric name of one to eight bytes and two distinct free
pad numbers. For instance, `A:0:2,B:3:5` reserves four pads, gives A priority
and routes from 0 to 2 and from 3 to 5. Use one to four decimal digits for
numbers. Each pad occupies only its own layer. Other nets can never enter
it, even when the owner failed to route.

| Command | Remaining fields | Reply |
| --- | --- | --- |
| `pads` | none | Source and destination per net |
| `track` | One comma-separated path per net, including pads | Replayed paths or the first geometric error at a zero-based step. A missing end is located one past the last cell. |
| `find` | none | Best path for the first net or `none` |
| `explain` | none | Like `find`, with the full reason on failure |
| `route` | none | Serial routes and copper owners |
| `edit` | Zero to eight edit batches | Initial state and each subsequent state, fully recomputed |
| `reuse` | Same as `edit` | Same states, using cached winners when safe |
| `propose` | none | Independent claims, conflicts and priority result |
| `recover` | One fault and one valid edit batch | Rejection, preserved state and fresh retry |

`cost/vias:path` marks unit moves with `-` and layer changes with `v`. Each
via costs three. Every visited cell, including both cells of a via, is
occupied. Supplied tracks must be simple. Two tracks may cross on different
layers. `|012...` lists occupied cells in cell order. Zero means no copper
and each other digit is the owner's one-based position. Pad reservations
survive independently of this map.

`no[...](...)` lists the reachable cells and every distinct blocked neighbor.
`#` marks an obstacle, `pA` a pad and `tA` a track owned by A. A pad takes
precedence where both labels apply. The explanation fixes earlier placements.
A different order might work. Each search settles at most 128 cells. It
removes at most one initial and five incoming entries per cell, with a
tighter bound in practice. Since weights are positive, all predecessors of
a winning prefix settle first. Full prefixes break ties after cost and via
count. Among incoming unit moves only the first settled predecessor can win.
The incoming via competes separately.

## Edits and speculative work

Each batch names at most sixteen cells once each, as in `+4,-7`. A plus
blocks and a minus clears. Assigning the current value is valid. A pad,
duplicate or outside cell rejects the entire batch. Each accepted batch
increments the revision. Semicolons separate states, each giving the revision,
obstacles and complete layout. A rejected edit adds `!reason@index` to the
unchanged state.

The cache retains the old obstacles, layouts and final owner map. At net i
only copper from earlier owners matters. If a blocked or occupied cell has
become available, search again. If only restrictions were added and the old
winner is still legal, its rank cannot worsen relative to remaining paths.
Always recompute failures. Try `reuse .#./... .../... A:0:2 -1`. The detour
is still legal after the edit but the cost drops from four to two.

`propose .../.../... .../.../... A:3:5,B:1:7` shows two paths claiming cell
4. Each `!4=A` names a collision and the earlier owner. `!refresh` marks
a new search for a failure after earlier proposals. Settlement uses every
intervening placement and reports the number of redone searches.

The recovery fixtures in [10.txt](fixtures/10.txt) inject one fault into a
batch. Each request is a separate session. The owner tags the whole board
with an instance, revision, first priority (always zero here) and ordered
net names and endpoints. The receiver checks the permutation, moves, costs
and via counts. Reverse label relaxation checks optimality and greedy
tie-breaking. A fresh flood checks failures. Only a fully replayed result
can replace the published state. Reopening starts another instance at
revision zero. Tags distinguish requests within the session and provide
no authentication across processes.

## Measurements

[11.txt](fixtures/11.txt) gives four five-by-five workloads in order, adding
and clearing one obstacle on an open board, then adding and clearing one in
a narrow passage. The separate `profile.vva` entry accepts these requests
and needs an additional `--grant clock`. It accepts up to 32 fixture lines
in 4096 bytes. The timers bracket routing only, excluding setup, compilation,
comparison, output and proposal measurement. Short single samples include
scheduling noise. Compare counts as well as times.

After both elapsed times in nanoseconds come queue removals for full and
cached routing, their search counts, redone proposals, cache bytes and
proposal bytes, then the complete layout. [sizes.vva](sizes.vva) encodes
the data into temporary byte vectors. Each includes the complete batch
identity. The cache also includes dimensions, obstacle and owner bytes and
the previous answers. Each proposal includes priority, queue removals and
its answer. These are uncompressed payload lengths. They exclude spare
capacity, allocator metadata and worker scratch space.

## Compiler controls

[mistakes.py](mistakes.py) writes each working twin and changed source into
`target/boardroute`. It requires the good result 2 before checking the
refusal code and location. The compiler protects a tile borrowed from a
local row, a live borrow during row growth, a pad returned from a local,
a path after a move, exclusive writes to the same board from two jobs
and the obligation to join a worker answer. Rust checks the first five,
using a scoped thread for the concurrent case. The final obligation is
specific to valvalia. Path optimality, pad ownership, edit validity and
reply freshness remain program checks.

On the tested compiler, `let mut width = 0` inferred the row length type.
A fallback of `&Tile::Empty` was refused with E_BORROW. A named static
supports the same lookup on short and long rows. An explicit `for<'a>`
binder on a returned pad selector was refused with E_UNSUPPORTED. Eliding
the lifetimes on `impl Fn(&Net) -> &Pad` works for different loans.
