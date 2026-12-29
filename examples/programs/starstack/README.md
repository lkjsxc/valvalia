# Star Stack

Star Stack removes a sensor background, aligns short exposures against a
fixed reference and combines each moving window. It prints integer tables
and traces one pixel to the original sensor readings.

Read one observation per line from stdin. Each reply ends with a line containing
a single dot. Run from the repository root with `VALVALIA_COMPILER` set to
the absolute path of a valvalia compiler with its adjacent library. The
checks use Python 3 and rustc. The native thread sampler uses Linux procfs.

```sh
V="$VALVALIA_COMPILER"
mkdir -p target
"$V" run examples/programs/starstack/main.vva --no-store --library-dir "${V%/*}/library" --engine native --grant input --grant out < examples/programs/starstack/fixtures/row.txt
python3 -B examples/programs/starstack/check.py interpreter --through 13
python3 -B examples/programs/starstack/check.py native --through 13
rustc -O --edition=2021 examples/programs/starstack/reference.rs -o target/star-reference
target/star-reference < examples/programs/starstack/fixtures/row.txt
```

Use space-separated unsigned decimals. Begin with
`mode width height radius window tolerance frames x y slots reverse fault pause`.
Append exactly three dark grids and then the exposures. Each grid has
width × height bytes in row order. Frames and coordinates start at zero.
Mode 1 echoes the grids. Errors name the zero-based word or the whole line.

Dimensions, window and exposure count are 1–64. Radius is 0–8 with a nonempty
interior. Tolerance is 0–255. The query (x,y) must be in bounds. Slots are
1–4, reverse is 0 or 1, and pause is 0 through the frame count. Write 0 for
fault in normal use. Only modes 10 and 13 allow faults or act on pause.
The line limit is 1,200,000 bytes before LF. A request holds at most 67 × 4096
input samples. Search is limited to two million comparisons across all shifts,
interior pixels and nonreference frames. One score is at most 4096 × 255,
one sum over a window at most 64 × 255. Keep runtime allocation and stack
limits enabled.

## Tables

| Mode | Output |
| --- | --- |
| 1 | Dimensions and settings, darks and raw exposures |
| 2 | Median background and corrected signals |
| 3 | One `shift frame dx dy score` per arrival |
| 4 | Shifts and `source frame x y sensor_x sensor_y value` |
| 5 | Shifts and `pixel frame x y mean present kept [rejected IDs]` by sorting |
| 6 | Same table from histograms, with an internal comparison to sorting |
| 7 | Rolling table with a detailed query after the requested pixel |
| 8 | Group scores, shifts, rolling table and query |
| 9 | Shifts, sources, rolling table and query from serial bands |
| 10 | Mode 9 with a pause and optional retry |
| 13 | Mode 10 with scoped workers |

Stages 11 and 12 have their own checks. The parser rejects those mode numbers.

Try [the drifting star](fixtures/star.txt) in place of the row fixture.
For each arrival, `audit arrival frame sensor_x sensor_y raw dark signal decision`
lists the frames from oldest to newest. The decision is `keep` or `reject`.
Outside coverage the sensor fields through the decision become `- absent`.
The owner reconstructs the middle rank, count, sum, mean and rejected list
from these entries. At the center the third exposure contributes a speck
of 180. The final lower middle is 35 with tolerance 5.

A dash means missing. In a source row it replaces all three sensor fields.
Zero is a valid reading. Each signal is raw minus the median of the three
darks at its sensor location, clamped at zero. At reference (x,y) a shift
looks up (x+dx,y+dy). Search compares the first corrected frame to each new
frame, cropping the reference by the radius on all sides. The least tuple
of absolute difference sum, Manhattan distance, dy and dx wins.

Keep the most recent window, including the latest arrival. Use the lower
middle of present readings, keep the closed interval within tolerance and
round the retained average down. Reject IDs are in arrival order. The count
table uses 256 byte bins, four 64-bit occupancy words and a total per pixel.
It evicts from an aligned queue, using each departing layer's original shift.
With 64 frames a count fits in a byte. A complete queue has at most 262,144
sample slots. Field widths here describe payloads and exclude allocator,
container and interpreter costs.

