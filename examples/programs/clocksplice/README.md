# Clocksplice

Each ASCII input line is one synthetic field recording. Separate records with
`;` and fields with ASCII whitespace. Interleave devices in acquisition order.

- `M device sample tick` records a shared clap at a known reference tick.
- `E device sample` records an event to place on the reference clock.
- `P device epoch sample` looks up a point after all readings have arrived.
- `I device epoch lo stop_epoch hi` requests a half-open interval.
- `V device epoch low high` finds all samples in an inclusive tick range.
- `D p q` sets one rational drift limit in ticks per sample for the recording.
- `R size` sets the maximum number of events per sorted run.
- `J left right tolerance limit` joins mapped events on two distinct devices.
- `W lo hi left right tolerance size cursor` requests one page of a time window.

Queries can be interleaved with readings and never reset a counter.

Numbers are decimal integers. Devices range from 0 to 31, sample counters
from 0 to 2^63 − 1 and ticks from −4 × 10^18 to 4 × 10^18 inclusive. A trace
has 1 to 1,024 records and at most 65,536 bytes excluding LF. A final LF is
optional. Empty input has no traces.

Any fall in a device's counter starts its next epoch, even on an event.
Within an epoch, identical markers collapse and different ticks at one
counter reject the trace. Distinct markers on the same device must advance
the reference clock strictly, including across resets.

Each consecutive pair of distinct markers in one epoch defines a segment.
For endpoints `(a,A)` and `(b,B)`, evaluate `A + (x-a)(B-A)/(b-a)` at sample
`x`. Round once to the nearest tick, breaking ties toward the later tick.
For example, −1.5 becomes −1. Products too large for u64 use binary long
division with a reduced remainder. The tick difference fits i64.

## Records

A successful trace emits `ok reset_count event_count` followed by one row per
event in the form `device ordinal epoch sample tick segment`. Ordinals count
only events across the whole trace, starting at zero. Epochs start at zero
per device. Segments start at one per epoch. At a shared endpoint use the
earlier segment. A lone anchor covers only its exact sample, with segment zero.

Rows sort by rounded tick, device and ordinal. Unmapped rows follow in
device and ordinal order. They end in `- before`, `- after` or `- unanchored`
according to coverage in that epoch. No segment crosses a reset.

Query results follow the events in request order. A point row is
`p request device epoch sample tick segment`, with the same coverage reasons
as events. A missing epoch ends in `- epoch`. Request numbers start at zero
and are independent of event ordinals.

The [clock library](clock.vva) owns one vector of epochs per device and one
sorted vector of unique markers per epoch. A reading appends at most one
epoch and one marker. Each point lookup selects the device and epoch directly
and binary searches for the first right endpoint at or beyond the sample.
The index uses space linear in the readings and devices. It requires no
counter-sized allocation.

A refused trace emits only `error` and one reason. Length and Encoding
checks precede record processing. Count, Syntax, Range (including invalid
integers), Conflict and Clock apply in record order. The batch continues
after each refusal and exits with status 2 if any trace failed, 0 on success
or 1 on an input read failure.

## Merging recorders

By default each run holds up to 64 events. A single `R` accepts sizes from
1 through 1,024 and applies to the whole recording. Each run sorts by
the same key, with unmapped times above all representable ticks. A
[min-heap of cursors](merge.vva) merges the runs. Removing one event
either advances that run's cursor or retires the run. Only the root needs
repair. This preserves the ordinal and original byte position of every
event, including equal readings. The merged events and the cursors fit
in space linear in the number of events.

## Event joins

A pair matches if its rounded ticks differ by at most `tolerance`, from
0 through 8 × 10^18 inclusive. Each side retains merged event order.
Enumerate in left order, then right order within each left event. The
output `limit` ranges from 0 through 1,024. Each request stands alone.

The header is `j request left right tolerance limit total emitted
unmatched_left unmatched_right state`. State is `complete` if every match
fits or `truncated` otherwise. Each `match left_ordinal right_ordinal` row
names two source events. A truncation adds the first omitted pair as
`cut left_ordinal right_ordinal`, even for a zero limit. Then report
`miss device ordinal` for every mapped event with no partner, left side
first. Matches past the limit still count as partners. Unmapped events
keep their coverage reasons in the ordinary stream.

The [sweep](join.vva) advances the two ends of a matching span in the
right stream. Both move only forward. Count each span by its length and
take the union for right-side misses. The number of pairs is bounded by
1,024²/4 and the sweep expands at most `limit + 1` pairs. Signed tick
differences fit i64 even when adding tolerance to a tick would overflow.

## Intervals

