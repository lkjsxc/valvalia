# Patch Cover

Patch Cover reads a unified patch and LCOV line reports from a CI job.
It prints the tests that ran each added line and decides a coverage threshold.
A replacement job report can turn a pass into a failure.

Run from the repository root with a compiler and its adjacent library.
The input stream is a list of requests. Each response ends with a line
containing only a dot. Example files live under the granted directory.

```sh
P=examples/programs/patchcover
V=$VALVALIA_COMPILER
printf '%s\n' 'retry 100 retry.diff retry.jobs retry.plan' |
  "$V" run "$P/main.vva" --no-store --library-dir "${V%/*}/library" \
    --engine native --grant input --grant files="$P/fixtures" --grant out
```

The second snapshot has two hits. When A retries it loses line 4.
The last snapshot has just B's hit on line 5.

```text
A 2 accepted
f 4 miss 2 0
f 5 hit 2 1 B=1 sole B
file f 1/2 0 4 1
total 1/2 0 4 1 fail
misses 1 1
.
```

## Requests

| Input | Action |
|---|---|
| `lcov INFO [ID]` | Read and sort each record. The default test is ID or `job`. |
| `patch DIFF` | List added lines under their new paths. |
| `cover PCT DIFF INFO [MANIFEST ID]` | Measure a single report. |
| `jobs PCT DIFF MANIFEST PLAN` | Require one report per job. Plan lines are `ID INFO`. |
| `retry PCT DIFF MANIFEST PLAN` | For each `ID VERSION INFO`, give a decision and the whole current snapshot. |
| `blocks PCT DIFF MANIFEST PLAN` | As retry, with optional `\| CUT CUT ...` after the filename. |
| `serial PCT DIFF MANIFEST PLAN` | Step four parser slots, then deliver in slot order. |
| `reverse PCT DIFF MANIFEST PLAN` | Step serially and reverse delivery within each step. |
| `parallel PCT DIFF MANIFEST PLAN` | Join four parser slots on each step and deliver in plan order. |
| `mirror PCT DIFF MANIFEST PLAN` | Reverse slot assignment and delivery order for the joined steps. |

The uppercase file arguments name UTF-8 text files relative to the read-only
directory. Requests allow 4,096 bytes before LF. After an oversized
request, parsing resumes at the next line. Separate tokens by whitespace.
Reserve `|` for cuts and schedule options in plans. A manifest declares
`job ID DEFAULT` and can change a declared default with `override ID TEST`.
The last override wins. PCT is a decimal integer from 0 to 100.
A coverage failure, rejection or lack of data is a result on stdout.
CI should inspect the last `total` and any `reject` or `error` lines.
Program exit alone does not indicate coverage success.

A detail row gives path, new line, class, number of records, sum of hits
and positive `test=count` totals in name order. A sole test is marked.
A file or overall summary gives hit/known, unknown, record mentions and
sum of hits. The final field of the overall total compares exact products,
or says `no-data` when no added line has a DA entry. The misses row gives
the count followed by one-based positions among all sorted added lines.
Zero-only entries are misses. Unmentioned lines are unknown.

## Accepted data

* LCOV records consist of optional `TN:test`, `SF:path`, zero or more
  `DA:line,count`, optional `LF:found` and `LH:hit` in either order and
  `end_of_record`. LF counts distinct DA lines and LH counts positive ones.
  Duplicate DA lines, repeated resolved test and file pairs, unsupported
  fields and inconsistent totals fail. Missing and empty TN use the default.
  Reports may be empty. LF and CRLF work, as does a final line without LF.
* Use `--- a/path`, `+++ b/path` and one or more
  `@@ -old,count +new,count @@` hunks per section. The side prefixes
  are optional. Use `/dev/null` for the absent side. An omitted count is
  one and a zero count denotes a cut after the start line. Context,
  deletion and addition begin with a space, minus or plus. Both ranges
  must close exactly and move forward, even across sections that reuse
  a path. No git metadata, timestamps,
  binary patches or no-newline markers. Paths are labels, never opened.
* Versions are positive. A valid newer report replaces every contribution
  for that job, including files that disappeared. Older attempts are
  ignored. Repeating the same current record vector after DA sorting is
  idempotent. Record order, SF source line, explicit test and rows take
  part in equality. A conflicting repeat or aggregate overflow leaves the
  old state intact. A bad candidate prints its line and reason. Zero
  identifies a command, transport or decision error outside the text.
* Cuts are nondecreasing absolute byte offsets within one report.
  Repeated offsets send empty blocks. Only explicit EOF can finish it.
  A schedule uses `ID VERSION INFO | BLOCK DELAY MODE`, at most four lines
  per wave. A line containing `-` separates waves. BLOCK is 1–4096 bytes
  and DELAY sends 0–128 empty blocks first. Use `normal` for jobs.
  Fixtures also exercise `cancel` after one step, `late` for a withheld
  message delivered on slot reuse, and `skip` or `repeat` to damage a
  sequence number. Each message carries job, attempt, input ordinal and
  sequence. Only a complete prefix publishes. A failure advances the
  prefix without replacing any report.

## Joined workers

```sh
printf '%s\n' 'mirror 100 retry.diff steps.jobs steps.plan' |
  "$V" run "$P/main.vva" --no-store --library-dir "${V%/*}/library" \
    --engine native --grant input --grant files="$P/fixtures" --grant out \
    --grant threads=4
```

