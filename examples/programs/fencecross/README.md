# Fence Cross

A van moves from (−1, 1) at tick 0 to (3, 1) at tick 6. Both reports
are outside a two-by-two yard. Linear interpolation puts the van inside
from 3/2 to 9/2. With a three-tick dwell, it qualifies just as it leaves.

```text
trace 6 3 z bay + 0 0 2 2 p 0 -1 1 p 6 3 1 finish
visit bay 3/2 9/2 3/1 left|event 3/2 bay entry|event 9/2 bay threshold|event 9/2 bay exit
```

## Run

Run from the repository root. Set `VALVALIA_COMPILER` to the full path of a
valvalia compiler with its matching `library` directory next to it.

```sh
"$VALVALIA_COMPILER" run examples/programs/fencecross/main.vva --engine native \
  --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" \
  --grant input --grant out <examples/programs/fencecross/fixtures/dwell.in

p=examples/programs/fencecross
mkdir -p target/fencecross
rustc --edition=2021 -O "$p/reference.rs" -o target/fencecross/reference
for engine in interpreter native rust; do
    python3 -B "$p/check.py" "$engine" --through 13
done
```

The commands use Python 3.10 or later, a current stable Rust toolchain and
the valvalia interface at `62613b2df`. The checker uses the absolute path
in `VALVALIA_COMPILER` and disables the store for every invocation.
For ordinary runs, `main` needs only `input` and `out`.

## Route format

Each line is one independent route. Use spaces between fields.
`parse GAP DWELL` reads positive limits in ticks. Then write zero or more
`b TICKS` for increasing positive duration cutoffs. A map has one or more
`z NAME` groups, each with one or more `+ LEFT BOTTOM RIGHT TOP` rectangles.
Use `-` in place of `+` for exclusions. Give distinct names of 1–16 lowercase
ASCII letters. Finally write any number of `p TIME X Y` reports in strictly
increasing time order, then `finish`. The reply echoes normalized records,
or `error FIELD REASON` for a one-based field number (zero for line errors).

Coordinates are integers in −500 through 500. Tick values are integers in
0 through 1,000,000. Each rectangle has positive area. A request can have
16 cutoffs, 64 zones, 256 rectangles in total and 512 samples. The reader
keeps up to 32,768 bytes per line plus one overflow byte. Use `--limits`
with the checker to exercise the larger rejection cases.

Use `clip` instead of `parse` with exactly one rectangle and two points.
The result is `unknown` across a gap, `empty` for zero time inside or
`piece NAME START END` with each time written as a reduced fraction.
The rectangle is open. A difference equal to GAP is still known.
Endpoint samples may both lie outside it.

`edges` adds two bits for equality with the report times (start with
first, end with second). `--full` tests every pair on the 5 by 5 grid
around the open square, including motion exactly along a side.

`yards` prints pieces for each known link in travel order, then map order.
Records are separated by `|`. Responses exceeding 1 MiB return `error 1 output`.
Overlapping inclusions count once. Exclusions remove their edges as well as
their interiors. A missing instant has no duration and does not split a piece.

`visits` lists each `gap FROM TO` in ticks, then
`visit NAME START END DURATION REASON` per zone in map order. A known
absence closes the visit with `left`. A gap or the end of input closes a
visit reaching that sample with `gap` or `finish`, even at a rectangle edge.
A single sample contributes no time. No interpolation crosses a gap.

`trace` appends `event TIME NAME KIND`. Sort by exact time, then name,
then entry, threshold, exit. A threshold at the exact exit counts.
Short visits have no threshold event. Run the outside-endpoints control
with `python3 -B "$p/mutant.py" ENGINE VERSION` for interpreter and native
and each of `good` and `wrong`. The latter changes only a temporary copy.

`scan` adds `total NAME INSIDE COUNT START LENGTH BINS...`. COUNT includes
visits lasting at least DWELL ticks. START and LENGTH give the earliest
longest visit, or two dashes. All stays enter the histogram. A duration on
a cutoff enters the higher bin. With no cutoffs there is one bin.

