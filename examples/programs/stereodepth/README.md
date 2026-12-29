# Stereo depth

Find horizontal shifts between two row-aligned grayscale arrays. Each shift
is a number of pixels. The program reads sample values only, with no camera
access or geometric calibration.

From the repository root, export `VALVALIA_COMPILER` with the absolute path
to the valvalia compiler. Its `library` directory must be alongside it.
The checks require Python 3, rustc, Linux procfs and a writable `target`.
Run them one at a time because they share scratch files.

```sh
P=examples/programs/stereodepth
"$VALVALIA_COMPILER" run "$P/main.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine interpreter --grant input --grant out < "$P/fixtures/pair.txt"
python3 -B "$P/check.py" interpreter --through 13
python3 -B "$P/check.py" native --through 13
```

One line per request, unsigned decimals separated by spaces. Start with
`mode id width height D radius margin`. Mode 1 reads a left row then a right
row for each y, and prints the two decoded arrays. Each row holds exactly
`width` samples. A single shape applies to both arrays. Errors give a one-based field number, or zero for the entire
line. A dot on its own ends each reply.

Mode 2 inserts `direction x y` after the margin. Direction 0 goes from left
to right by subtraction and 1 from right to left by addition. Each output
row gives a legal shift and the opposite center, or `border` if none fit.

Mode 3 takes the same point and prints each prefix length, remaining count
and number actually visited in the tail, including an empty tail.

Mode 4 inspects one point. Each legal shift from 0 to D must have two
complete squares centered on that row. SAD is the sum of absolute sample
differences between the squares. Each line is `shift SAD targetX targetY
firstSource firstTarget lastSource lastTarget` in row-major order.
The final two places are `shift@cost` ordered by cost then shift, with
`-` for a missing candidate. Equal costs occupy separate places.

Mode 5 takes the two arrays directly after the margin. Each line gives
`L|R x y first second choice`. A single candidate passes. With two,
the cost gap must reach the margin. B means border, A means ambiguous.
A decimal choice includes zero.

Mode 6 reports left rows. R means an ambiguous reverse match and D a
disagreement. Counts are B A R D accepted, followed by the histogram at
shifts 0 through D. See `fixtures/reverse.txt`. An accepted right point
can name only one left point. The program verifies that uniqueness per row.

## Limits and checks

Requests use ASCII digits and spaces, terminated by LF or end of input.
The reader retains up to 65,537 bytes per line and rejects any line
longer than 65,536 bytes. Each value must fit 0 to 999,999,999. Width and
height are each 1 to 256, with at most 4,096 pixels per image. D is 0 to
31, strictly less than the width. Pixels times (D + 1) must fit 32,768.
The radius is 0 to 7. A complete odd square must fit, so each sum is at
most 225 × 255 = 57,375. The margin is positive. Samples are bytes. These
bounds apply before allocating image or score storage. Each request has
at most one query, which examines at most 32 shifts.

The shape also bounds the main data arrays and the reply before scoring.
`bounds.vva` allows 4 MiB of logical sample, candidate, audit, scratch
and strip payload. That includes proposed and accepted sums, four slots
and space to merge. The estimate excludes metadata, tags, spare capacity,
the input line and host runtime memory. The separate 2 MiB text budget
allows two cost entries of up to nine bytes per possible edge, 128 bytes
per pixel, 32 bytes per row and 4,096 bytes for fixed output and one retry.
These are per request. Run on a 64-bit target.

The Python harness writes requests, expected output and the actual replies
under `target/stereodepth`. It enumerates eligible pairs once and indexes
each by both endpoints. The Rust witness searches each direction separately
in a scoped call. Run the witness on its own with

```sh
mkdir -p target/stereodepth
rustc --edition=2021 -O "$P/model.rs" -o target/stereodepth/reference
target/stereodepth/reference < "$P/fixtures/reverse.txt"
```