`Threads` sets a maximum. The serial requests need no thread grant.
Each parser is a slot in a persistent vector and can run on a different
thread each step. The owner opens files, reads at most one block per
active slot and lends the input slice for one `std::slice::par_for_each`.
Once the call returns, it takes up to one owned reply per slot, saves
any unread suffix and releases the block. An idle step can leave a
parser holding part of a line or a record. Readers that finish early
wait for any earlier attempts to finish before their reports publish.

In `steps.plan` only A starts in the first wave. The next wave
includes an empty report from C, two records from D and an invalid
retry of A that finishes last. The final wave removes A's hit.
The last two lines for this request are followed by the usual dot.

```text
stale 0 peak 135
shutdown 6 partial 1 discarded 1 expired 0 live 0 staged 0
```

`stale` counts messages ignored after slot reuse. `peak` is measured
in logical bytes. The shutdown line counts attempts, parsers retired
with unfinished input, staged records discarded on failure, withheld
packets dropped at shutdown, busy slots and undrained attempts.
The last two counts must be zero.

## Costs and limits

* File inputs are bounded at 262,144 bytes each. LCOV and hunk body
  lines allow 1,024 bytes. Job IDs, test labels and paths are 1–192
  printable non-space ASCII bytes. Line numbers are 1–1,000,000.
  A count, attempt number or combined count at an added line fits
  32 unsigned bits. The file and overall sums use 64-bit `usize`.
* Allow up to 32 jobs, 256 records per report, 4,096 distinct DA lines
  per record and 4,096 added lines across the patch. Staged worker
  reports have an additional limit of 4,096 logical bytes per attempt.
  Charge 16 bytes per record plus explicit TN and SF label bytes and
  16 per DA pair. The peak counts staged payload after each delivery
  step before publication. Four slots allow at most 16,384 such bytes.
  Parser state, block buffers, active reports, indexes, allocations and
  output are separate costs. Use small plans. Responses include a whole
  snapshot at every event and are built in memory.
* The manifest owns all default test and job label text. Its map and
  vectors keep views. Each LCOV record copies one SF and at most one
  explicit TN. Complete field parsing borrows the current block. A split
  field uses a carry buffer. Each file with additions owns its patch
  label once. The index stores job and record numbers, so swaps move
  whole reports without copying names into individual line entries.
* Lookup resolves each SF once and uses arithmetic for contiguous added
  lines or binary search for gaps. A retry validates all sums before
  removing any old positions. Record and line duplicate checks use
  bounded scans. No optimizer, store or persistent database is required.

## Timing

```sh
"$V" run "$P/bench.vva" --no-store --library-dir "${V%/*}/library" \
  --engine interpreter --grant clock --grant out
mkdir -p target
rustc --edition=2021 -O "$P/speed.rs" -o target/patch-speed
target/patch-speed
```

Each layout starts with eight accepted jobs of 64 lines. Seven share
one file and the eighth has another, or all eight use separate files.
For sixteen replacements, the timer covers rebuilding or updating the
index and replacing the report. It excludes report creation, initial
load, validation of results, compilation and process startup.
The output gives layout, method, DA rows examined, peak candidate bytes,
16 weighted checks of positions, mentions and counts, then total elapsed
nanoseconds. The Python driver recomputes all 64 checks directly from
the eight versions. The Rust comparison uses dense rows with job-tagged
counts and valid inputs. Only the product performs preflight overflow
checks. Timings describe individual runs, with no speed threshold.

## Checks

Set `VALVALIA_COMPILER` to an absolute executable path. Use Python 3,
rustc on PATH and a writable repository `target/`. Commands below use
fresh files under that directory.

```sh
mkdir -p target
rustc --edition=2021 "$P/witness.rs" -o target/patch-rust
target/patch-rust "$P/fixtures/one.info"
target/patch-rust --scoped "$P/fixtures"
for engine in interpreter native; do
  python3 -B "$P/check.py" "$engine" --through 13
  python3 -B "$P/mutation.py" "$engine"
done
```

The driver writes the expected output before invoking the program.
Use a lower stage for a smaller cumulative run. The Rust reader
parses whole records and checks the same LCOV examples. Python builds
diffs from tagged edits, also reads a hand-authored diff, generates
LCOV from tables and recomputes the entire accepted snapshot on each
event. Tests include every cut of a CRLF sample and all finish orders
of three attempts. The mutation command copies sources to scratch and
removes the call that drops old contributions. Success requires the
unchanged oracle to match the correct program and reject exactly the
stale third snapshot.

Stage 12 runs six refused sources and six accepted counterparts. Five
pairs also go through rustc. The shared cases exercise keeping a slice
of a discarded block, changing the manifest under a live view, clearing
a pending record under a loan, sending a report twice, and simultaneous
exclusive access to one position. The last pair checks valvalia's
worker stdout restriction. The accepted form writes after the join.

Stage 13 emits fresh valvalia IR and looks for a paired call. It runs
each serial schedule through both joined layouts with thread grants
of 1, 2 and 4. The same expected text covers every snapshot and
shutdown. The Rust scoped-thread comparison reads the complete files
in `steps.plan` and prints the snapshots for lines 4 and 5 at 100%.
It does not model block boundaries or parser shutdown.

The native check needs Linux procfs. At each grant it builds a native
executable and feeds it 80 copies of the mirrored request. It verifies
all responses, samples the task directory and process thread count,
and reports how many thread IDs persisted across two successive reads.
Task lifetimes during rapid joins can overlap in these measurements.
The samples cannot establish how many parsers were executing at once.