The Python oracle translates every sensor coordinate for each candidate
and counts cumulative frequencies to find the median. Rust sorts directly.
To check the distinction between missing and zero, run the following with
each engine. The driver changes a scratch copy under `target/starstack`.
It requires the original table, the exact changed right edge in the mutant
and an unchanged zero-shift control.

```sh
python3 -B examples/programs/starstack/check.py interpreter --through 5 --mutant
python3 -B examples/programs/starstack/check.py native --through 5 --mutant
```

## Search rounds

Mode 8 adds `group frame slot dx dy score` (or `idle`) before each
nonreference shift. Candidates in increasing dy then dx order go round
robin to the specified slots. Each group carries a score per candidate
across batches of at most two reference rows. The last batch alone
returns a winner. The owner checks coverage, identities, score bounds
and the reported local minimum before replacing any partial scores.
Reverse 1 presents replies to the owner in reverse order. The group
number restores canonical order. Idle groups cannot win a tie with zero.

## Stack rounds

Mode 9 combines search rounds with disjoint output bands. It prints the
winning shift, source table, pixel table and requested audit after each
arrival. A slot owns rows from floor(slot × height / slots) up to the
corresponding start of the next slot. If there are more slots than rows,
an empty band still answers. A translated lookup can cross an output band
boundary in the shared sensor image.

The first corrected exposure remains the reference. The owner keeps the
remaining raw inputs in reverse order, pops the next one and drops it with
its corrected grid after alignment. Each band proposes one incoming layer
and, once full, a copy of the exact outgoing layer. After checking all
proposals the owner updates each queue and histogram. The window retains
raw bytes and sensor locations for its own covered samples. It holds no
loans into old input grids. The serialized request line remains in the
input buffer through the reply.

## Pause and retry

Mode 10 checks the same tables with a pause after `pause` frames. A pause
at zero happens before the first arrival. Only the ordered queues and
identity cross this in-memory boundary. On resume the owner checks the
origin and correction of every sample, repopulates the histograms and
compares them with a fresh rebuild. This implements no durable storage.

Every proposal identifies the run (input line index), frame, phase, slot
and half-open rows. The owner validates the full proposal set before
changing its state. For nonzero faults in modes 10 and 13 the driver
alters one reply, expects a refusal and repeats the round. The extra line
`retry frame phase slot reason` precedes the successful frame. Search
and stack retries reuse their last accepted state. A failed eviction
leaves the original oldest layer and all its bin counts intact.

| Fault | Change |
| --- | --- |
| 1 | Overlap the first two search batches by one row |
| 2 | Remove the last band's reply |
| 3 | Reuse the previous winner |
| 4, 5, 6 | Change stack run, frame or phase |
| 7 | Change the departing frame in the last band |
| 8 | Reuse a previous score frame number |
| 9 | Extend the last band past the sensor |
| 10, 11 | Change search phase or run |

Faults require two exposures. Fault 1 needs three interior rows, 7 needs
an eviction and 8 needs a third exposure. These are internal protocol
checks. The owner checks score bounds and provenance, trusting its own
worker arithmetic. Python and Rust compute the numerical answer
independently and expect the indicated retry message. They run no
valvalia worker protocol.

## Scoped rounds

Try the [two-slot failed eviction](fixtures/parallel.txt) at each grant.
The reply includes `retry 2 stack 1 departure` before the successful third
frame. The raw images have a nonuniform sensor background. Slot replies
arrive reversed for validation. The owner pauses after two frames.

```sh
for width in 1 2 4; do
    "$V" run examples/programs/starstack/main.vva --no-store --library-dir "${V%/*}/library" --engine native --grant input --grant out --grant threads="$width" < examples/programs/starstack/fixtures/parallel.txt
done
target/star-reference < examples/programs/starstack/fixtures/parallel.txt
```

The entry takes `input`, `out` and optional `threads` (default 1).
The grant limits concurrency. The request's slot count determines how
work and persistent state are partitioned, even when all calls run in
order. The owner handles every read and write.

For two slots [dispatch](dispatch.vva) calls `std::task::update` on the
search state for each row batch and on the stack after choosing a winner.
Both jobs read the same snapshot. After the join the owner receives two
owned replies in argument order. Reverse delivery, when requested, happens
here. For one, three or four slots `std::slice::par_for_each` fills one
private reply cell per slot. Slot records survive calls and can run on
different threads. All paths check identities, consecutive row numbers,
per-row score changes and exact band coverage before accepting a round.

