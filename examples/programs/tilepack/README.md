# Tile Pack

Each screen is a grid of four-colour pixels. The packer saves each tile
once across all screens and reflections, then schedules which words to
load into a limited number of slots. The player draws using just the
dictionary, current frame records and slot state.

## Run

Run from the repository root with Python 3, rustc (edition 2021) and a
valvalia executable beside its matching `library/` directory. Set
`VALVALIA_COMPILER` to its absolute path. The checks use Linux for the
native task sampler. Replace 13 with any earlier stage number to stop
there. They build the Rust reference in a temporary directory under
`target/`. Keep Python assertions enabled.

```sh
D=examples/programs/tilepack
V="$VALVALIA_COMPILER"
mkdir -p target
python3 -B "$D/check.py" interpreter --through 13
python3 -B "$D/check.py" native --through 13

"$V" run "$D/main.vva" --no-store --library-dir "${V%/*}/library" \
  --engine native --grant input --grant out < "$D/fixtures/late.txt" > target/late.tp
sed 's/^/play /' target/late.tp | "$V" run "$D/main.vva" --no-store \
  --library-dir "${V%/*}/library" --engine interpreter --grant input --grant out
"$V" run "$D/main.vva" --no-store --library-dir "${V%/*}/library" \
  --engine native --grant input --grant out --grant threads=2 < "$D/fixtures/scoped.txt"

rustc --edition=2021 -O "$D/model.rs" -o target/tile-reference
target/tile-reference < "$D/fixtures/edit.txt"
```

Playing the generated three-screen fixture returns `pixels 3 00110011 22222222 00000000`.

The Rust witness expands tiles to pixel vectors, rebuilds complete frames
and scans later frames for each victim. Its scoped jobs use Rust threads.
It compares the fixture language and serves as a value witness, including
selected error cases. Use the valvalia entry to validate arbitrary records.
Python also decodes emitted bytes independently. For two cells, two slots
and three solid colours it enumerates 9 + 81 + 729 sequences. At each frame,
a dynamic program minimizes over all resident subsets covering the demand
and charges one for each member absent from the preceding subset.

## Requests

One UTF-8 line per request, with whitespace-separated words. All numbers
except packed bytes use unsigned decimal. Frames, rows, columns, cells,
slots and dictionary IDs start at zero. All grids and tile lists go in
row-major order. Most commands start with a verb and a movie.

```text
VERB SIDE COLS ROWS SLOTS FRAMES PIXEL_ROW ...
```

SIDE is 2 or 8. COLS and ROWS count whole tiles. There are ROWS × SIDE
rows per frame, each one word of COLS × SIDE digits from 0 through 3.
See [a grid](fixtures/grid.txt) and [three screens](fixtures/late.txt).
Additional arguments in the table follow the last pixel row.

| Verb | Additional words | Result |
| --- | --- | --- |
| `grid` | | Pixels of each tile |
| `pack` | | Queued words in lowercase hex |
| `mix` | One tile of the other side, one word per row | The same queue including the extra tile |
| `flip` | | Canonical bytes, flip and reconstructed pixels per tile |
| `share` | | Sorted dictionary, distinct needs and ID/flip pairs |
| `lowest`, `best` | | Total loads, then uploads and draws for each frame |
| `why` | Frame number | Each new word and the eligible slots, pins and next uses at that decision |
| `file` | | A complete TP1 record |
| `edit`, `history` | Edit count then rectangles | Decisions and final TP1 record |
| `batch` | Cut in tile rows | Changes, then TP1 |
| `serial`, `scoped` | Cut, reverse flag, trial name, trial frame | Requests, revision, any rejection, changes, TP1 and playback |

A rectangle is `FRAME X Y WIDTH HEIGHT` then HEIGHT strings of WIDTH
pixels. Coordinates start at the upper left in pixels. Edits are applied
in order. The first changed upload frame in `edit` equals FRAMES if no
upload changed. `history` gives the write index within the frame and
both slot/word pairs, using a dash for an absent write. The editor repacks
intersecting tiles, rebuilds sorted IDs, and adjusts the edited membership
in the future lists matched by byte value. Capacity failure rejects just
that rectangle. It checks all screens from saved snapshots after each
attempt, including rejection.

The special form `tiny COUNT SEQUENCE ...` returns one load-count digit
per sequence. Each sequence has one to three two-cell frames, one digit
per solid tile from 0 to 2, two slots, and no separators inside a sequence.
For example, `tiny 2 012200 012211` returns `cost 33`.