At left x=1 in the first reverse fixture the best score is 1 at right x=0.
That target returns to x=0 at cost 0. The second fixture matches itself.
The check also changes a scratch copy to accept every confident left match,
omitting the uniqueness assertion so the bad value reaches stdout. It
requires the first D to become 1, the corresponding totals to change and
the second reply to stay byte-identical. A crash or unrelated difference
fails the check.

## Running sums and row input

Mode 7 audits running sums. It lists both cost tables in row order
(`costs L|R x y` and all legal `shift@cost` entries), then modes 5 and 6.
For each shift the ring holds one horizontal row per square row, plus a
vertical sum per possible column. The oldest row leaves before its slot
is reused. A pair of complete squares has the same SAD from either end.
Every legal cost is checked by a fresh sum in each direction.

Mode 8 inserts `chunkCount lengths...` after the margin. At most 2h+1
chunks may describe up to h row pairs in total, including empty chunks.
A chunk supplies all its rows before the next one begins. An `early n y`
line gives the answers for y once n input rows have arrived. Top borders
are available with their input row. Bottom borders wait for finish.
`complete` introduces independent incremental totals and the mode 7 report.
A late input error ends with `incomplete field reason` instead. These are
logical delivery boundaries within a single line and its buffered reply.
No sample rows are synthesized. For example,

```text
8 42 3 1 1 0 1 2 0 1 1 2 7 1 9 7
```

Mode 9 adds `slots` (1 to 4) before the mode 8 chunk count. Consecutive
ranges divide D+1 shifts evenly, giving any remainder to the first slots.
Each slot keeps its ring between chunks. The owner merges two distinct
candidates per direction and center, then applies confidence. A second
candidate can be tied with the winner in the *same* range, so one local
winner could incorrectly turn ambiguity into acceptance. The owner checks
the merged rankings against the complete diagnostic costs. Output matches
mode 8 independent of the partition.

Mode 10 inserts `fault batch` after the slot count. Batch numbers start
at zero. Use `0 0` for no fault. Faults 1 through 12 respectively repeat a
range, change the pair ID, omit a result row, exchange two rows, replay
a round, change the input interval, damage a left or right ranking (7 or 8),
corrupt history, change a cost, drop a slot, or misstate operation counts.
The schedule must support the chosen test. For example, exchanging rows
requires a batch that produces at least two interior rows.

Each reply identifies the pair, round, input and shift intervals and slot.
The owner checks all slots, exact row positions, values including absent
places, and both rankings. It reconstructs a column at a time from accepted
history and the chunk to check every cost and proposed ring. This extra
validation costs time and is separate from the running sum kernel. Rejection
prints `retry round reason acceptedRows oldestRetainedRow` and the still
accepted counters. A single retry uses the same input and a fresh round.
No row or ring update from the rejected attempt is released.

A left ranking fault drops the runner-up where possible. A right ranking
fault exchanges the two places. With only one candidate the corresponding
fault removes that candidate. The owner checks that zero entries precede
the winner and exactly one precedes the runner-up, counting equal costs
in shift order. At retry and finish, a separate scan of committed costs
counts reasons from the left and rebuilds the histogram from the right.

## Scoped workers and live input

Mode 13 is mode 10 with `reverse` after the fault batch. The full header is
`13 id width height D radius margin slots fault batch reverse chunkCount lengths...`.
Set reverse to 1 to examine the tagged replies in reverse order after the
join, or 0 for slot order. The serial twin uses mode 10 and omits reverse.
Mode 12 is reserved for the ownership checks and rejected as an input mode.

With two slots, `std::task::update` lets both jobs read the same accepted
state and chunk. Its owner closure receives two owned proposals. For one,
three or four slots, `std::slice::par_for_each` fills separate reply records.
Slot identity persists across chunks and has no dependence on thread
identity. An empty range still owes a reply. Only the owner performs I/O.
The Rust comparison uses scoped threads for the two directions and, for
mode 13, also compares a scoped shift partition with that search.