A clipped endpoint has denominator at most 1,000 and a duration at most
1,000,000 in the denominator. Comparing durations uses at most 10^18 in
a cross product. A total can exceed those bounds. The program accumulates
it in reduced form with base-one-million digits. The Rust comparison builds
a common denominator by prime factors and uses decimal digits.

`index` gives the same report as `scan`. A balanced tree prunes bounds
disjoint from the full box of each link. A miss still advances every
zone so a visit can close. The index is shared read-only during a trip.

`live` accepts up to 128 `cut` markers between reports, even consecutive
ones. A line carries the whole session. Each `batch N` identifies the
number of points seen. Its new gaps, completed visits and confirmed events
are followed by a snapshot of `open NAME START FIRED`. The bit records
whether dwell was reached. Events exactly at the latest sample wait until
the next link or `finish` resolves their order. The `finish` record begins
the last batch and flushes open visits, pending events and zone summaries.

After a cut, optionally give `fix TIME X Y` (at most 16 per session).
An unseen time prints `rejected TIME` and leaves the route intact. Otherwise
`replace TIME` supersedes the prior report with a corrected prefix. Replay
starts just before the batch containing the changed point. Its predecessor
is part of the checkpoint. Later batches resume incremental output.

## Batches and workers

For a recorded request replace `live` with `pair`, `reverse` or `audit` and
use the `threaded` entry. The plain entry rejects these modes with
`error 1 entry`. The number in the grant is the runtime thread budget.
The number of zone groups is always two, including an empty second
group on a one-zone map.

```sh
"$VALVALIA_COMPILER" run "$p/main.vva" --entry threaded --engine native \
  --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" \
  --grant input --grant out --grant threads=2 <<'EOF'
pair 6 3 z bay + 0 0 2 2 z ace + 0 0 2 2 p 0 -1 1 cut cut p 6 3 1 finish
EOF
```

For a pipe with one reply per message, use `listen`. Send the map first
and wait for `ready`. Then send zero or more points followed by `cut` or
`finish` on each line. Send a correction on a line of its own. The reply
uses the same records as the corresponding part of a recorded request.
After `finish` a new map can start. EOF with an open map returns
`error 0 finish`. A malformed line leaves the session intact. The output
limit applies to a single reply. An output overflow ends that session.

```sh
"$VALVALIA_COMPILER" run "$p/main.vva" --entry listen --engine interpreter \
  --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" \
  --grant input --grant out --grant threads=2 <<'EOF'
audit 6 3 z bay + 0 0 2 2 z ace + 0 0 2 2
p 0 -1 1 cut
p 3 1 1 cut
fix 3 2 1
p 6 3 1 finish
EOF
```

[The dispatcher](slots.vva) assigns fixed ranges in map order. Each
`std::task::spawn` receives two closures with owned point batches and
copies of the accepted carry, plus shared read-only route and index.
The carry includes the previous sample, open start and fired bit. Slots
do not depend on thread identity. Both jobs have finished by the return
from spawn. The owner joins once, checks both replies and then appends
the deltas, taking the gaps from slot zero. All I/O and bin callbacks
stay at the owner.

* `pair` checks the left result first. `reverse` checks the right first.
  The [owner checks](verify.vva) cover request ID, route revision, slot,
  range, finish flag, point, gaps, canonical times, carry continuity,
  dwell, closure reasons and the complete event sequence for each stay.
* `audit` tries real superseded replies, a wrong slot, an extra event,
  a changed fired bit when available and a spurious gap. It abandons the
  faulty pair, issues a fresh request at the same revision, and requires
  the old answer to fail. It also [checks coverage](coverage.vva) against
  the map. All possible edge times split a link into cells. At a mediant
  inside each cell, test containment by integer arithmetic and require
  the **entire cell** to agree with the proposed visits. Ordinary runs
  trust the geometry kernel and avoid this extra work.