## File and playback

```text
TP1 SIDE COLS ROWS SLOTS FRAMES COUNT WORD ... F N SLOT ID ... D SLOT FLIP ...
```

There are COUNT strictly increasing words, each SIDE low-plane bytes
then SIDE high-plane bytes as one lowercase hex token. Bit 7 is the left
edge. Unused low bits must be zero. Try flips 0 (identity), 1 (horizontal),
2 (vertical) and 3 (both) in order. The first lexicographic minimum wins.
The draw applies that same flip to restore the pixels.

Each of FRAMES records begins with F and exactly N upload pairs followed
by D and COLS × ROWS draw pairs. A slot may be written once per frame.
It must be occupied before use. The player checks all fields and counts.
The packer assigns missing IDs in ascending order to the first empty
slot, then to eligible victims. An occupied slot needed anywhere on the
current screen stays pinned. Each write costs one. Draws are free.

Three commands take a TP1 record in place of a movie.

- `play TP1 ...` returns `pixels LOADS` and one word per screen. The
  player consumes one frame at a time and withholds output until the
  trailing-data check succeeds.
- `audit TP1 ...` repacks the decoded movie, reports the minimum, excess
  loads and the first differing write. A different assignment can cost
  the same. A more expensive file can still play exactly.
- `seek PERIOD START TARGET CELL TP1 ...` takes snapshots before the
  uploads at multiples of PERIOD. START must be such a multiple at or
  before TARGET. It returns the entire target screen and explains CELL
  by slot, last upload frame, bytes and flip.

## Limits and errors

The line limit is 524288 bytes before LF. Exceeding it terminates input
with `err bytes 524288`. Other malformed requests produce `err CODE INDEX`,
normally a zero-based token offset including the verb. The first impossible
screen produces `err capacity FRAME REQUIRED AVAILABLE` before publication.
A faulty worker is identified by its row slot. Transport and host allocation
failures are separate from format errors.

- Each tile dimension and slot count is 1–64. Cells per frame are at
  most 1024. Frame count and snapshot period are 1–256.
- Limit the movie to 8192 tile positions and 65536 pixels, and
  positions × slots × frames to 4000000. Validate each factor before
  multiplying. The dictionary has 1 through positions entries.
- An edit request has 1–8 rectangles with positive dimensions entirely
  inside the chosen screen. Positions × edits cannot exceed 16384.
  A tiny query accepts 1–1000 sequences.
- Input and output use only the granted streams. The main entry has
  optional scheduling authority, defaulting to width one. The benchmark
  alone requests the monotonic clock. The driver limits each child to
  240 seconds or less and stores intermediate files under `target/`.

## Typed packing

[Format](format.vva) supplies the plane family and a constant.
[The implementations](bits.vva) use the qualified constant and repeat
the inherited projection in the method result. Both lengths reach one
const-generic function returning `[u8; N * 2]`. A mixed queue uses two
variants containing boxed arrays and lends slices at output.

On compiler `62613b2df`, the short `Self::SIDE` path in the implementation
gave E_TYPE. Spelling the inherited result as `[u8; 2]` gave E_TRAIT.
The qualified path and `Self::Plane<u8>` worked. The documented absence of
`Box<[u8]>` explains the E_TYPE on coercing a boxed array to a boxed slice.
See [associated types and the library](../../../docs/language.md).

## Why look ahead works

At a miss, pin every current hit and each tile just loaded. Compare a plan
that evicts A with one that evicts B, where B's next use is later or absent.
Until A or B is needed again, mirror all other choices. If the first plan
drops B, the second drops A and their contents agree. Otherwise the first
demand among the pair includes A. The second plan already holds A and can
spend the saved load on B if necessary, even if both occur together.
Equivalently, give the second plan a virtual copy of the first plan's cache
after that frame, deferring any speculative load until its first demand.
This never adds a load and never touches a current pin. Repeating the exchange
fixes the entire eviction order. Equal next uses allow the lowest slot.

## A late edit

In [the fixture](fixtures/edit.txt), the frames start as AB, CC, AA.
Each letter is a solid tile of value 0, 1 or 2 respectively. The two slots
first hold A and B. C replaces B so A remains free to draw. Changing AA
to BB changes that decision. C must replace A, leaving B resident.
Keeping the original middle upload costs four loads instead of three.

