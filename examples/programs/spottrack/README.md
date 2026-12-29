# Spot Track

Work with invented point detections from consecutive frames. Send one movie
per UTF-8 line on standard input. A period on a line by itself ends each
reply. The owner reads the whole batch into memory. A movie has at most
32 frames. Choose a batch that fits host memory.

Run from the repository root. Export `VALVALIA_COMPILER` as the absolute
path to the prebuilt valvalia binary with its adjacent `library`. The
checks use Python 3.10 or newer, a Rust compiler with scoped threads
and `Option::is_none_or`, and Linux procfs for the native sampler.

```sh
V=$VALVALIA_COMPILER
P=examples/programs/spottrack
"$V" run "$P/main.vva" --no-store --library-dir "${V%/*}/library" --engine native \
  --grant input --grant out < "$P/frames.txt"
python3 -B "$P/check.py" interpreter --through 13
python3 -B "$P/check.py" native --through 13
mkdir -p target
rustc --edition=2021 -O "$P/reference.rs" -o target/reference
target/reference < "$P/frames.txt"
```

Choose `--through N` for a cumulative prefix from 1 to 13. Use the
two `exhaustive.py` runs below separately for the longer grid. The serial
tracker requests only input and output. The final stage also checks the
paired calls in freshly emitted IR and runs both thread and serial cases.

## Movies

Use `frames|0 7 -1 2 3 4 5|1|2 6 1 0` for an inventory. Separate frames
with pipes. Each frame starts with its number followed by zero to six
whitespace-separated triples of signed decimal integers, tag x y. Tags
are unique within a frame and fit i64. Coordinates run from −10000 through
10000 inclusive. Use 1 to 32 frames numbered from zero without gaps, so at
most 192 tracks can start. Inventory treats every detection as a new
track, numbering in frame then tag order. Rows give the frame and count,
then one new ID and triple per spot. Errors give the one-based frame row
(zero for the header), one-based word and reason. A rejected movie emits
no partial results.

Use `predict|0 4 -2 1|1|2 9 -1 0|3` for calibration with a known
single path. Each prediction gives frame, ID and two reduced fractions
before observing that frame. Two consecutive misses end the path.

`edges 5|0 0 0 0|1 7 3 4 2 5 1` supplies a known path up to the last
frame and asks which spots in that frame are within radius 5. Allowed
pairs list ID, tag and squared distance by distance then tag. All radii
are integers from 0 to 100000. A sighting interval and the forecast
horizon are each 1 or 2. In half units the largest absolute prediction is
20000 + 4 × 20000 = 100000, so each difference is at most 120000.
A cost is at most 2 × 120000² = 28800000000 quarter units, and four
times the squared radius is at most 40000000000. Even 192 such costs
sum to less than 6 × 10¹², within i64. Tags enter comparisons only.

`assign 2|0 1 1 0 2 3 0|1 7 2 0 8 -1 0` inspects one transition.
Maximize matches, then minimize total squared distance, then prefer
the least tag list in ID order with misses last. The table keeps the
best prefix for each used subset. Up to 12 active tracks fit in a
36-bit order key with a three-bit digit per ID rank. Both an unused
rank and a miss have distinct codes outside the six real tag ranks.

`paths 1|0 1 0 0|1|2 3 1 0|3 4 2 0` follows a whole movie.
A match resets consecutive misses. The second consecutive miss closes
a track permanently. After assignment new IDs go to unclaimed spots in
tag order. Each path header gives ID, state, last real frame, sighting
count, gap count and total cost. An `at` row gives frame, tag, x, y
and match cost (zero for a birth). Each `gap` names a missed frame,
including a final or closing miss.

`walk` gives the same report as `paths`. The latter looks up IDs and
edits one field at a time. The former makes a second ordered map walk
using an owned plan. It lends history and totals together under a returned
track, builds a child edit locally, then updates the parent's totals.
On the pinned compiler a mutable map item cannot escape its iteration
and returning the child through a method is refused.

`audit R` prints predictions, permitted pairs, decisions and totals
for every frame before listing paths. `compact R` keeps totals and
paths. A total gives frame, matches, births, misses (including closing
misses), closures and squared cost. Both modes replay decisions from
the original detections, checking increasing track IDs, complete spot
coverage, age, cost, birth order and the full resulting paths.

