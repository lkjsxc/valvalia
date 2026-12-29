# Delete Preview

Run from the repository root with the compiler and adjacent library.

```sh
V=$VALVALIA_COMPILER
printf '%s\n' 'validate|project:A;task:B,project:cascade:A|A' |
  "$V" run examples/programs/deletepreview/main.vva --no-store --library-dir "${V%/*}/library" --engine native --grant input --grant out
python3 -B examples/programs/deletepreview/check.py interpreter --through 12
python3 -B examples/programs/deletepreview/check.py native --through 12
```

Each stdin line has `validate|export|roots`. Separate rows by semicolons.
Each row starts with `table:ID` and has zero to two comma-separated
`field:rule:target` or `field:-` entries. Rules are cascade, clear and block.
IDs are globally unique. All names have one to sixteen ASCII letters, digits
or underscores and cannot start with a digit. Roots are distinct IDs separated
by commas. Empty exports and root lists are valid. Each answer ends with a dot
line. Error locations count rows and fields from one in input order. Row zero
means the request and then item numbers count roots. Zero means the whole item.

The limits are 256 rows per export, 131072 bytes per record, 2048 records,
524288 input bytes and 1048576 output bytes. Batch errors replace all answers.
Only stdin and stdout are needed. There is no database or file access.
The check uses Python 3 and Rust 2024. It writes inputs, expected answers,
the Rust executable and actual replies to `target/deletepreview/`.

Use `index` in place of `validate` to print each target and its incoming
`child.field` entries in byte order. The program checks this list against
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
Run the same checks with `--exhaustive` to select the 2,000 three-row
previews, or `--limits` to add the larger row and byte cases.

`verify|export|roots|candidate` accepts a preview with its lines joined
by slashes, omitting the terminal dot. The verifier checks a decreasing
witness for every non-root, then the distance inequality on every cascade
edge. Together these exclude disconnected cycles and longer paths. It
replays the claimed plan to check exact order, edits and resulting rows.

`again|export|roots|second` requires a blocked first request, then tests
the second root list on the same working copy.

`rounds:N` rehearses one to four serial slots. Child row number modulo N,
counting from zero, chooses its slot. Each depth line counts proposals
from each slot, including zero for idle slots. A slot advances only after
the owner receives one reply from every slot. The final lines are reasons.

`groups:N` uses the same slots for cascade and a separate final phase.
Each slot returns clear and block lists for its children after closure.
All replies must arrive before any trial change. Output matches `preview`.

`retry:N:fault` changes one delivery after the join, using `missing`,
`duplicate`, `depth`, `export`, `request`, `phase`, `progress` or `slot`.
Prefix with `step-` to corrupt a cascade round instead of the final pass.
The owner checks the envelopes before opening the payloads. It keeps the
good replies and retries without rerunning workers or installing a rejected
cursor. This tests delivery errors among local workers, without authentication
or recovery from a trap.

`replace:N|export|roots|old-export` injects a real final reply from the old
export. Both exports must accept the same roots. `cancel:N|export|roots|second`
cancels after the final barrier and starts a new request on the same slots.
After an allowed trial in these modes, surviving indexed edges migrate to
their compacted numbers. The program compares the refreshed slots with a
rebuild and checks the full borrowed index against a scan.

## Measuring discovery

The separate `timed` entry also requires `--grant clock`. It reads up to
16 lines of `scan|repeats|export|roots` or `index|repeats|export|roots`.
Use 1 to 32 repeats. The ordinary stdin, record and output byte limits
still apply. The program measures only the serial cascade rounds for one
slot, including delivery checks, choosing reasons and sorting. Setup,
parsing, index construction, clearing, printing and compilation are outside
the interval. Every repeat checks the complete trial for stability.

The `counts` line gives field visits, proposals, equal-depth alternatives,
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

One run on host `cw-3230e6f51d9e4388b92118f0`, valvalia 68b1964e6,
Rust 1.101.0 with `-O`. These are sums for two previews at 24 rows.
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
proposals including 22 ties. This was the slowest interpreted scan.
The [small loop](fixtures/reduced.vva) visited those 1,248 fields in
94,903,288 ns interpreted and 6,582 ns native, with 68 proposals each.
That loop isolates the scan, without delivery, sorting or trial work.
One shared-host observation cannot establish a stable speedup. The fan
scan took longer on the interpreter after the formatting change.

## Ownership controls

The six [passing inputs](mistakes/) are changed one line at a time by
[ownership.py](ownership.py). It checks the first valvalia diagnostic
including code and location, and Rust's code. The mistakes return text
from a local export, clear borrowed storage, remove a borrowed row, lend
one field twice, reuse a moved batch, and write through the worker's
shared snapshot. Rust's worker uses a small scoped adapter to supply the
same shared vector and to call the owner after both jobs return.
