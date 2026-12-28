# Entity Field

Run a bounded particle field by piping one UTF-8 command per line to stdin.
The only output is a canonical text trace. This example uses the embedded
library, stdin and stdout. The checks additionally need Python 3 and a
Rust compiler supporting edition 2021 and let-else.

From the repository root, set VALVALIA_COMPILER to the compiler executable.

```sh
p=examples/programs/entityfield
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$p/main.vva" --engine native --grant input --grant out --grant threads=2 < "$p/fixtures/10.replay"
nice -n 19 ionice -c 3 python3 -B "$p/check.py" interpreter --through 13
nice -n 19 ionice -c 3 python3 -B "$p/check.py" native --through 13
```

For a first run, try

```text
spawn 0 0 1 0 4 10 2
spawn 3 0 -1 0 1 20 5
tick
damage 0 8 0
tick
save
```

The first tick installs both particles. The next one moves them to x = 1
and x = 2, exchanges their horizontal velocities and reduces health on
handle 0 to 2. Feed the final `load` line back to the program to continue.

## Commands

Separate tokens with whitespace. Arguments are decimal i32 values. Blank
lines have no effect. Each `error REASON` rejects one line without changing
the field. Invalid UTF-8 rejects the whole stream. Input and the output of
one command must fit in memory.

| Input | Effect |
| --- | --- |
| `reset` | Start from tick zero with no allocations or queued work. |
| `new`, `del ID`, `has ID` | Allocate an empty entity, immediately delete it, or check membership. |
| `p ID X Y`, `v ID DX DY`, `mass ID M` | Set or replace a component immediately. Stale handles print `stale ID`. |
| `unpos ID`, `unvel ID` | Detach a position or velocity. |
| `inspect ID`, `audit` | Read position and velocity for one handle, or every current slot plus both dense-to-sparse tables. |
| `join` | Print the position/velocity intersection by handle, with optional mass. |
| `move`, `pairs`, `collide` | Run motion alone, list contacts, or resolve contacts alone. None advances time. |
| `plan [A B]...` | Print the system order subject to each A preceding B, or `cycle`. |
| `spawn X Y DX DY M HP LIFE`, `remove ID` | Queue structural work until the next commit. |
| `damage ID AMOUNT DELAY`, `heal ID AMOUNT DELAY` | Deliver after DELAY intervening ticks. |
| `filter HURT HEAL` | Set inclusive minimum damage and healing at delivery. Both default to 1. |
| `tick`, `state` | Run all systems and print state, or only print state. |
| `save`, `load WORDS...` | Emit a resume command, or replace the entire field after validating the image. |

A handle is generation × 256 + slot, from 0 through 767. The 256 slots
start at generation zero, recycle last released first and retire after
generation two. Allocation failure emits `full`. Position components range
from −100 to 100 and speed components from −10000 to 10000. Mass, initial
health, amounts and thresholds are 1 through 1300. Life is 1 through
1000000 and delay is 0 through 1300000. Each external queue holds at most
4096 items and the last tick is 1000000000. Automatic removals can add up
to two requests per live handle during that tick.

## Tick rules and records

Each tick prints `tick T`, followed by ordered effects. The five numbers
in `plan` name these systems, with the lowest ready number winning ties.

0. Motion advances each joined row by one whole velocity. Fold each axis
   through a period of 400 and point inward on exact wall landings.
   `wall ID MASS` records a net sign change on either axis, once per entity.
   Missing mass defaults to one for this record.
1. Contacts use squared distance at most 16. Scan nine width-five cells,
   floor-dividing negative coordinates. Resolve unique pairs in increasing
   handle order. A missing velocity skips the effect. Exchange the velocity
   component along the larger absolute separation, choosing x on a tie.
   `hit A B AXIS` records the exchange. Mass does not affect the exchange.
