# Bar Cut

All lengths use the same unit. Each input line contains a command, saw width,
bar count, pairs of bar number and length, piece count and pairs of name and
length. Use ASCII whitespace between fields. Names use 1–24 ASCII letters,
digits, underscores or hyphens. Bar numbers and names are unique within a job.
Numbers have one to six decimal digits. Lengths and IDs are positive. There
are at most eight bars, sixteen pieces and 100,000 search nodes per search.
Errors give the one-based token number and reason.

`stock` reports saw width, bar count, total length and piece count. An empty
order takes zero stock. Run from the repository root with Rust on PATH and
VALVALIA_COMPILER set to the compiler beside the library.

```sh
B=examples/programs/barcut
V=$VALVALIA_COMPILER
"$V" run "$B/main.vva" --no-store --library-dir "${V%/*}/library" --engine native --grant input --grant out < "$B/stock.txt"
stage=11
python3 -B "$B/check.py" interpreter --through "$stage"
python3 -B "$B/check.py" native --through "$stage"
rustc --edition=2021 -O "$B/witness.rs" -o target/barcut-rust
target/barcut-rust < "$B/stock.txt"
```

`one` expects one bar. Read `P name id low high` as a piece and
`K id low high` as the metal lost to one cut. `R id low high` is the new
remainder. All intervals are half-open. Exact fits consume no saw width.
An impossible step gives the one-based order index.

`replay` takes one additional bar number per piece. The first missing, extra,
unknown or impossible assignment is reported by order index. `U id` marks
an unopened bar, `T id low high` a positive offcut. Read the final three
numbers as stock taken, cuts and saw loss.

`plain` takes a node limit after the job. It visits all feasible children
in piece order and returns `best stock cuts id...`, `none` for infeasible,
or `limit` for unfinished. The root and terminal positions each count as
one node. Minimize stock first, then cuts, then the numeric ID sequence.
The checks include all 2,720 ordered two-bar jobs for lengths 2 through 5,
saw 1 or 2 and up to three pieces of length 1 through 4.

For a fixed ID list, consider a used bar of length L with n positive
pieces totalling S. Every piece except its last needs one cut. The last
piece either ends exactly at L, giving S + (n − 1) × saw = L, or costs
another full cut, giving S + n × saw ≤ L. Both conditions suffice because
each earlier prefix still has room for its cut and all later pieces.
[The Python comparison](oracle.py) applies that equation to each complete
ID list and takes the minimum tuple. The planner tries feasible next
placements instead.

[The two exact-fit jobs](exact.txt) also run on a scratch copy with just
the planner's whole-remainder case disabled. The one-piece answer must stay
at 11 units and one cut on bar 1. With both pieces, that change must produce
12 units and two cuts on bar 2 in place of 11 units and one cut on bar 1.

`saved` uses the same visit limit. `stats` appends visits and complete
answers reused. Each search owns a table of at most 4,096 suffix answers.
A hit still consumes one visit. Only finished subtrees, including proved
failures, enter the table. The full key is the order position and every
remaining length in bar number order. Thus a bar is still chargeable
exactly when its length equals its initial length for this job. Keeping
the vector in numeric order also preserves the last tie between equal bars.

`plan` takes the same limit and prints the winning list after a linear
replay. A private `Segment` moves through a sealed clamp by value. The
displaced segment goes into a local vector. A consuming loop saves each
offcut at the end. Its identity and endpoints must agree with the replay.
The checker enforces consumption on normal paths. Geometric coverage and
correct issuance still require checks on the values.

For cumulative checks set `stage` to the last desired checkpoint. The first
six cover stock, one bar, proposed lists, exhaustive search, saved answers
and linear delivery. The matrix uses [a typed fixture](tests/matrix.vva)
to construct jobs without tokenizing a second copy of every input. The
ordinary fixtures and changed planner use the text entry.

`audit` takes a full `list ... total ...` after the job. It returns
`accepted` or `reject token expected`, counting from the word `list`.
The reader advances a covered prefix per bar. Pieces, saw intervals and
final tails must meet edge to edge in that order. Remainders are snapshots.
The Python check colors each individual unit of the original stock instead.

`stop` takes a search limit and the number of pieces already completed,
including zero or all. The three fields separated by ` | ` are the prefix
list, the unfilled names and lengths after `due`, and the list for a fresh
search on just the remaining stock. Each search has its own node limit.
The new job pays for the lengths available at the stop. Original coordinates
survive. Do not add these two stock costs to price a single withdrawal.

The stage 8 check stops at every prefix of the sample winners. Add
`--prefixes` to include all 2,768 stops across the 850 feasible matrix jobs.

`serial` takes slot count (1–4), nodes per slot per pass (0–100,000) and
passes (0–10,000). Their product cannot exceed 100,000. Each slot takes
at most one first-bar branch per pass. The first attempt counts once
even on an impossible bar, then each feasible child costs one visit.
A paused search lists every pending first ID and may offer a provisional
answer. No stock is issued on a pause.

`finish` takes the three serial settings then a delivery rule. Use `normal`,
`reverse`, or `zero` for a zero-node first pass followed by reverse delivery.
To rehearse refusals use `duplicate`, `missing`, `job`, `stale`, `pass`,
`branch`, `slot` or `over`. The owner checks the entire joined set against
the input line, stock revision, pass and first choice expected at each
slot before publishing any result. The stale case starts a new revision
at a zero-piece stop and offers the old joined replies. Between passes
the owner shares the lowest complete candidate cost. Only strictly
more expensive prefixes can be discarded. Every affected ancestor stays
out of the cache.

`bench` takes a policy and positive quantum. `plain` and `saved` finish a
first choice per pass within the total 100,000-visit cap. `keep` resumes
after each quantum. `restart` replays to the same cumulative allowance.
Both use plain search to isolate the cost of rebuilding stacks. The byte
count sums the printable plans sent back each pass, excluding newlines,
envelopes and absent answers. See [measurements](timing.md).

The Rust witness accepts `stock`, `plain` and the benchmark fixtures.
It uses scoped first-choice groups for `plain`, checks winning assignments
with residual lengths, and runs the timing trials serially. Compare only
complete searches across implementations. Rust counts first-choice
attempts and valvalia's recursive `plain` counts the root.

```sh
target/barcut-rust < "$B/exact.txt"
for engine in interpreter native
do
    python3 -B "$B/measure.py" "$engine"
    "$V" run "$B/tests/bucket.vva" --engine "$engine" --no-store --library-dir "${V%/*}/library" --grant clock --grant out
done
```

Only the `measure` entry needs `clock` in addition to input and output.
It reads the same benchmark lines and appends nanoseconds. The standalone
loop reduction uses the clock and output only.

At stage 12 [the twin driver](twins.py) changes one use in each of
six passing sources. It checks the diagnostic code and source line.
Rust shares the illegal second cut, moved rack occupant, outstanding
borrow, moved batch and second join. An early return that abandons a
tail is legal in Rust. The Rust translations replace the linear marker
and use a scoped thread for the join test.
