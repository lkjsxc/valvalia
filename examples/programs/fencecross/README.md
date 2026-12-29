# Fence Cross

Run from the repository root. Set `VALVALIA_COMPILER` to the full path of a
valvalia compiler with its matching `library` directory next to it.

```sh
"$VALVALIA_COMPILER" run examples/programs/fencecross/main.vva --engine native \
  --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" \
  --grant input --grant out <examples/programs/fencecross/fixtures/route.in

p=examples/programs/fencecross
mkdir -p target/fencecross
rustc --edition=2021 -O "$p/reference.rs" -o target/fencecross/reference
for engine in interpreter native rust; do
    python3 -B "$p/check.py" "$engine" --through 11
done
```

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
The rectangle is open. Endpoint samples may both lie outside it.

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
