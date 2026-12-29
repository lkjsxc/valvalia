# Delete Preview

Preview a deletion against an in-memory export. A reference runs from a
child to its target. Deleting that target can delete the child by cascade,
empty its field by clear, or prevent the change by block. A child deleted
by another path cannot block the change.

From the repository root, set `VALVALIA_COMPILER` to the compiler beside
its `library/`. This example removes a project and task, leaving one note.

```sh
V=$VALVALIA_COMPILER
D=examples/programs/deletepreview
request='preview|project:A;task:B,project:cascade:A;note:N,task:clear:B|A'
printf '%s\n' "$request" |
  "$V" run "$D/main.vva" --no-store --library-dir "${V%/*}/library" --engine native --grant input --grant out
```

```text
plan
delete A 0 - -
delete B 1 A project
clear N task B
allowed
removed project A
removed task B
row note N 1 task:-
.
```

## Records

Each stdin line has `verb|export|roots` with an extra argument for some
verbs. Separate rows by semicolons.
Each row starts with `table:ID` and has zero to two comma-separated
`field:rule:target` or `field:-` entries. Rules are cascade, clear and block.
IDs are globally unique. All names have one to sixteen ASCII letters, digits
or underscores and cannot start with a digit. Roots are distinct IDs separated
by commas. Empty exports and root lists are valid. Each answer ends with a dot
line. Error locations count rows and fields from one in input order. Row zero
means the request and then item numbers count roots. Zero means the whole item.

The limits are 256 rows per export, 131072 bytes per record, 2048 records,
524288 input bytes and 1048576 output bytes. Batch errors replace all answers.
The ordinary entry reads stdin and writes stdout. It accepts an optional
thread grant, which defaults to one. There is no database or file access.
The check uses Python 3 and Rust 2024. It writes inputs, expected answers,
the Rust executable and actual replies to `target/deletepreview/`.

Use `validate` for just the row and root counts. `index` prints each target
and its incoming `child.field` entries in byte order. The program checks this list against
a scan of the export, including targets with no children.

`cascade` lists all IDs reached through incoming cascade references,
including the requested roots. Empty roots reach nothing.

`reasons` lists deletions by shortest distance then ID. A row records its
ID, depth, parent ID and field. Roots use dashes. Ties choose the smallest
(parent ID, field) in byte order. `why:ID` follows those entries to a root.

`effects` adds all clears and blocks, each ordered by child ID and field,
then the verdict. Only surviving children can block. The first two records
in [effects.txt](fixtures/effects.txt) distinguish retaining an early block
from waiting until every incoming cascade has been followed.

`preview` includes the trial. A blocked verdict keeps every row and edit
count intact. Otherwise removed names appear in deletion order and each
cleared field counts as one edit. Rows appear by ID and fields by name.
The audit removes records from a tree map and retains views of the original
input buffer. Row names remain readable even after the map has been dropped.
The working copy is private. Before returning, the owner checks that all
surviving target numbers still resolve to the original names and that edit
counts, field order and the sorted row permutation agree with the trial.

`verify|export|roots|candidate` accepts a preview with its lines joined
by slashes, omitting the terminal dot. The verifier checks a decreasing
witness for every non-root, then the distance inequality on every cascade
edge. Together these exclude disconnected cycles and longer paths. A
separate reader checks order, effects, verdict, audit and every remaining
field directly against the original export. It accepts only the canonical
spelling, including decimal counts and distances.

`again|export|roots|second` requires a blocked first request, then tests
the second root list on the same working copy.

## Slot protocol

`rounds:N` rehearses one to four serial slots. Child row number modulo N,
counting from zero, chooses its slot. Each depth line counts proposals
from each slot, including zero for idle slots. A slot advances only after
the owner receives one reply from every slot. The final lines are reasons.

`groups:N` uses the same slots for cascade and a separate final phase.
Each slot returns clear and block lists for its children after closure.
All replies must arrive before any trial change. Output matches `preview`.

`split:N` additionally rotates the second cascade field into the next
slot. The first case in [split.txt](fixtures/split.txt) gives Z two
equal-length causes in different slots when N exceeds one. X wins over Y
even though the edge through Y has the smaller field name. Final edits
still belong to the slot of the whole child.

