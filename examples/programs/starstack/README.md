# Star Stack

Read one observation per line from stdin. Each reply ends with a line containing
a single dot. Run from the repository root with a valvalia compiler and its
adjacent library. The comparison uses Python 3 and rustc.

```sh
V="$VALVALIA_COMPILER"
"$V" run examples/programs/starstack/main.vva --no-store --library-dir "${V%/*}/library" --engine native --grant input --grant out < examples/programs/starstack/fixtures/row.txt
python3 -B examples/programs/starstack/check.py interpreter --through 12
python3 -B examples/programs/starstack/check.py native --through 12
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
1–4, reverse is 0 or 1, fault defaults to 0, and pause is 0 through the frame count.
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
changing its state. For nonzero fault numbers in mode 10 the driver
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

## Kernel measurements

[Timings and counters](timings.md) compare sorting every window with updating
the histograms. This separate entry takes three grants, adding `clock` to
the two streams. Both combiners consume the same prealigned inputs. Never
use the timing entry to estimate the whole pipeline's memory. It materializes
all layers and all answers for comparison. The ordinary stack retains only
the active layers and the next set of proposals.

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
