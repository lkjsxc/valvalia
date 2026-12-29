# Board Route

Join pairs of pads on a two-layer grid. The router minimizes total cost,
then via count, then the complete sequence of visited cells in numeric
order, with shorter prefixes first. File order determines which net gets
first choice.

From the repository root, select a compiler with its matching sibling
`library/`. The commands below use the tested build from 68b1964e6, Rust
1.97 and Python 3.11. Set the executable path for your installation.
Run the checks one engine at a time. The native sampling check uses Linux
`/proc`.

```sh
export VALVALIA_COMPILER=/home/coder/workspace/vva-compilers/main-68b1964e6/valvalia
for engine in interpreter native; do
    python3 -B examples/programs/boardroute/check.py "$engine" --through 13
done
```

One request per line on standard input. `board TOP BOTTOM` expands slash-separated
rows of dots and hashes. A dash denotes an empty row and a tilde no rows.
`cell TOP BOTTOM LAYER ROW COLUMN` prints the zero-based layer-major, row-major
index and tile. Each dimension is at most 16, each layer at most 64 cells.
Input is bounded at 64 KiB per run and 4096 bytes per line. Replies share
a 1 MiB budget plus a final error line. The entry needs `input` and `out`.
The optional `threads` grant defaults to one.

```sh
P=examples/programs/boardroute
L=${VALVALIA_COMPILER%/*}/library
"$VALVALIA_COMPILER" run "$P/main.vva" --no-store --library-dir "$L" \
    --engine native --grant input --grant out --grant threads=2 < "$P/fixtures/13.txt"
"$VALVALIA_COMPILER" run "$P/profile.vva" --no-store --library-dir "$L" \
    --engine interpreter --grant input --grant out --grant clock < "$P/fixtures/11.txt"
mkdir -p target/boardroute
rustc --edition=2021 -O "$P/model.rs" -o target/boardroute/model
target/boardroute/model < "$P/fixtures/13.txt"
```

Replace `13` in `--through 13` with a stage number from 1 through 12 to
run a prefix. The driver writes the input and independently calculated
answers in `target/boardroute/`. It compares every line with Rust and the
selected valvalia engine. The Rust program is a comparison for the defined
fixtures. The clock entry expects valid measurement fixtures.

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
| `workers` | Slot count, delivery order, up to eight events | States, slot counters, initial proposals and collision cells |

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
removes at most one initial entry plus five entries per cell, with a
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

## Scoped workers

Try `workers ../.. ../.. A:0:7,B:4:3 2 reverse open:+1 -1`. A and B
initially want the same via in opposite directions. The first layout gives
A the via at cells 1 and 5. B uses 6 and 2 instead. The two entries
`1[A@1v,B@2v]=A/5[A@2v,B@1v]=A` identify the zero-based step in each
proposal. The suffix `v` marks a step touching a via. The right side
names the final owner or a dot for unused copper.

Choose 1, 2 or 4 slots and `forward` or `reverse`. Each ordinary event is
an edit batch. An `open:` prefix opens another board with the given change,
tests a late reply from the old instance and retries at revision zero.
The `fault:` events in [13.txt](fixtures/13.txt) damage one field after
join and expose the rejection with the unchanged state. Each state ends
with `@rounds/searches/hits` per slot in slot order, a tilde, each net's
independent proposal, another tilde and contested cells in cell order.

For two slots [dispatch.vva](dispatch.vva) uses `std::task::update`.
Both jobs read one snapshot. The owner examines the tagged deliveries
in either order after the implicit join. The other widths use
`std::slice::par_for_each` with separate mailboxes. The slot for priority
i is i modulo width. A slot with no nets still returns an empty batch
and advances its round. The slot holds its own search buffer and cached
proposals across edits. Each request takes a private copy so a rejected
round cannot change the accepted state. Thread identity never enters
the protocol.

The owner checks the instance, revision, net list, slot permutation,
priority partition, reuse decisions, counters, answers and complete replay.
It restores priority order before placing any copper. The accepted layout
must also equal a serial run. Only the owner does I/O. This comparison
intentionally includes extra validation work and makes no speedup claim.

The pinned library provides scoped tasks. Three possible message orders
illustrate which checks would still belong to the application.

* A phase groups messages by producer in input order and preserves send
  order within each producer. Put proposal j from slot s back at priority
  `j * width + s` and check for gaps and duplicates.
* A pool could reject a late reply after its slots had already changed.
  Keep speculative writes separate until the entire tagged round passes.
  Shut the pool down once to recover the per-slot buffers, counters and
  caches in slot order. Recover the last published layout from the owner.
* A stream could send at most one proposal per slot at each step.
  Deliver in step order then slot order and check the priority tag.
  An empty batch is a completed round with no work. Returning `None`
  retires a producer for the stream.

No phase, pool or stream API is called. The checks inspect both paired
calls in freshly emitted valvalia IR and run the worker cases at thread
grants 1, 2 and 4. Native samples count visible task entries during 256
repetitions. A directory scan may span thread starts and exits. The grant,
slot count and observed peak are separate numbers.

## Independent comparisons

Python enumerates simple paths for boards of up to eight cells, including
all 64 obstacle masks outside pads 0 and 7 on two two-by-two layers.
It relaxes edges repeatedly on larger boards and expands sets for failure
boundaries. Rust computes distances from the destination and chooses the
smallest tight neighbor at each step. Its scoped threads generate
proposals separately from the serial placement reference. The references
predict the rejection of each named damaged message. Actual message
mutation and rejection run in valvalia.

The cumulative check also edits a scratch copy to remove only the cache
guard for newly opened cells. It requires the same shortcut fixture to
return the exact cost-four detour instead of the expected cost-two route.
A compiler refusal, crash, timeout or different mismatch fails this control.