`retry:N:fault` changes one delivery after the join, using `missing`,
`duplicate`, `depth`, `export`, `request`, `phase`, `progress` or `slot`.
Prefix with `step-` to corrupt a cascade round instead of the final pass.
For payload faults `omit`, `repeat` and `redirect`, the owner changes one
field occurrence in a copy of a nonempty batch. These also take `step-`.
The separate `late` fault submits a complete depth-zero reply set after
depth one joins. It requires at least one child at depth one.
The owner checks the envelopes before opening the payloads. It keeps the
good replies and retries without rerunning workers or installing a rejected
cursor. This tests delivery errors among local workers, without authentication
or recovery from a trap.

`replace:N|export|roots|old-export` injects a real final reply from the old
export. Both exports must accept the same roots. `cancel:N|export|roots|second`
cancels after the final barrier and starts a new request on the same slots.
After an allowed trial in these modes, surviving indexed edges migrate to
their compacted numbers. The program compares both the refreshed slots
and the transferred name and reverse maps with fresh indexes, then checks
every reverse lookup against a scan.

## Running scoped work

Prefix `groups`, `split`, `retry`, `replace` or `cancel` with `jobs:` for
scoped work. Use `reverse:` for the same work with delivery reversed after
each join. The unprefixed versions are the serial reference.

```sh
printf '%s\n' 'reverse:split:2|t:Y;t:X;t:Z,f:cascade:Y,g:cascade:X|Y,X' |
  "$V" run "$D/main.vva" --no-store --library-dir "${V%/*}/library" --engine interpreter --grant input --grant out --grant threads=2
```

Each slot owns a reverse index and the next depth to process. The slot
persists across rounds even if the executing thread changes. Two slots
use `std::task::update` for both cascade and final replies. Its callback
collects the two owned answers. Other widths use
`std::slice::par_for_each` with one separate mailbox per slot. Workers
read the same immutable frontier or complete deletion set. They return
numbers for rows and fields, including any error location. The owner
keeps all text, I/O and trial mutations.

The owner requires one reply for each slot and checks export, request,
phase, depth and proposed progress before using a payload. It stages
each layer, checking source fields and coverage, then resolves ties and
advances all cursors. It checks closure against forward edges before
dispatching the final pass. A final scan checks for missing clears and
blocks. Versions are local to one input line.

A future phase operation could collect producers' answers in input order.
A pool could reject a superseded reply. A worker that advanced a cursor
or discarded an index bucket before acceptance would keep that change
on rejection, risking skipped work on retry. The program still needs
phase, depth and field checks, and must stage cursor changes. In a stream,
`None` would retire a producer. An idle slot here must send an empty batch
because a later depth may reach its children. These three APIs are design
comparisons only. The tested compiler supplies none of them.

## Reproduction

Run each command separately with Python 3 and Rust 2024 available.

```sh
mkdir -p target/deletepreview
rustc --edition=2024 "$D/reference.rs" -o target/deletepreview/reference
printf '%s\n' "$request" | target/deletepreview/reference
python3 -B "$D/check.py" interpreter --through 13
python3 -B "$D/check.py" native --through 13
python3 -B "$D/check.py" interpreter --through 13 --exhaustive --limits
python3 -B "$D/check.py" native --through 13 --exhaustive --limits
```

The cumulative run includes the scratch mutant, the six ownership pairs,
small speed cases and scoped execution. Add `--threads` to select only
the scoped cases. That check follows both calls from `update` through
`spawn` to paired calls and a join in the freshly emitted valvalia IR.
It runs the same IR at grants of 1, 2 and 4, comparing all replies and
errors byte for byte with serial delivery, Rust and the Python oracle.
Native sampling also needs Linux /proc.

`--exhaustive` selects 1,000 three-row exports with roots A and A,B.
For each, Python intersects all closed supersets of the roots, enumerates
simple paths and computes the trial from untouched rows. Rust uses a queue
and scans the original fields, with scoped workers in the grouped checks.
`--limits` adds the 256 and 257 row cases and a 131073-byte record.

The scratch mutant keeps a block on B when A is marked, although B later
disappears via C. The check requires the extra B.lock block, denied verdict
and unchanged three rows, with the same depths and causes. Deleting only
the B-to-C cascade field leaves both versions blocked with identical rows.

On host `cw-3230e6f51d9e4388b92118f0` each engine matched 178 serial
requests and 358 replies at each grant. For each native sample the owner
read 512 copies of the first split case. Every output byte matched.
The sampler polled the process's Linux task directory and the `Threads`
field of its status file, including the main thread.

| Grant | Slots | Peak task entries | Peak Threads | Samples |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 2 | 1 | 1 | 22 |
| 1 | 4 | 1 | 1 | 26 |
| 2 | 2 | 2 | 2 | 123 |
| 2 | 4 | 2 | 2 | 114 |
| 4 | 2 | 2 | 2 | 114 |
| 4 | 4 | 5 | 7 | 300 |