### Ordering with other delivery models

Only spawn and join are used here. The following would be application
rules for other delivery models.

* A phase groups sends in input producer order and keeps send order per
  producer. Attach the batch number and slot to each message. Regroup
  by batch before merging the two lists of events by time, name and kind.
* For a pool, keep accepted state separate from tentative changes. Rejecting
  a reply does not roll back writes to a worker. Use one shutdown, returning
  slots in map order with their last accepted point, open starts and fired
  bits. Finish clears the opens. The program still owns the revision,
  request, coverage and publication checks.
* A stream delivers one step in slot order. Send an empty result for a
  silent slot and keep it live. Returning `None` retires that producer.
  Flush its last events first. For each step check both slots, coalesce
  the duplicate gap list and apply the same boundary hold as in `live`.

## Checks

Use `--through N` for cumulative stages 1 to 13. The last two include
compiler probes. `--routes-only` skips those probes and `--slots-only`
selects the stage 13 cut and reply cases. The extended checks add 625
point pairs, 729 triples, seeded maps, corrections and all cut placements
on more tiny paths. The Python [oracle](oracle.py) intersects per-axis
time intervals, unions all inclusions and subtracts exclusions across
the route. Rust independently rebuilds each prefix, using scoped jobs
for paired modes. It reads recorded requests. The pipe check drives
valvalia directly and waits for each reply before sending the next line.

```sh
python3 -B "$p/check.py" rust --through 13 --full --limits --overflow
python3 -B "$p/check.py" native --through 13 --threads 2 --full --limits --overflow
python3 -B "$p/check.py" interpreter --through 13 --threads 2 --full --limits
for engine in interpreter native; do
    for width in 1 2 4; do
        python3 -B "$p/check.py" "$engine" --through 13 --threads "$width" --slots-only
    done
    python3 -B "$p/dialog.py" "$engine"
    for version in good wrong; do
        python3 -B "$p/mutant.py" "$engine" "$version"
        python3 -B "$p/mutant.py" "$engine" "$version" --audit
    done
done
python3 -B "$p/sample.py" --repeat 256
```

The ordinary mutant must print `empty` on the example above. The audit
variant must report `error 1 coverage`. `--overflow` generates 12,800
visits to check the reply bound. The Linux sampler checks for `par` in
emitted valvalia IR, builds fresh binaries and checks every repeated
response. It samples `/proc/PID/task`. A sample can span thread starts
and exits, and a peak can miss short-lived threads.

[Paired compiler probes](mistakes.py) exercise a local escape, mutation
under a window, a wrong associated type, aliased mutable views, use
after move and a dropped join. Every passing twin returns 4. Rust
shares the first five. Scope exit can join implicitly in Rust.
On the pinned compiler a written `PartialEq<i64>` and a generic
`PartialEq<U>` bound are unavailable. [Time](time.vva) uses a source
trait for direct and generic comparisons with ticks. The borrowed
[clip](clip.vva) trait uses required methods. The [bucket](summary.vva)
callback takes a concrete time under an associated-type equality bound.

## Timing

Run `python3 -B "$p/speed.py" ENGINE --repeat 3` with each engine.
The valvalia entry `timed` adds the `clock` grant. Each interval starts
after parsing, includes index construction and formatting, and ends before
I/O. The harness checks every full answer before printing any times.

Candidates count rectangles returned by the search or presented to the
scan. Clips count rectangles taken through the exact intersection routine.
After an inclusion covers the whole link, further inclusions cannot add
time. A covering exclusion removes the whole link. Fraction comparisons
count the three comparisons per moving axis requiring rational clipping.
Carried counts open visits at the ends of known links, before finishing.

Rust uses a left-edge index per zone and splits time at every edge line of
its candidates, testing each interval at its midpoint. Its clips column
counts rectangles entering this calculation. Its comparison column counts
ordered comparisons of rational times across the analysis, a different
scope from valvalia's axis counter. Rust timings are for this witness.