`I` asks about sample units in `[lo, hi)`. Both boundaries may equal 2^63,
so the last counter can be included. A mismatched stop epoch returns
`- reset`. Reversed bounds give `- order` and a missing epoch gives
`- epoch`. No counter automatically wraps or moves to another epoch.

The header `i request device epoch lo stop_epoch hi count` gives the
number of following rows. A refusal replaces the count with its reason.
An empty interval in an existing epoch has count zero. Rows cover every
requested unit exactly once in increasing source order.

- `piece x y start_tick end_tick segment quality` maps `[x, y)`. Round both
  endpoints directly from the segment anchors. Keep even a piece whose
  rounded endpoints coincide. The segment to the right of a shared
  marker owns the unit starting at that marker.
- `gap x y reason` covers the rest. Each unit needs two endpoints on a
  segment. The unit starting at the last marker is therefore `after`.
  Other reasons are `before`, `isolated` for an epoch with one marker,
  and `unanchored` for an epoch with no markers.

## Drift

An optional `D` applies to the whole recording, even when it follows
readings or queries. It takes a numerator between 0 and 2^63 − 1 and a
denominator between 1 and 2^63 − 1. A second declaration gives Syntax.

With the limit enabled a piece has quality `drift` if the absolute change
from the preceding segment's slope in the same epoch strictly exceeds
`p/q`. All other pieces are `good`. The first segment after a reset starts
fresh. Gaps, tick values and segment ownership stay unchanged.

For slopes `u/w` and `v/z` compare `|u*z - v*w| * q` with `p*w*z`.
[Quality calculations](quality.vva) use checked u64 products, falling
back to twelve base-65536 digits. The three factors each have at most
63 bits. Rust compares fractions in signed i128 using successive
quotients and remainders if a checked cross product overflows.

## Inverse lookup

The result is `v request device epoch low high first last` with **inclusive**
sample bounds. If no covered sample maps into the tick range, the last
two fields are `- empty`. Other refusals are `- order` for reversed ticks,
`- epoch` for a missing epoch and `- unanchored` for an epoch without
markers. A lone marker contributes exactly one sample at its own tick.

Rounded ticks are nondecreasing. Binary search for the first sample at or
above the low tick and the first strictly above the high tick. This keeps
the entire plateau when several samples round to one tick and avoids
inventing samples at skipped ticks. Both searches stop at one past the
last marker, which fits u64.

## Recording sessions

For chunked input, prefix a physical line with `@id:` and separate payload
fragments with `|`. The ID is one to twenty decimal digits fitting u64.
An invalid header emits `error - 0 Session`. Empty fragments are allowed,
as are cuts inside a number. For example, this recording has one event.

```text
@31:M 0 1|0 -3;E 0 11;M |0 12 0
```

The logical bytes exclude the prefix, fragment separators and LF. An
accepted session emits `session id bytes records peak` followed by the
usual rows. The peak counts bytes in the longest unfinished record,
including spaces and excluding the record separator. Each event gains
`@offset` after its result, with a zero-based byte position at the start
of its record, before any leading spaces.

```text
session 31 25 3 9
ok 0 1
0 0 0 11 -1 1 @10
```

The streaming reader feeds fragments and 4 KiB reads to the same parser.
It keeps up to 256 bytes of the current record. The existing 65,536 byte
and 1,024 record limits apply to logical sessions. The whole-buffer Rust
reference joins fragments before splitting records.

A refused session emits only `error id offset reason`. Stop at the first
fault and resume at the next line. Report the first excess byte for
Length and the first non-ASCII byte for Encoding, checking length first
on that byte. At each separator and at end of input, report Count or a
record error at the start of the record. The plain format retains its
whole-line checks.

## Time windows

Start a framed recording with one or more `W` records. They replace the
ordinary output after the session header. Each window is half-open
`[lo, hi)` with ordered tick bounds, a device pair and tolerance as for
`J`, and a page size from 1 through 1,024. Start with `-`. A page begins
with `w index offset count next`, where `next` is `end` or a token to
supply as the next cursor. Index counts only window requests from zero.
An invalid cursor gives `w index invalid` with no rows.

Rows appear in the following order, with quality `good` or `drift`.

1. `event device ordinal epoch sample tick segment quality` for mapped
   events in the merged order.
2. In request order, `point request device epoch sample tick segment
   quality` for mapped points and `interval request device epoch segment
   start end quality` for mapped spans clipped to the window. Keep only
   nonempty spans. The ordinary requests retain their original numbers.
3. `flag device epoch segment tick` at the left tick of each changed
   segment, in device, epoch and segment order.
4. `pair left_ordinal right_ordinal` for the window's own tolerance join.
   A pair belongs to the window containing the left tick. This rule
   covers a match across a boundary exactly once in adjacent windows.