The editor reuses the prefix before the earlier of the first overwrite
and the edited frame, remapping IDs by bytes. This conservative bound can
restart the planner long before the edited frame. It reuses pre-upload
snapshots up to and including the first changed upload frame. Later ones
are rebuilt. An edit that only changes flips leaves all slot histories intact.
Reproduce the deliberately wrong version in an isolated temporary directory
with the same oracle and fixture.

```sh
python3 -B examples/programs/tilepack/mutant.py interpreter
python3 -B examples/programs/tilepack/mutant.py native
```

## Costs

The timing entry reads the same movie after either `full` or `changed`. It
takes an additional `--grant clock`. Terminate each timing request with
LF. One monotonic interval starts after reading pixels and stops after
building the complete TP1 string. It includes dictionary construction,
planning and serialization. It excludes compilation, input, output and
oracle work. The Rust comparison uses Instant in the equivalent interval.
Every measured response must match the independent file, pixel and counter
checks before times are printed.

The repeated run ends with a new screen. The scrolling strip advances two
cells each time. The late workload uses the movie after changing its last
screen. Both strategies start from those pixels. The changed path compares
each tile against the preceding frame. The `packed` count measures logical
tiles encoded. The `visits` count measures demand IDs inspected by forward
queries or use-list entries inspected by cursors, including expired ones.
Constructing the lists takes one insertion per distinct frame demand in
addition to those queries. Loads count writes and bytes count ASCII
without the newline. The final frame needs no future query. Measurements
are short single observations on a shared machine.

## Compiler checks

The six functions in [the passing program](cases/ownership.vva) return 32
in total. [The checker](mistakes.py) changes one line in each. It requires a
specific diagnostic at each site and the same six refusals in Rust, where
a scoped thread supplies the worker handle. A borrowed local cannot escape,
a queued box and a moved row group cannot be used again, shared dictionary
contents cannot be mutated, array lengths must match and a join consumes its
handle. These checks cannot establish that a reply refers to the right
screen or that a valid upload plan is optimal. Those are program checks.

## Two row groups

The cut splits the tile rows into [0, cut) and [cut, rows). Either half can
be empty. Each slot retains the preceding pixels and canonical tiles. Its
first batch covers all assigned positions. Later batches carry row, column,
canonical bytes and flip for exactly the changed positions. Even a zero
count advances one frame. Both groups use a single global dictionary and
eviction schedule.

`scoped` uses [std::task::spawn](../../../docs/language.md#scoped-tasks).
Both calls have completed when spawn returns. The owner joins the worker
answer once, then optionally examines the tagged replies in reverse order
(flag 1). It checks document, revision, request, frame, slot, range, pixels,
positions, bytes and flips before installing either state. The log follows
row order. Slots persist across calls independently of the Linux threads.
Workers have no I/O and receive owned inputs. `serial` uses the same
protocol with direct calls. Both return a file and compare replay with
every source pixel.

Use `ok 0` for ordinary operation. The [sample](fixtures/scoped.txt)
also shows a stale reply and an omission. To exercise rejection on a
given frame, replace `ok` with `document`, `request`, `frame`, `partition`,
`duplicate`, `state`, `missing`, `position`, `content` or `retained`.
The last four operate on the first group. It must contain a change
except for `retained`, which needs an unchanged nonempty group.
`old 0` takes one extra rectangle for frame zero. A real reply from
before that edit arrives alongside a current reply. Rejection checks that
neither state nor the published log changed. A retry gets a fresh request
even though the revision stayed the same. Document IDs are local to one
input line. Replies cannot cross requests from different lines.

The Python check inspects emitted IR, compares complete serial and scoped
records with both witnesses at grants 1, 2 and 4 and samples native Linux
task counts during repeated requests. Grant, logical row slots and sampled
tasks are distinct. A sample may span task starts and exits.

### Other delivery models

The pinned library has no phase, pool or stream API. These are ordering
considerations for a possible port.

- A phase groups sends by producer in input order and preserves send order
  in each group. Give each send a frame number. Pair corresponding frames
  across producers and concatenate by increasing first row.
- A pool should store proposals separately from accepted rows. Rejecting a
  stale reply would leave worker mutations intact. Install both results
  only after the application checks them. Shut down once to recover both
  accepted pixel and tile histories in slot order, plus any uncommitted
  proposals for disposal.
- A stream would give one step per live slot in slot order. Keep both
  producers live for all frames. Send an empty batch for an unchanged
  or empty partition. Returning None retires the producer for the stream.