`slots 2 3 alternate reverse` requests an audit with radius 2, three
persistent slots and reversed reply delivery. Choose 1–4 slots,
`alternate` (round-robin IDs) or `blocks` (round-robin consecutive
pairs), then `forward` or `reverse`. The local tables include the
empty set and every feasible exact subset. The owner reconstructs keys
from owned actions, checks round and slot identity, merges disjoint sets
and verifies the winner against the unsplit table.

Run the full grid one engine at a time.

```sh
python3 -B "$P/exhaustive.py" interpreter
python3 -B "$P/exhaustive.py" native
```

The commands check 1536 complete three-frame audit reports, each
again with reversed spot order. Each row is a subset of x = 0, 1, 2 at
y = 0 with x as tag. Radii are 0, 1 and 2. The Python oracle enumerates
partial injections with Fraction coordinates. The Rust solver memoizes
suffixes, visiting tags in ascending order before skipping a match.

`commit` exercises the same slot protocol. Delivery checks every packet
against the current slots and owner plan before writing. A separate
ordered map solves the movie again one frame at a time and checks all
paths, gaps, costs, slot ownership and ID allocation after each commit.

`retry` cancels the first proposal pass every frame. It rejects the
superseded replies, a repeated source when possible, a bad packet frame,
corrupt IDs, costs and tags, and a double claim whenever two detections
exist. After a good retry it rejects the repeated commit. Each rejected
delivery compares all slot state before and after. The transcript must
be identical to one ordinary commit, even on empty frames.

## Scoped execution

Use the same header as `slots` with mode `parallel`, `offers`,
`shutdown`, `journal` or `verify`. The ordinary `parallel` report must
equal a serial audit byte for byte. For example, run the five requests
in [parallel.txt](parallel.txt) from the repository root.

```sh
for engine in interpreter native
do
  for width in 1 2 4
  do
    "$V" run "$P/main.vva" --no-store --library-dir "${V%/*}/library" \
      --engine "$engine" --grant input --grant out --grant threads="$width" \
      < "$P/parallel.txt"
  done
done
target/reference < "$P/parallel.txt"
```

The owner retains one to four slots across all frames. Two slots use
`std::task::update` on one immutable snapshot. The owner receives two
owned proposal tables, optionally reverses delivery after the join,
checks their identities and merges them. Other widths use independent
mailboxes with `std::slice::par_for_each`. A second pass installs the
owner's validated edits over disjoint mutable slots. All I/O stays
at the owner. A later worker pool could keep threads alive across
frames. The owner would still need to reject stale proposals and
prevent two slots from taking the same detection.

`offers` includes the local tables in delivery order before each
frame. A `sheet` names the frame, zero-based slot and number of offers.
An `option` line gives the subset mask, total cost and action count.
Bit zero means the smallest signed tag. Each `take` gives ID, tag and
cost. A `skip` gives the missed ID. The `selected` line denotes the
one exact set adopted by the owner for that slot.

For each scoped offer, the owner checks whether its assignments could
be improved while preserving the set. Give each track one token, a
tag or a miss. Draw an edge from each donor to each eligible recipient,
weighted by the change in the recipient's cost and then the change in
its base-eight order key. Any permutation of tokens decomposes into
cycles. An improvement exists exactly when a cycle has negative weight
in lexicographic order. [The check](exchange.vva) relaxes these edges
from all sources for at most as many sweeps as tracks. It tests every
feasible set, even a losing one. The driver substitutes a valid but
inferior choice for a losing set, first by cost, then by tie, and
checks an agreeing control with the same substitution.

`shutdown` also emits `live` with the remaining count followed by
`last` records giving ID, last frame, tag, x, y and consecutive misses.
Two owned slots go through `std::task::spawn` and one worker join.
Every exit returns the full paths and any live positions. The owner
checks each path's timeline and costs against the input and accounts
for every detection, including the last sightings of closed paths.

`journal` prepends a replayable `verify` request to an audit. The
part after `@` carries one pipe-separated record per frame. Start with
the frame number, then give one action per old live ID followed by
births, all in ID order.

