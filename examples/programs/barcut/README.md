# Bar Cut

Find a cutting list for named pieces in request order. Minimize the total
original length of the distinct bars used, then the number of cuts, then
the sequence of numeric bar IDs. Each cut starts at the low end of the
remaining bar. This program handles lengths only.

For example, a rack has bars 1 and 2 of lengths 11 and 12. Two pieces of
length 5 fit exactly on bar 1 with one unit lost to the saw. Run from the
repository root with `VALVALIA_COMPILER` set to the compiler beside its
`library` directory.

```sh
B=examples/programs/barcut
V=$VALVALIA_COMPILER
printf '%s\n' 'plan 1 2 1 11 2 12 2 A 5 B 5 100' |
    "$V" run "$B/main.vva" --no-store --library-dir "${V%/*}/library" --engine native --grant input --grant out
```

```text
list P A 1 0 5 K 1 5 6 R 1 6 11 P B 1 6 11 R 1 11 11 U 2 total 11 1 1
```

## Input and limits

Read one UTF-8 command per line with ASCII whitespace between fields.
The entry reads the entire batch into memory. Use a batch that fits in the
available heap. Each line has this form, where each pair repeats according
to the count immediately before it.

```text
command saw bar-count (id length)... piece-count (name length)... arguments...
```

Lengths share a unit. Lengths, saw width and IDs are positive. Input numbers
have one to six decimal digits. Totals in a printed list may have seven.
Names use 1–24 ASCII letters, digits, underscores or hyphens. IDs and names
must each be unique within a job. The rack holds up to eight bars with
a combined length of at most 7,999,992. An order has up to sixteen pieces.
Search is limited to 100,000 visits per job, including saved answers used.
Input errors give a one-based token number and reason. Invalid UTF-8 gives
`error 0 utf8` for the batch.

## Pieces and inventory

`stock` gives the saw width, bar count, total length and piece count. An
empty order takes no stock. `one` expects one bar. `replay` takes one bar
ID per piece and refuses the first missing, extra, unknown or impossible
assignment by order index. `plan` takes a node limit and prints the winning
list. Intervals are half-open and start at zero on each original bar.

| Record | Meaning |
| --- | --- |
| `P name id low high` | Ordered piece from this bar |
| `K id low high` | Metal lost to one saw cut |
| `R id low high` | Remainder immediately after the step, possibly empty |
| `U id` | Bar untouched in this job |
| `T id low high` | Positive tail saved at the end |
| `total stock cuts loss` | Length taken, number of cuts, total saw width lost |

A piece using the entire remainder needs no cut. Otherwise the full saw
width must fit, even if it consumes the last unit. A private linear
`Segment` moves through a sealed clamp by value. A local vector holds
displaced segments until retrieved. A consuming loop saves all offcuts at
the end. The checker enforces consumption on normal exits. Correct issuance
and geometric coverage also require checks on the values.

`audit` takes a proposed `list ... total ...` after the job. It returns
`accepted` or `reject token expected`, counting from the word `list`. The
[reader](audit.vva) tracks a covered prefix per bar. Pieces, saw intervals
and final tails must meet edge to edge. Remainders are snapshots. The
Python comparison marks every individual unit of the stock independently.

## Search

`plain`, `saved` and `stats` take a node limit from 0 to 100,000.
They return `best stock cuts id...`, `none` for infeasible or `limit` for
unfinished. The root and each terminal count as visits. `plain` explores
every feasible child. `saved` reuses completed subtrees, including proved
failures. `stats` appends visits and answers reused.

Each table holds up to 4,096 suffix answers. At capacity, misses still
compute the answer. The key contains the order position and every remaining
length in numeric ID order. The original lengths, offsets, saw width and
orders stay fixed for the lifetime of the table. A bar incurs a charge
exactly when its remaining length equals its initial length for this job.
Keeping distinct equal bars in ID order also preserves the last tie.

For a used bar of length L assigned n positive pieces totalling S, every
piece except the last needs a cut. Either S + (n − 1) × saw = L, or
S + n × saw ≤ L. Both conditions suffice because each earlier prefix
still has room for its cut and all later pieces. [The comparison](oracle.py)
applies that equation to every complete ID list and takes the minimum
tuple. The planner tries feasible next placements.

## Passes and threads

`serial` takes slot count (1–4), visits per slot per pass (0–100,000)
and passes (0–10,000). The product cannot exceed 100,000. Partition the
first choices in numeric order, dealing them to slots in turn. Each slot
works on at most one first choice per pass. Trying the first bar costs one
visit even if the first piece cannot fit. Each later feasible child costs
one visit. A paused search names every pending first ID and may report a
provisional answer. It issues no stock.

A schedule consists of these three numbers followed by a delivery rule.
Use `normal`, `reverse` or `zero` for a zero-node first pass followed by
reverse delivery. [Refusal fixtures](finish.txt) also exercise `duplicate`,
`missing`, `job`, `stale`, `pass`, `branch`, `slot`, `over`, `score` and
`origin`. Changes to delivery happen after the join. A stale batch is
offered to a new owner after a stop before its first cut.

* `finish` takes a schedule and reports completed and pruned counts and the
  decision. `ledger` adds a row per first bar with its retained candidate.
* `work` takes a schedule and issues a checked cutting list once all first
  choices are accounted for.