A worker that evicts from its live queue while preparing a reply can leave
it a frame ahead if a sibling fails. Retrying might evict the next layer
too. Here the owner checks the proposed removal against its old queue and
the proposed addition against the current image. Only a fully accepted
set changes any queue. The same rule prevents counting a score row twice.

The library at `68b1964e6` has no phase, pool or stream calls. The following
comparison describes how those protocols would fit this program.

* A phase could collect row batches and a final local minimum per search
  producer, or outgoing and incoming layers per band. It would preserve
  send order within each producer and group producers in input order.
  The owner would still check run, frame, winner and row coverage.
* A pool could retain candidate identities, partial sums, row cursors,
  histograms and queues between rounds. Rejecting a stale reply cannot
  undo a worker's edits. Keep pending changes separate until acceptance
  and shut down each pool exactly once.
* A stream's `None` ends that producer. An idle group, an empty band and a
  pixel with no coverage all require explicit data inside a reply.

The stage 13 check follows both scoped updates and both slice calls to
paired calls in freshly emitted valvalia IR. It compares every reply with
mode 10, Python and scoped Rust at thread grants 1, 2 and 4. For each grant
it also samples `/proc/PID/task` for the native child on 96 identical
requests each with two and four slots, checking all repeated output.
A sample includes the main thread and can span starts and exits. These
counts describe Linux tasks and cannot establish simultaneous work.

On the [timing host](timings.md) with compiler `68b1964e6`, all 81 requests
per grant matched on each engine. The following peaks include the main
thread. A separate preliminary run at grant 2 with two slots reached 3.

| Grant | Peak Linux tasks, 2 slots | Peak Linux tasks, 4 slots |
| ---: | ---: | ---: |
| 1 | 1 | 1 |
| 2 | 2 | 2 |
| 4 | 3 | 4 |

## Kernel measurements

[Timings and counters](timings.md) compare sorting every window with updating
the histograms. This separate entry takes three grants, adding `clock` to
the two streams. Both combiners consume the same prealigned inputs. Never
use the timing entry to estimate the whole pipeline's memory. It materializes
all layers and all answers for comparison. The ordinary stack keeps only the active
aligned layers and pending proposals alongside the reference, dark grid,
unread frames, input line and buffered output.

```sh
python3 -B examples/programs/starstack/check.py interpreter --through 11 --timing
python3 -B examples/programs/starstack/check.py native --through 11 --timing
"$V" run examples/programs/starstack/measure.vva --no-store --library-dir "${V%/*}/library" --engine native --grant input --grant out --grant clock < examples/programs/starstack/fixtures/star.txt
target/star-reference --bench < examples/programs/starstack/fixtures/star.txt
```

Each `work` line gives score terms, peak resident covered samples, logical
histogram bytes and peak logical inspection bytes. Each frame's shift is
followed by row-major `sample middle present kept sum` lines. The final
`ns` line records elapsed nanoseconds for alignment, sorting and rolling.
Run these commands with valid frame data. The Python driver checks every
shift, every sample summary and the counters before printing timings.

## Refusal pairs

The [six pairs](mistakes/) have executable `.ok.vva` twins. The driver
checks the first valvalia diagnostic by location, code and reason and the
first Rust diagnostic by location and code. Both passing programs must
run. Rust uses a scoped thread and unwraps the join result for the worker
case. The function trying to write to the input is identical. The other
five are shared sources.

| Mistake | valvalia | Rust |
| --- | --- | --- |
| Two darks in a three-sample array | E_TYPE | E0308 |
| A slice of a local row after return | E_BORROW | E0515 |
| Free the reference while its score iterator lives | E_BORROW | E0505 |
| Two mutable loans of the same histogram bin | E_BORROW | E0499 |
| Read the moved band | E_MOVE | E0382 |
| Write through a worker's shared exposure | E_BORROW | E0594 |

The score iterator has an opaque return type. The passing twin explicitly
drops the iterator before freeing its reference. Moving the last read
earlier alone still leaves the iterator alive on both compilers.
