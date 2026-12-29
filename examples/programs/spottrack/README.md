# Spot Track

Work with invented point detections from consecutive frames. Send one movie
per UTF-8 line on standard input. A period on a line by itself ends each
reply. The owner reads the whole batch into memory.

```sh
V=$VALVALIA_COMPILER
P=examples/programs/spottrack
"$V" run "$P/main.vva" --no-store --library-dir "${V%/*}/library" --engine native \
  --grant input --grant out < "$P/frames.txt"
python3 -B "$P/check.py" interpreter --through 1
python3 -B "$P/check.py" native --through 1
rustc --edition=2021 -O "$P/reference.rs" -o target/reference
target/reference < "$P/frames.txt"
```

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

The longer `python3 -B "$P/exhaustive.py" interpreter` and corresponding
`native` command check 1536 complete three-frame audit reports, each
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