2. Events due now run in insertion order. A filter rejection prints
   `filtered TAG ID`, a missing health component prints `miss TAG ID`,
   and delivery prints `TAG ID SIGNED_DELTA NEW_HP`. Clamp to 0 through
   1000 after each event. Queue deaths in handle order only after healing.
3. Age decrements remaining life and queues expirations in handle order.
4. Commit executes requests in insertion order. Each success prints
   `spawn ID`, `remove ID`, `death ID` or `expire ID`. Each deferred removal
   logs `drop ID TAG` from actual destructors for present components in
   lifetime, health, mass, velocity, position order. A later request for
   the old handle prints `stale REASON ID`, even after slot reuse.

The tick ends with `state T`, zero or more `entity ID X Y DX DY M HP LIFE`
records in handle order and `end`. A dash denotes a missing value.

## Checkpoint format

`load 1 T HURT HEAL` is followed on the same line by nine sections. Each
starts with a record count. The parser checks counts, component ownership,
duplicate keys, the complete free stack and trailing words before committing.

1. One status per slot. Live slots use their generation. Reusable slots
   use the negative of their next generation. Retired slots use −3.
2. Reusable slot indices in stack order, bottom first.
3. Position triples ID X Y in dense order.
4. Velocity triples ID DX DY in dense order.
5. Mass pairs ID M in handle order.
6. Health pairs ID HP in handle order.
7. Lifetime pairs ID LIFE in handle order.
8. Deferred changes in submission order. Tag 0 precedes one removal handle,
   tag 1 precedes the seven spawn arguments.
9. Events in insertion order, each as ID SIGNED_DELTA REMAINING_DELAY.

The two dense orders are observable through `audit`. Other component
columns need no layout information. Pending targets may already be stale.

## Verification

The Python dictionary model and Rust ordered maps both enumerate all pairs.
The harness compares complete ordered bytes and injects a missing sparse
repair in a scratch copy. That copy must change exactly `v 2 5 6` to
`v 2 -`. The replay fixture has ten ticks. Every split from zero through ten
emits a snapshot, resets, consumes the same bytes, re-emits the image and
runs the suffix. Both models and the selected engine must match the full
trace. Malformed image cases have separately written diagnostics.

## Timing

From stage 11 the harness also calls `--entry timed --grant clock` with the
same input and output grants. This entry treats a line containing `stop`
as a batch boundary, reports elapsed monotonic nanoseconds, resets and
starts another measurement. Each batch includes parsing, execution,
formatting and writes. It excludes compiler startup, initial input read
and field creation. The clock is unnecessary for ordinary replay.

The harness reports three samples and their median for each workload,
checking every trace against both models. Sparse moves 100 of 200 entities
for two ticks. Dense installs 64 particles and resolves all 2016 contacts
on the second tick. Churn queues one particle per tick for 50 ticks,
detaching the preceding velocity and replacing that particle each time.

## Ownership checks

Stage 12 checks five pairs of shared Rust and valvalia sources in
`probes/`. The invalid member of each pair must produce the expected
diagnostic at the expected site. The corrected twin executes assertions
under Rust and the selected engine. Cases cover growth during a mutable
query, aliased velocities, a retained local event, reuse after moving a
command and a component returned from a destroyed world.

## Parallel discovery

For ordinary replay the optional `threads` grant defaults to width one.
With `--grant threads=2`, native Linux can run one arm on the caller and
the other on a sibling thread. The interpreter supplies the reference
execution. Both arms borrow the same grid, scanning disjoint ranges of
dense position rows. Only the lower handle emits a pair. Each arm orders
its results and the caller merges them before applying any effects.

Stage 13 compares 20 seeded worlds at widths one and two to both serial
models. It exercises cross-partition contacts, interleaved handle order
after removal, delayed events, expiry and generation reuse. A separate
native build runs eight dense scans while the harness samples that child’s
Linux task count in `/proc`. The reported count is a lower bound because
a short-lived thread may finish between samples.