The [page scan](window.vva) skips entire spans of pairs and stores at
most one page. Send the same logical recording with the next token.
Fragment boundaries and the leading window requests may change.
The body digest is lowercase SHA-256 over each subsequent logical
record's exact bytes followed by `;`, including the last one. The token
is `offset:hash`, with a positive, page-aligned decimal offset. Hash the
ASCII fields `clocksplice-1 id digest lo hi left right tolerance size
offset` separated by single spaces, using canonical decimal numbers and
lowercase SHA-256. A change to any field invalidates a continuation.
This is a consistency check for local replay. It grants no authority.

## Differential check

From the repository root, set `VALVALIA_COMPILER` to the absolute path of
a verified compiler with its matching `library` beside it. Use Python 3.10+
and Rust 2021 with `rustc` on PATH. The Rust window reference hashes
its input through `/usr/bin/sha256sum`, whose digest the driver records.
Run the following steps separately.
The build driver uses `--no-store` and grants only input, output and status.
It records compiler, library, source, command and artifact hashes in
`target/clocksplice`. A changed input invalidates the affected receipt.

```sh
set -e
d=examples/programs/clocksplice
python3 -B "$d/build.py" check
python3 -B "$d/build.py" rust
python3 -B "$d/build.py" ir
python3 -B "$d/build.py" native
python3 -B "$d/check.py" --ledger replay --interrupt-after 3 || test "$?" = 75
python3 -B "$d/check.py" --ledger replay --resume --time
```

Choose a new ledger name for each fresh comparison. Omit `--interrupt-after`
and `--resume` for one uninterrupted run. The interruption exits 75 after
atomically saving the field fixture, limits and first 16 seed pairs. The
resumed process requires the same builds, driver and ordered input bytes,
rejects duplicate or out-of-order ranges and rechecks saved answers with
Rust. A partial ledger provides credit only for its verified prefix. Ledgers
are private local receipts, assuming a trusted writer and stable checkout.

The original population consists of 7 field and 23 boundary traces with
hand-computed answers, plus seeds 3238789120 through 3238789343 and copies
shifted by 1,000,000,007 ticks. Check all 478 traces in bounded batches.
`--suite original` runs this population alone. `--suite points` compares
2,000 shuffled queries from seeds 21000 through 21019, five additional
lookups among 1,019 markers and six malformed recordings. Exact Python
fractions also check successful generated rows against Rust. The default
includes every suite.

`--suite chunks` covers every single split of two recordings, 80 seeded
fragment schedules and 24 framing and limit controls. `--suite intervals`
checks 120 intervals plus malformed requests. Python assigns each source
unit before coalescing spans and verifies the output again for gaps or
overlaps. Rust cuts at interior marker coordinates and uses signed i128
for the time at each boundary.

`--suite inverse` enumerates all samples for each tick on 80 small domains
and checks wide endpoints and neighbors. Rust solves the two half-tick
inequalities in signed i128 for wide domains.

`--suite drift` checks equality and both neighboring ticks, near-limit
products, reset boundaries and shifts in both directions. The fixture
uses exact fractions and compares every placement with drift disabled.

`--suite merge` checks 64 interleaved recordings at every run size from
one to the full number of events. Rust always sorts the full stream.
The audit rebuilds epochs and byte offsets from the input, then verifies
the event ordering and that each source ordinal occurs exactly once.

`--suite joins` compares 200 small recordings with the Cartesian Rust
reference. It also covers extreme ticks, malformed requests and 500
events on each side at one tick with a three-pair output limit.

`--suite windows` concatenates pages for 48 sessions, checks their rows
against fresh scans and divides each window at an interior boundary.
It checks changed sessions, bodies, bounds, tolerances, sizes and pairs,
plus malformed cursors and a continuation in a new physical frame.

`--suite held` replays seeds 101000 through 101063 with up to 32
recorders, two epochs, duplicate markers, drift changes, gaps and pair
joins. Each recording runs unshifted and with +1,000,000,007 and
−1,000,000,009 ticks. Also shift all 224 original seeds negatively.
Rebuild source ownership from events and byte positions, check all
translated rows and require detection of a changed tick and a lost pair.

`--suite checkpoint` runs the newest suite in full, all 30 fixed originals, the first 16 seed
pairs and a control batch from each previous feature.

Each child has an empty private working directory and a 600 second timeout,
adjustable with `CLOCKSPLICE_TIMEOUT` in seconds. Compare ordered stdout,
stderr and exit status without normalization and reject any file creation.
Controls alter the expected tick and substitute a different executable.

`--time` rotates all three routes over the first 16 unshifted traces for
five runs. When the held suite runs, repeat on its first four sessions
with both translations, reporting event throughput from the median.
Execution time includes startup, input and output, and interpreter
loading and checking of serialized IR. Build timings are separate.