Use `main.vva` for a whole request per line. To get answers while sending
rows, `live.vva` takes one mode 13 header line including all chunk lengths,
then one line per chunk. An empty chunk needs a blank line. Field numbers
continue across lines. A partial chunk releases nothing. Send EOF after
the final chunk to receive `complete` or the finish error. In this example,
send the first two lines to get `early 1 0 0 D 0`. The next line causes a
retry after a bad history proposal, followed by the next early answer.

```sh
"$VALVALIA_COMPILER" run "$P/live.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine native --grant input --grant out --grant threads=2 < "$P/fixtures/live.txt"
tr '\n' ' ' < "$P/fixtures/live.txt" | "$VALVALIA_COMPILER" run "$P/main.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine interpreter --grant input --grant out --grant threads=4
```

The checks read the first answer through a pipe before supplying the last
line. They compare both cost tables, rankings, answers, summaries and errors
at grants 1, 2 and 4 for one to four slots. They inspect valvalia IR for
paired calls and sample native task counts from `/proc/PID/task`. Grant,
slot count and observed peak are separate quantities. A sample may span
thread starts and exits.

The tested library has no phase, pool or stream calls. A phase could collect
tagged row costs and rankings, grouped by producer in input order with send
order preserved within a group. A pool could keep each slot's horizontal
ring, vertical totals and next row. Rejecting a stale reply cannot undo
a worker's changes, so the accepted history would still need a separate
proposal until commit. Each pool would require one shutdown. A stream's
`None` would retire a producer. An empty chunk here keeps the slot alive.
The program itself must check that a reverse winner points back.

## Work and time

Mode 11 inserts `variant` after the margin. 0 visits each pair of squares
once, adding every difference to a fresh sum. 1 uses the rolling kernel.
2 forces the general rolling path, even at radius zero. A single-sample
window can copy the difference directly into its history and column sum.
The general kernel also counts subtractions of outgoing samples and rows. Integer
operations on addresses and loop counters are excluded.

- `work` gives sample differences, sum additions and sum subtractions.
- `bytes` gives retained ring and column payload, reserved top-two payload
  (two directions × two hits × two 8-byte integers per pixel), and dense
  audit payload (8 bytes per pixel and shift). These are logical payloads.
  Tags, allocation overhead, spare capacity, input and transient copies
  are excluded. Rust retains all incident edges for verification.
- `scores` gives eligible edge count, sum of costs, and sum of
  `(1 + cost) × (1 + leftIndex × (D + 1) + shift)`. All fit usize on x86-64.
  Timing checks also compare the complete tables.

Run the cumulative checks above for timings. They require a monotonic
clock only for the separate profiling programs. For an individual request,

```sh
printf '11 42 3 1 1 0 1 1 1 2 7 1 9 7\n' > target/stereodepth/one
"$VALVALIA_COMPILER" run "$P/profile.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine native --grant input --grant out --grant clock < target/stereodepth/one
target/stereodepth/reference --profile < target/stereodepth/one
```

For 9×7 stripes, constant and shifted texture, D=3 and radii 0 to 2,
each profile reports three intervals in nanoseconds after an untimed
pass. The interval covers computing a full product in memory, including
allocation and ranking in valvalia. Decoding, compilation, printing and
checking are outside. Rust builds incident lists and ranks after timing.
The harness reports medians only after comparing every timed product with
the warm-up and the warm-up with Python. Treat these tiny shared-host
samples as observations, without a speed threshold.

## Ownership controls

Stage 12 runs `fixtures/loans` separately. It requires specific diagnostics
at specific sites for returning a local row, writing through a live window,
aliasing an accumulator, returning an iterator over a temporary, moving the
same strip into two jobs, and joining twice. Each `_ok` twin must run and
reach its assertion. Rust compiles the same files for the first four cases.
The two job cases use Rust scoped handles in sibling `.rs` files.

The other probes under `fixtures` exercise language limits. On the tested
compiler the two branches returning named functions fail even with a result
annotation. Two borrowed `dyn Fn` values work. The trait method returning
`impl Iterator` is unsupported, so the search trait names its associated
iterator type. The custom iterator's `count` override is rejected. Its
inherent `remaining` is constant time. Each probe has a passing twin.