* `waves` takes a fixed slot count, a wave count (1–32), then one schedule
  per wave. The schedule width chooses how many slots are active. Smaller
  groups rotate through the unfinished slots. Parked records retain their
  stack and table. The pass and visit caps apply across all waves together.
  Stop on completion, refusal or the last wave. [Examples](waves.txt)
  include a zero-node wave between two productive ones.

The owner checks the whole batch against the input line number, stock
revision, pass, active slots and expected first bars. It verifies each
improved candidate before sharing its cost as a bound. Only strictly more
expensive prefixes can be discarded. Every affected ancestor stays out of
the cache. The owner trusts the local search to exhaust its stated branches.

The ordinary entry runs these schedules sequentially. The `threaded` entry
uses [scoped dispatch](parallel.vva) for `finish`, `ledger`, `work`,
`resume` and `waves`. For two active slots, `std::task::spawn` moves both
records into separate calls and the owner joins the worker once, even if
the local answer is perfect. Other widths use `std::slice::par_for_each`.
Workers share a read-only job. Only the owner handles linear stock and I/O.
A thread grant sets a maximum. A future pool could schedule successive
passes on persistent workers. The program would still check the revision
and completeness of the first choices. This version uses no pool API.

```sh
"$V" run "$B/main.vva" --entry threaded --engine native --no-store --library-dir "${V%/*}/library" --grant input --grant out --grant threads=4 < "$B/threads.txt"
```

## Physical stops

`stop` takes a search limit and the number of pieces completed, including
zero or all. The fields separated by ` | ` are the prefix list, the unfilled
names and lengths after `due`, and the list from a fresh search. Each job
has its own limit. The new job pays for the stock available at the stop.
Original coordinates survive.

`resume` takes an initial schedule followed by one to sixteen pairs of
a completed count and a fresh schedule. Each count is relative to the
order still due. A pause or refusal in a later search preserves all
previous lists and outstanding orders.

`audit-stops` takes a stop count, the completed count for each stop and a
complete sequence of lists with their intervening `due` fields. The
[history reader](history.vva) verifies stock continuity and computes a
single withdrawal, total piece length, cuts, loss and final inventory.
For example, the [three-shift case](history.txt) charges 11, 8 and 5 in
the individual searches. The last shift reuses a 5-unit tail, so the
original withdrawal is 19. The reader checks feasibility and accounting.
It does not search for a cheaper assignment.

## Reproducing the checks

Use Linux with `/proc`, Python 3.10 or newer and Rust 1.82 or newer on
PATH. Run both engines separately. Set `stage` to the last desired
checkpoint, 1 through 13. Omit `--prefixes` for just the 22 sample stops
plus the written fixtures. The full run includes all 2,768 stops across
the 850 feasible small jobs. The harness puts temporary files in `target/`
and gives each compiler command up to 900 seconds.

```sh
stage=13
python3 -B "$B/check.py" interpreter --through "$stage" --prefixes
python3 -B "$B/check.py" native --through "$stage" --prefixes
rustc --edition=2021 -O "$B/witness.rs" -o target/barcut-rust
target/barcut-rust < "$B/stock.txt"
target/barcut-rust < "$B/exact.txt"
```

The first six checkpoints cover parsing, one bar, proposed lists,
exhaustive search, saved answers and linear delivery. [A typed fixture](tests/matrix.vva)
builds all 2,720 jobs for two bars of lengths 2 through 5, saw 1 or 2
and up to three pieces of lengths 1 through 4. It compares plain and
saved results. Python checks them against enumeration. The ordinary
fixtures and changed planner use the text entry.

[Two exact-fit jobs](exact.txt) run unchanged against a scratch copy with
only the planner's whole-remainder case disabled. The single piece must
still take 11 with one cut on bar 1. With both pieces the mutation must
take 12 with two cuts on bar 2 in place of 11 with one cut on bar 1.

Stages 7–11 add the reader, stops, slots, joined replies and speed cases.
At stage 12 [the twin driver](twins.py) changes one use in each of six
passing sources and checks the diagnostic code and source line. Rust
shares the illegal second cut, moved rack occupant, outstanding borrow,
moved batch and second join. Rust permits abandoning a tail on early
return. The translations remove the linear marker and use a scoped
thread for the join test.

Stage 13 runs matching serial and threaded fixtures with thread grants
of 1, 2 and 4, checks paired instructions in freshly emitted valvalia IR
and samples native thread counts during 200 repeated jobs per setting.

## Timings

`bench` takes a policy and a positive quantum up to 100,000. `plain` and
`saved` finish one first choice per pass within the total visit cap.
`keep` resumes after each quantum. `restart` replays to the same cumulative
allowance. Both use plain search to isolate the cost of rebuilding stacks.
The byte count sums printable plans returned each pass, excluding newlines,
envelopes and absent answers. See [measurements](timing.md).

The Rust witness accepts `stock`, `plain` with a positive limit and the
benchmark fixtures. It uses scoped first-choice groups for `plain`, checks
winners with residual lengths and runs timings serially. Compare only
complete searches. Rust counts first-choice attempts and valvalia's
recursive `plain` counts the root.

```sh
for engine in interpreter native
do
    python3 -B "$B/measure.py" "$engine"
    "$V" run "$B/tests/bucket.vva" --engine "$engine" --no-store --library-dir "${V%/*}/library" --grant clock --grant out
done
```

Only the `measure` entry needs `clock` in addition to input and output.
It reads the benchmark lines and appends nanoseconds. The standalone loop
reduction uses the clock and output only.
