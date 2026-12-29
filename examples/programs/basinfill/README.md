# Basin Fill

Batch inspection for invented integer grids. From the repository root use a
valvalia executable with an adjacent library directory and Rust on PATH.

```sh
export VALVALIA_COMPILER="$PWD/target/valvalia"
P=examples/programs/basinfill
"$VALVALIA_COMPILER" run "$P/main.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine native --grant input --grant out < "$P/fixtures/map.txt"
python3 -B "$P/check.py" interpreter --through 12
python3 -B "$P/check.py" native --through 12
rustc --edition=2021 -O "$P/witness.rs" -o target/basin-rust
target/basin-rust < "$P/fixtures/map.txt"
```

Use LF text, one period line between requests. The last terminator is optional.
Start with `map WIDTH HEIGHT AREA`, then HEIGHT rows of WIDTH decimal bytes.
Area is 1 or 4 square units. Up to 64 `ask NAME ROW COLUMN` commands follow.
Names use 1–24 ASCII letters, digits or underscores. Coordinates and linear
indices are zero-based. Map prints rows and named indices with ground height.
Every response ends with a period line. Errors give one-based line and field
numbers with zero marking a whole line or batch. A malformed frame has no
partial results. Rust consumes valid frames only.

Limits are 4096 cells, positive dimensions, 64 KiB per request, 2048 requests
and 1 MiB total input, 2 MiB result per frame and 16 MiB total result plus a
terminal batch error. A batch error ends processing. The largest possible
fill is 4096 × 255 × 4 = 4,177,920 cubic units.

Replace `map` with `near` to list every cell, edge status and adjacent
indices in north, west, east, south order. Only existing steps appear.

`spill` prints one row of spill heights per line. Each outlet starts at
its ground height. Removing the smallest tentative cost is safe because
extending a path never decreases its maximum. A cheaper escape would
already have put a cheaper frontier cell on the queue. A value of 256
means unknown internally.

`fill` adds depth rows, checked volume and the first deepest index. Run
`--through 12` to also run a scratch diagonal-step mutation. The corner hole
in [the control pair](fixtures/diagonal.txt) must have no effect on the
center. A hole directly above it drains the center.

`route` answers each ask with name, spill, steps, lower-height test and
the route including both ends. `blocked` means the search one unit lower
failed. `floor` means zero. Breadth-first expansion in ascending neighbor
order gives the shortest path and then the lexicographically first one.

`edit` starts with a fill report and accepts asks, `open ROW COLUMN`
and `close ROW COLUMN`. The frame continues after an illegal edit, printing
the refused line and reason. Every accepted edit prints its increasing
revision, target index, volume before and after, changed indices and new
fill report. Opening runs a decreasing flood from the new drain. Closing
rebuilds from the remaining outlets. Both compare every cell with a fresh
solve. See [a complete cycle](fixtures/edit.txt).

`tiles WIDTH HEIGHT AREA SLOTS` examines the first local solve in each
vertical strip without delivery. Use 1 to min(4, width) slots. Output
lists revision, slot, half-open column range, paired ground and local
spill rows, then each outgoing offer as source, destination and cost.
The mode takes edits only. Cuts never count as outlets, even when a strip
contains just one column. Reopening work starts in the affected strip,
while closing resets them all.

`rounds` uses the tiles header and all edit commands. A trace before
each snapshot gives revision, zero-based round and send counts in slot
order. Each round consumes exactly the preceding round’s offers. The
first round consumes none. A finite offer witnesses an actual route, so
applying it cannot go below the correct height. A new finite value or
strict drop at a sending cell pays for each nonfinal round, at most
256 times per cell between resets. The last round empties every queue
and produces no offers. Every neighboring pair then satisfies the same
relaxation rule, including across cuts. Following any optimal path from
its outlet shows that no cell can still be too high. The program checks
each result against the whole-grid solver before answering queries.

`audit` uses the rounds format and deliberately damages copies of
the first replies. It checks the specific reason for each rejection.
On each following edit it also replays the cheapest offer from the
preceding revision, if one exists, before accepting the undamaged
batches. Even a valid destination and a physically possible height
cannot make an old offer current. The owner checks coverage, completion,
revision, round, unique sender, endpoints, direction, advertised cost and
the full set of improvements before replacing any strip. These checks
alone cannot prove local optimality. The separate serial solve checks the
final field.