| Record | Meaning |
| --- | --- |
| `t ID TAG COST` | Match at the reduced squared cost |
| `m ID` | First miss |
| `x ID` | Second miss and close |
| `b ID TAG` | Birth |

Use the first output line as another request. Changing the slot count,
layout or delivery order must preserve that journal. Each commit checks
the supplied fields against the freshly merged plan. A missing or altered
field gives a one-based journal row and word. Integers and fractions in
the journal use the canonical spelling emitted by the program. The last
two examples in [parallel.txt](parallel.txt) show the same decisions
under two routings.

A thread grant caps execution and can fall back to serial. The Linux
native sampler runs a 20-fold batch from regular files, checks all
output bytes, and reports both the `Threads` field in process status
and the size of the task directory. A separate high-frequency run on
the pinned build observed peaks of 1, 3 and 5 at grants 1, 2 and 4.
These samples include kernel task lifetime during worker turnover.
They cannot establish how many arms ran simultaneously. The driver
reports samples above the grant explicitly and checks a serial peak
of one. This observation remains open for runtime investigation.

## Solver measurements

```sh
"$V" run "$P/speed.vva" --no-store --library-dir "${V%/*}/library" --engine native \
  --grant input --grant out --grant timer < "$P/speed.txt"
target/reference --speed < "$P/speed.txt"
"$V" run "$P/submasks.vva" --engine interpreter --no-store --library-dir "${V%/*}/library"
```

Only the speed entry also requests a Clock. Replace native with
interpreter for the other engine. Each frame prints its index, the
packed assignment key and cost in quarter units. Two summary lines give
method, summed nanoseconds, eligible pairs, feasible final table entries,
disjoint prefix/offer combinations, peak entries per frame and surviving
first misses. For split tables entries count the local offers combined,
including empty sets. Single uses already constructed rows. Split includes
local edge generation, owned messages and merge validation. Both exclude
input, reporting, slot updates and instrumentation walks. Rust times a
memoized suffix search and, separately, scoped threads enumerating local
pairings and merging by actual tags. These timings include Rust thread
startup. The valvalia split measurement uses serial slots.

One run on shared devmain (Linux x86-64), in microseconds, rounded. Each
time covers one movie. Rust columns came from the native comparison run.

| Movie | Single interpreter | Single native | Rust | Split interpreter | Split native | Rust |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Sparse | 24329 | 6.48 | 9.54 | 105739 | 25.87 | 411.62 |
| Crossing | 41434 | 5.97 | 14.29 | 155230 | 23.96 | 166.26 |
| Dense | 302793 | 47.94 | 147.60 | 866940 | 113.08 | 546.42 |
| Empty | 3723 | 0.89 | 0.55 | 17634 | 5.32 | 93.17 |

The dense split took about 7667 times native in the interpreter.
In separate before/after runs, updating masks in descending order and
visiting submasks of the complement cut dense split time from 1519 to
940 ms in the interpreter and 173 to 124 µs natively. Single changed
from 457 to 329 ms and 59 to 53 µs. The dense case checked 3614
candidate combinations before filtering. The new enumeration visits
1252 feasible combinations, including initial empty-prefix inserts.
[Submasks](submasks.vva) reproduces that count with no grants.
Scheduling and clock resolution affect these samples, especially
the shortest intervals. No timing threshold is part of the check.

## Negative controls

The assignment mutation in [greedy.txt](greedy.txt) takes the nearest
available tag in ID order. On the `assign` example it gives tag 7 to ID
1, misses ID 2 and births ID 3 for tag 8. The unmodified table gives 8
to ID 1 and 7 to ID 2. Moving tag 7 to x = 3 and tag 8 to x = 0 makes
the two programs agree. The driver requires the exact changed transcript
and the agreeing control.


The [six refused inputs](refusals/) each have a single local repair in
[ownership.py](ownership.py). Every good twin must run and give 7.
The driver checks the first diagnostic's location, code and subject.
It also runs the Rust twins. The worker pair uses Rust scoped threads
and the other five share the same body. The six mistakes erase a
borrowed track, lend a history twice, edit through a parent during a
child edit, return a reference into a local frame, read a moved table,
and send one mutable track to both workers.
