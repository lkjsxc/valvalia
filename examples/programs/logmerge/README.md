# Log Merge

Follow up to four simulated build jobs on stdin. The owner prints the
part of the timeline that cannot change, keeping each error with its
stack trace. Try [team.in](fixtures/team.in) and [team.out](fixtures/team.out).
Both jobs promise time 7. Job 1 already has `7 E b`, but job 0 can
still send `7 E a`. The first step prints no entries. When both marks
reach 8, the next step prints `a` then `b`.

## Run

From the repository root, set `VALVALIA_COMPILER` to the valvalia
executable beside its library. Checks also need Python 3, Rust with
edition 2021 support and Linux procfs for native task sampling.
The owner's only I/O grants are `input` and `out`. `threads=N` sets
a maximum for parallel visits. The serial modes need no extra grant.

~~~sh
P=examples/programs/logmerge
V="$VALVALIA_COMPILER"
L="$(dirname "$V")/library"
"$V" run "$P/main.vva" --no-store --library-dir "$L" --engine native --grant input --grant out < "$P/fixtures/raw.in"
"$V" run "$P/main.vva" --no-store --library-dir "$L" --engine interpreter --grant input --grant out --grant threads=2 < "$P/fixtures/team.in"
"$V" run "$P/main.vva" --no-store --library-dir "$L" --engine native --grant input --grant out --grant threads=4 < "$P/fixtures/team.in"

mkdir -p target/logmerge
rustc --edition=2021 -O "$P/witness.rs" -o target/logmerge/witness
target/logmerge/witness < "$P/fixtures/team.in"
python3 -B "$P/check.py" interpreter --through 13
python3 -B "$P/check.py" native --through 13
~~~

## Script and output

A session starts with a header line. Use single ASCII spaces between
fields and an LF at the end of each line. Sessions can repeat. Counts
are unsigned decimal. N ranges from 0 to 16384. Each job allows 65536
decoded bytes, including marks and continuations, and 4096 bytes per
log line including LF. The script reader keeps at most 524296 bytes per
physical line, enough for four maximum chunks in hex with framing.
It consumes any excess through LF to maintain alignment.

- `raw N` reads N header lines for one job. Each has a decimal u32
  tick, a level `I`, `W` or `E` and nonempty printable ASCII text.
  Leading zeros and spaces in text survive.
- `log N` reads N commands for a single job. Use `+` followed by
  contiguous hex pairs in either case for a chunk. Bare `+` sends
  zero bytes. Use `-` for idle and `!` for permanent end. A trailing
  partial line at end is an error.
- `MODE N J [K]` reads N steps for J jobs (1 to 4). A step is one
  line of J commands in job order. K caps publications per step
  (1 to 65536, default 65536). The mode selects the merge and
  optional diagnostics.

| Mode | Merge | Extra output |
|---|---|---|
| `sort`, `sort-trace`, `sort-work` | One sorted array | None, queues, or work |
| `heap`, `trace`, `heap-work` | Serial workers and a heap | None, queues, or work |
| `team`, `team-trace` | Joined workers and the same heap | None or queues |
| `stats` | Serial workers and a heap | Peak payload sizes |

In chunked input a line starting with space continues the open entry.
Blank lines and orphan continuations fail. A new header, a mark or
end closes the entry. A mark `@ t` promises that all later headers of
that job will have ticks at least t. Marks start at zero and never
decrease. Header times may arrive out of order above or at the mark.
The parser borrows whole lines from the current chunk through `Cow`.
A line split across calls moves out of the carry buffer. Each retained
entry owns its text.

Each entry prints as `tick job id hex` with the entire entry, including
indentation and line endings, in lowercase hex. Job and per-job entry
IDs start at zero. The two single-job modes emit in input order on
success. The timeline modes print the first K eligible rows in ascending
`(tick, job, id)` order. The tick must be **strictly below** every
open job's mark. An open entry cannot violate this rule because it
began at or above the last mark and a new mark closes it. Ended jobs
stop constraining the cutoff. Their queues remain eligible.

After each step the owner writes `step index count`, including zero,
before reading the next step. Index starts at zero. Trace modes first
print `queue job` followed by waiting IDs in publication order for each
job. All jobs must end. Extra idle steps drain any backlog after the
declared steps. A successful session ends with `done`.

Log errors print `error job offset reason`. The offset counts original
bytes from zero to the beginning of the bad line. Progress replies are
collected in descending job order. The smallest `(job, offset)` error
wins. No row or count from that step is published. Bad framing prints
`script reason`, for example `script hex` or `script end`. A failed
session consumes its remaining declared lines. An invalid session
header stops the script because the frame count is unknown.

## Moving a prefix

A row past position K in one job has at least K predecessors in the
global order. Consequently the first K eligible rows per queue suffice.
The owner keeps one key per nonempty batch in a heap, replacing the
winning key through `peek_mut` when its batch has a successor. The
guard drops before the next choice. Batches and leftover suffixes
move without copying their text.

`team` stores one parser, queue and message pair per job in a vector
in reverse job order. Each step invokes `std::slice::par_for_each`
three times on success.

1. Workers consume their inputs and reply with progress or failure.
   The owner collects every reply before deciding the cutoff.
2. Workers move eligible prefixes to the owner. The owner merges
   them in key order.
3. The owner returns each unused suffix to its original queue and
   waits for receipts before publishing the winners.

Slots persist across calls regardless of thread assignment. Replies
stay in their own slots until the join. The owner verifies job, step
and phase before applying any reply. Only the owner touches stdin or
stdout. An empty offer answers one request. It can mean that a slow
job has held the cutoff down for several steps. Only `!` ends a
stream, and even an ended worker can receive a suffix. At a successful
shutdown the owner checks that all streams ended, all requests settled
and every partial line, open entry and queue is gone.