The grant bounds application concurrency. These two observations count
OS threads at different instants. A separate four-slot run also showed
three tasks at grant two. The samples cannot establish how many calls
were executing at once or explain the excess task counts.

## Measuring discovery

The separate `timed` entry also requires `--grant clock`. It reads up to
16 lines of `scan|repeats|export|roots` or `index|repeats|export|roots`.
Use 1 to 32 repeats. The ordinary stdin, record and output byte limits
still apply. The program measures only the serial cascade rounds for one
slot, including delivery checks, choosing reasons and sorting. Setup,
parsing, index construction, clearing, printing and compilation are outside
the interval. Every repeat checks the complete trial for stability.

The `counts` line gives worker field visits, proposals, equal-depth alternatives,
borrowed names retained by the export and logical reply bytes. An empty
field has a name but no target name. The export is retained once across
repeats. Count eight 64-bit words for each cascade reply and three per
proposal. The program passes owned records in memory. No wire or allocator
traffic is measured. The Rust clock covers the analogous depth algorithm
and sorting on integer row and field numbers. Rust uses a local vector of
proposals and checks measured causes against its queue after timing.

```sh
python3 -B examples/programs/deletepreview/check.py interpreter --through 11 --speed 24
python3 -B examples/programs/deletepreview/check.py native --through 11 --speed 24
"$V" run examples/programs/deletepreview/fixtures/reduced.vva --no-store --library-dir "${V%/*}/library" --engine interpreter --grant clock --grant out
```

The stage 11 comparison ran on host `cw-3230e6f51d9e4388b92118f0`, valvalia 68b1964e6,
Rust 1.101.0 with `-O`, before adding the staged layer checks. These are
sums for two previews at 24 rows.
The ratio divides interpreter by native time after skipping unused depth
log formatting outside `rounds`. Rust times come from the native comparison
run. Each workload checks all preview bytes and counts before comparison.

| Graph | Method | Interpreter before / after ns | Native before / after ns | Rust ns | After ratio |
| --- | --- | ---: | ---: | ---: | ---: |
| chain | scan | 495859775 / 369646615 | 105978 / 82405 | 5060 | 4,486× |
| chain | index | 190970560 / 111222169 | 42289 / 25197 | 1964 | 4,414× |
| fan | scan | 95774092 / 112387334 | 14757 / 13275 | 2384 | 8,466× |
| fan | index | 84991733 / 72534785 | 11972 / 10580 | 2004 | 6,856× |
| cross | scan | 498126325 / 458381206 | 57988 / 48531 | 3136 | 9,445× |
| cross | index | 350687935 / 336950155 | 28903 / 19526 | 1682 | 17,256× |

The chain visited 1,104 fields by scanning and 46 by index. On the ring
with two incoming steps per row the totals were 1,248 and 96, with 68
proposals including 22 ties. This was the slowest interpreted scan at stage 11.
The [small loop](fixtures/reduced.vva) visited those 1,248 fields in
94,903,288 ns interpreted and 6,582 ns native, with 68 proposals each.
That loop isolates the scan, without delivery, sorting or trial work.
One shared-host observation cannot establish a stable speedup. The fan
scan took longer on the interpreter after the formatting change.

The final run also staged layer contents and checked field coverage before
installing a cursor. Worker visit counts exclude those owner checks. The
chain scan took longest on the interpreter in this sample.

| Graph | Method | Interpreter ns | Native ns | Rust ns | Ratio |
| --- | --- | ---: | ---: | ---: | ---: |
| chain | scan | 428866662 | 107671 | 4608 | 3,983× |
| chain | index | 174687897 | 49022 | 1524 | 3,563× |
| fan | scan | 98406257 | 16902 | 2274 | 5,822× |
| fan | index | 71084355 | 13396 | 1864 | 5,306× |
| cross | scan | 419036168 | 62878 | 2685 | 6,664× |
| cross | index | 327551370 | 33213 | 1552 | 9,862× |

## Ownership controls

The six [passing inputs](mistakes/) are changed one line at a time by
[ownership.py](ownership.py). It checks the first valvalia diagnostic
including code and location, and Rust's code. The mistakes return text
from a local export, clear borrowed storage, remove a borrowed row, lend
one field twice, reuse a moved batch, and write through the worker's
shared snapshot. Rust's worker uses a small scoped adapter to supply the
same shared vector and to call the owner after both jobs return.