`explain` adds edit evidence to rounds. The most recent ask selects the
cell to follow. Each accepted edit prints both routes, the first criterion
that changed (spill, steps, order or same), and the columns crossed at
strip boundaries in traversal order. Change lines give index, old depth,
new depth and signed saved volume. Positive means less fill. The result
names the first cell with the largest absolute contribution, or none.
A separate calculation subtracts the two totals. On the [remote
example](fixtures/remote.txt) the new outlet saves 324 cubic units and
the best path crosses three cuts.

## Measurements

The separate [profile entry](profile.vva) adds only Clock. Give it
rounds frames with distinct interior openings and asks. Each opening
reports whole-grid rebuild (`fresh`), in-place improvement (`lower`),
reset of all strips (`reset`) and retained strip levels (`retain`). Rows
give queue removals, live visits, outgoing offers, rounds and elapsed
nanoseconds. A visit counts a non-stale removal, including repeat work
in later rounds. Query timing includes path verification and the
one-lower search. Its four flood counters are zero. All setup, compilation,
input, output and comparisons between algorithms are outside the timers.

```sh
"$VALVALIA_COMPILER" run "$P/profile.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine interpreter --grant input --grant out --grant clock < "$P/fixtures/speed.txt"
target/basin-rust < "$P/fixtures/speed.txt"
```

[The driver](speed.py) uses four grids of 15 by 5 cells, three openings,
three asks and four slots each. Rust checks each field with full-grid
sweeps until stable. Its measured strip variants start scoped threads
each round. The profile entry runs serial strips. These absolute times
include different scheduling and validation overheads. The driver checks
every counter against Rust and all final levels and routes against Python
before reporting. The [small heap workload](fixtures/reduced.vva)
isolates insertions used by rebuilds. Timings are observations on a
shared host, with no performance threshold.

Observed on Linux x86-64 host `cw-3230e6f51d9e4388b92118f0` with the
68b1964e6 compiler. These are sums across the four workloads for one
run per engine. Rust is the run alongside native, compiled with
`rustc 1.97.0 -O`. No times below include compilation.

| Algorithm | Interpreter ns | Native ns | Rust ns | Interpreter / native |
|---|---:|---:|---:|---:|
| fresh | 2,090,795,228 | 234,520 | 60,341 | 8915.2× |
| lower | 229,810,588 | 26,958 | 15,388 | 8524.8× |
| reset | 3,482,443,553 | 430,778 | 1,603,477 | 8084.1× |
| retain | 1,060,470,247 | 151,776 | 884,288 | 6987.1× |
| query | 150,723,308 | 30,173 | 12,264 | 4995.3× |

Resetting every strip took the most time, especially with the low
passes. Retaining strips on opening cut removals and live visits from
1,054 each to 105, offers from 438 to 49 and rounds from 36 to 25.
Whole-grid improvement cut removals and visits from 900 to 105. The
interpreter took 8,023.6 times native over the five timed operations
combined. The reduced heap insertions took 1,000,044,229 ns interpreted
and 54,453 ns native. That isolates a difference in one operation and
does not attribute the entire application ratio to heap insertion.

## Compiler controls

[Six pairs](fixtures/mistakes) each have an executable `_ok` twin.
[The checker](mistakes.py) requires the first diagnostic at the recorded
site in both languages and compares each twin's value. It adapts only
the return convention and Rust scoped-thread entry.

| Mistake | valvalia | Rust | Corrected value |
|---|---|---|---:|
| Three directions | E_TYPE 3:5 | E0308 3:10 | 4 |
| Row of a local grid | E_BORROW 1:1 | E0515 3:5 | 7 |
| Clear under live row | E_BORROW 4:5 | E0502 4:5 | 7 |
| Overlapping outputs | E_BORROW 8:18 | E0499 8:18 | 4 |
| Reused moved batch | E_MOVE 5:12 | E0382 5:12 | 4 |
| Write to shared border | E_BORROW 2:5 | E0594 2:5 | 4 |

On the same compiler, [a named lifetime with length clauses](fixtures/direct259.vva)
worked and serves both wide and narrow rows. The documented associated
constant initializer list excludes [arrays](fixtures/direct236.vva).
[Returning an array](fixtures/twin236.vva) worked. The compiler also
refused [a captured inferred area](fixtures/direct53.vva) with E_TYPE
at 6:19. [Typing the local](fixtures/twin53.vva) worked.