A future phase or pool API could manage per-slot requests, the join
and ordered reply collection in [dispatch.vva](dispatch.vva). The
application would still own the watermark, error order, stable entry
IDs, tie breaks, K, suffix routing and shutdown condition. Replies
retained across calls would still need validation against the intended
step. The current implementation uses the slice API throughout.

## Checking

`check.py ENGINE --through N` runs cumulative stages 1 to 13. The
Python oracle reconstructs each job from byte zero on each step,
drops published IDs, sorts a flat list and checks the clean result
against a single offline sort. Coverage includes all 20 orderings of
two three-command streams that preserve each job's order and a
simultaneous schedule. The Rust comparison parses owned lines using
scoped threads. It uses a flat merge except in `heap-work`.

Stage 13 checks the numeric call path from dispatch to paired visits
in freshly emitted valvalia IR. Both engines run the joined cases
with `threads=1`, `threads=2` and `threads=4`. For native builds the
pipe test withholds the next step until the previous answer arrives.
The sampler reads the Threads field of `/proc/PID/status` and lists
`/proc/PID/task` while the compiled program processes 20 copies of a
four-job workload. These are separate observations. Samples can miss
short-lived tasks, and directory enumeration can span adjacent visits.
A grant bounds concurrent work. Neither sample establishes how many
visitors were executing simultaneously. On a shared Linux x86_64 host,
a status sampling run saw peaks of 1, 2 and 4 at those grants. The
directory counts in that run peaked at 1, 2 and 5. Four of the five
names had disappeared on inspection. A second run saw peaks of 1, 2
and 5 by both measures. In particular, the four-thread grant can
coincide with five Linux tasks. The samples do not tell us which
tasks are joining or exiting.

Trace checks account for every completed ID as queued, in flight or
printed and independently check each winning key and restored suffix.

Run the boundary mutation separately. It changes `<` to `<=` in a
scratch copy and requires the precise premature publication of `b`
from the opening example.

~~~sh
python3 -B "$P/check.py" interpreter --through 9 --mutation
python3 -B "$P/check.py" native --through 9 --mutation
~~~

Stage 12 checks six rejected programs and runs their twins. The first
five compare Rust verdicts and values on the same bodies. They cover
escaping a joined local line, growing a borrowed fragment, popping a
lent heap, reusing a moved batch and aliasing two mutable queue inputs.
The last pair checks valvalia authority. A parallel arm cannot receive
`Stdout`. Writing from the owner after the join is allowed.

## Counting and timing

`stats` prints `peaks` and five byte counts before `done`. They cover
incomplete lines, open entries and closed queues at progress joins,
then batch payload at offer joins and decoded input in a step. These
logical peaks exclude allocation slack, metadata and hex expansion.
At most J times K entries are in flight. A silent job at zero can block
publication while other queues grow to their input limits. The silent
job test retains all twelve rows of its peer.

`sort-work` and `heap-work` print `work` followed by key comparisons,
rows offered, rows returned, payload bytes copied into records and peak
queued bytes. A split continuation incurs an extra carry copy. These
counters exclude allocator traffic, cutoff checks and trace assertions.
Only the owner uses the shared heap comparison counter.

~~~sh
python3 -B "$P/speed.py" interpreter
python3 -B "$P/speed.py" native
python3 -B "$P/speed.py" rust
"$V" run "$P/fixtures/repeated.vva" --engine interpreter --no-store --library-dir "$L"
~~~

The stage 11 workload has four jobs of 80 entries. With frequent marks
every job advances at each step. In the stalled case one job withholds
marks until end. Elapsed milliseconds include launch, input and output.
The interpreter also loads and checks the IR. Native and Rust runs use
compiled binaries. Each measurement is one observation on a shared
Linux x86_64 host with an AMD Ryzen 9 9955HX. Scheduling and the
Rust witness's scoped threads affect these times.

| Marks | K | Merge | Interpreter before → after | Native before → after | After ratio | Rust |
|---|---:|---|---:|---:|---:|---:|
| Frequent | 1 | Sort | 50865.536 → 4132.986 | 11.029 → 1.672 | 2472× | 18.814 |
| Frequent | 1 | Heap | 18447.461 → 6615.776 | 3.505 → 2.519 | 2626× | 21.266 |
| Frequent | 8 | Sort | 4046.502 → 2968.782 | 1.789 → 1.338 | 2219× | 6.814 |
| Frequent | 8 | Heap | 5209.683 → 3795.171 | 1.742 → 1.248 | 3041× | 4.683 |
| Stalled | 1 | Sort | 82365.278 → 18679.536 | 14.866 → 3.951 | 4728× | 20.655 |
| Stalled | 1 | Heap | 20254.661 → 7496.730 | 3.861 → 2.125 | 3528× | 26.277 |
| Stalled | 8 | Sort | 26590.062 → 18966.038 | 6.337 → 3.362 | 5641× | 7.044 |
| Stalled | 8 | Heap | 17304.586 → 4543.148 | 3.287 → 1.978 | 2297× | 5.088 |

The ratio divides interpreter time by native time. Originally the
program sorted unchanged backlogs on drain steps and re-sorted a job's
queue on each insertion. The [80-row reduction](fixtures/repeated.vva)
made 10496 comparisons just draining sorted data. The updated sort
checks only the new run and its join to the backlog before deciding
whether to sort everything. Queues use binary insertion for a single
new row. At stalled K=1 the sort dropped from 274000 comparisons to
55180 and the heap dropped from 43618 to 3558. The heap offered 1274
rows and returned 954 in that run. Both copied 2520 bytes of log
payload, also the peak queued size.
