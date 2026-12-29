# TTY Read

A program requests three bytes. Two arrive. How long can the read wait?
Replay an invented script with two terminal profiles and inspect each read,
timer, refusal and byte. TTY Read takes scripts as arguments and writes
plain text. It has no access to a real terminal, stdin, files or processes.

## Run

From the repository root, export VALVALIA_COMPILER as the absolute path of
a prebuilt valvalia with its library alongside. Use Python 3 and rustc on
PATH for the checks. These examples use the compiler and library at 68b1964e6.

```sh
p=examples/programs/ttyread
lib=$(dirname "$VALVALIA_COMPILER")/library
mkdir -p target
"$VALVALIA_COMPILER" run "$p/main.vva" --no-store --library-dir "$lib" --engine interpreter --grant args --grant out -- "$(cat "$p/fixtures/quiet.in")"
"$VALVALIA_COMPILER" run "$p/main.vva" --no-store --library-dir "$lib" --engine native --grant args --grant out --grant threads=4 -- "$(cat "$p/fixtures/rounds.in")"
rustc --edition=2021 "$p/witness.rs" -o target/ttyread-rust
target/ttyread-rust "$(cat "$p/fixtures/rounds.in")"
python3 -B "$p/check.py" interpreter --through 13
python3 -B "$p/check.py" native --through 13
```

In [rounds.in](fixtures/rounds.in) the read starts at tick 0. After A at
tick 1 and B at tick 2, the line profile is still waiting for a terminator.
The byte profile needs one more byte by tick 5. The advance at 5 returns AB.
Compare the [full report](fixtures/rounds.out) with the silent replay, where
the first byte never arrives and the timer never starts.

## Script

Each argument holds one UTF-8 script with ASCII whitespace between fields.
Use unsigned decimal numbers. Ticks never decrease. File order breaks ties.

```text
(decode | trace | explain) PROFILE... start NAME COMMAND...
compare PROFILE... start LEFT RIGHT COMMAND...
batch CUT PROFILE... start LEFT RIGHT COMMAND...
resume CUT PROFILE... start LEFT RIGHT COMMAND... retry COMMAND...
(parallel | rounds) SLOTS ORDER WIDTH QUIET PROFILE... start LEFT RIGHT COMMAND...

PROFILE = line NAME MAP | byte NAME MAP MIN TIMEOUT
MAP = cr | keep
ORDER = forward | reverse
COMMAND = TICK read SIZE | TICK byte VALUE | TICK advance | TICK select NAME | TICK back
```

* Give 1–16 unique names of 1–24 ASCII letters, digits or underscores. LEFT
  and RIGHT name initial profiles and can be equal. Queues, unfinished
  edits, previous settings and pending reads start empty.
* Tick and timeout are at most 1,000,000. Deadlines fit in 2,000,000. MIN
  is 0–512, SIZE 1–512 and VALUE 0–255. Each path allows 512 commands,
  bounding queued bytes and records by the same count.
* Pass 1–1,024 arguments within host command-line limits. Limit each to
  8,192 bytes. The main entry caps each response at 8 MiB. A dot on its
  own line ends each response. Errors give a one-based token and cause,
  with token zero for frame errors. An invalid argument count produces
  one unframed error.

## Reads and settings

`decode` prints normalized commands with one-based numbers. `trace`
replays them. Each read result gives request command number, start tick,
completion tick, reason and translated bytes as VALUE@COMMAND. A second
read reports busy while the first is pending. The last wait row gives
request number, start, size and condition. End of script never completes
a read. Advance supplies time without supplying a byte.

Translation keep preserves bytes. Translation cr turns 13 into 10 before
any other rule. In line mode 127 erases the last unfinished byte, 21
clears the edit, 10 closes the line including the newline and 4 closes
it without adding data. An empty record satisfies one read and leaves the
terminal open. A short read leaves its suffix at the front. Left lists
queued bytes, records gives their line lengths including zeros and edit
shows the unfinished line.

In byte mode editing controls are ordinary data. A read takes as much
queued data as fits when the following condition holds.

| MIN | TIMEOUT | Completion |
| --- | --- | --- |
| 0 | 0 | Immediately, even if empty |
| Positive | 0 | At the smaller of MIN and SIZE |
| 0 | Positive | At the first available byte, or empty at the read deadline |
| Positive | Positive | At the threshold, or with available bytes at inter-byte expiry |

The first-byte timer starts at the read tick. The inter-byte timer starts
on the first byte, or at read start if bytes were already queued. Each
arrival restarts it until the threshold is met. A deadline at or before
a command fires first, at its actual tick. Pending deadlines appear as
`by TICK`.

`explain` adds a final row per input byte ordered by origin. Returned
identifies the read and erased identifies the erasing command. A newline is
data, even when translated from 13. Control covers 4, 21 and 127 in line
mode. Queued includes unfinished edits.

Select sets a profile. Back exchanges current and previous settings. Both
require no pending read, queued data, complete records (including empty
ones) or unfinished edit, checked after expiry. Back requires a previous
setting. A refusal preserves both settings. Workers hold IDs and scalar
rules. The owner borrows names from the catalog for switch and read audits.

## Compare, cut and resume

`compare` gives the first command after which returned bytes, origins,
times, reasons, pending conditions or refusals differ. A difference confined
to queued or edited bytes remains visible in the audit but counts only when
it affects the read protocol. Both full histories follow, with a wait after
each command that leaves a pending request.

`batch CUT` runs CUT commands, one empty round and the rest. CUT includes
refused and equal-tick commands and ranges from zero to the script length.
The owner checks run, batch, slot, command range and reply length before
advancing either history. Each reply includes byte dispositions and the
pending condition even if no read completes.

`resume CUT` saves that boundary and tries the suffix after retry under a
fresh run ID. Supply as many replacement commands as the original suffix,
with ticks no earlier than the last saved command. Run 2 restores the saved
terminal states and truncates the appended steps. The owner injects old-batch,
abandoned-run, missing and duplicate replies. Both histories must match fresh
serial replay. IDs are local to one scenario and provide no authentication.

## Worker rounds

`parallel SLOTS ORDER WIDTH QUIET` produces the same report as compare.
WIDTH is 1–512 commands per batch. Insert QUIET empty batches (0–8) between
nonempty batches. An empty script yields one empty batch. An empty batch
advances the batch number while preserving the tick, request number, start,
size, threshold, deadline, settings, queued records and edits. Advance
commands still reach every worker.

| SLOTS | Replays |
| --- | --- |
| 1 | Both profiles sequentially in one slot |
| 2 | Separate owned jobs for left and right using scoped spawn |
| 3 | Also run the right profile with every byte replaced by advance |
| 4 | Also run the left profile with every command replaced by advance |

The two-job call finishes both jobs before returning. The owner joins the
worker answer once. Three and four slots use par_for_each on disjoint
records. The saved state belongs to the logical replay regardless of which
thread next runs it. Reverse changes delivery order after all work joins.
The owner validates the full reply set, checks it against one serial pass
per replay and reconciles every byte before publishing the next batch.
A final check drops erased origins before splitting at terminators and
matches every short read against the first remaining record.

`rounds` adds the state after each batch and the silent and idle histories
when present. Front is the first record length. Free means no outstanding
read. Age and remaining count ticks. Need gives the missing byte count,
first byte or line terminator. Totals separate completed reads, refusals
and byte dispositions. Each span names an accepted request and the profile
at submission, elapsed ticks, ticks with an armed timer, inter-byte
restarts while still pending, outcome and any read commands it blocked.
A pending span ends at the last observed tick for measurement only.

The optional Threads grant defaults to width one. SLOTS remains independent
of that upper bound. All I/O stays at the owner. On Linux run
`python3 -B examples/programs/ttyread/sample_threads.py` to sample
/proc/PID/task on repeated native replays. Counts include the main task
and may span thread starts and exits. A peak cannot establish how many
workers executed simultaneously.

### Relation to proposed task APIs

This compiler offers scoped tasks and parallel slices. The following are
design comparisons only.

* A phase could collect each producer's numbered completions and byte
  changes followed by its final state, preserving each sender's order and
  grouping producers in input order. The owner still needs to check run,
  batch and complete command coverage.
* A pool could retain current and previous settings, read and timer,
  queue, record lengths and edit per slot. Each pool would require one
  shutdown. Rejecting an old reply would leave worker mutations intact.
  Resume would still need a saved boundary or staged proposals.
* A stream producer must send an empty batch while quiet. None retires
  that producer for the stream, losing the later advance that can expire
  a live request.

## Evidence and limits

`check.py ENGINE --through N` runs cumulative stages 1–13. Rust compiles the
same decoder and uses an independent record queue, event loop and timer.
Its scoped workers run whole replays. It samples command boundaries to
predict the report independently of valvalia's batch transport.

The grid test entry needs only out. It constructs 625 scripts per mode,
choosing advance, x, erase, newline or 4 at each of four ticks, followed by
an advance to 7. Python undoes erases backwards inside terminated segments
and compares the third arrival with the first gap of at least two ticks.
The check compares every response including leftovers.

Run the timer mutation against a scratch copy on both engines.

```sh
python3 -B "$p/mutation.py" interpreter
python3 -B "$p/mutation.py" native
```

With arrivals at ticks 1, 3 and 5 and timeout 3, restarting returns ABC at 5.
The mutant returns AB at 4 and leaves C. With C at tick 3 both return ABC at 3.

The worker check requires paired calls in fresh valvalia IR for scoped spawn
and slice traversal. It checks grants 1, 2 and 4, both delivery orders and
all slot counts. A separate scratch copy damages one reply after joining.
Each error must match its expected rejection, alongside intact controls.

## Timing replay

Run `python3 -B examples/programs/ttyread/speed.py --size 96` for four scripts. The size is a multiple of six in 6–510. The driver checks all cut observations against Python before printing times. There is one elapsed sample per row, so compare orders of magnitude. The table gives nanoseconds and the interpreter/native ratio. The Rust timing entry compiles the same kernel at -O. The separate Rust event loop remains the witness for functional tests.

The measurement entry takes 1–16 scripts and needs clock in addition to args and out.

```sh
"$VALVALIA_COMPILER" run "$p/measure.vva" --no-store --library-dir "$(dirname "$VALVALIA_COMPILER")/library" --engine native --grant args --grant out --grant clock -- "$(cat "$p/fixtures/restart.in")"
rustc --edition=2021 -O "$p/measure.rs" -o target/ttyread-measure
target/ttyread-measure "$(cat "$p/fixtures/restart.in")"
```

For each successive nonempty prefix, replay reconstructs the terminal from scratch. Carry keeps it and executes only the new command. Both keep one observation per cut. Timing includes terminal setup, command dispatch, allocation and construction of observations. It excludes compilation, parsing, formatting, output and final destruction of observations.

* Inspected counts executions of commands, including reconstructed ones.
* Retained sums unread and unfinished bytes at published cuts. It excludes history, consumed prefixes, metadata and allocator capacity.
* Timer changes count executions that change the observable deadline, including arming and cancellation.
* Reply bytes count bytes returned by reads, including reconstructed ones.

The header contains variant, those four counters and elapsed nanoseconds. Per-cut rows contain command number, unread bytes, unfinished bytes, complete record count, pending request number and deadline (zero for absent), then any completed reads. The speed check uses edit, one-byte reads, sparse typing and idle advances.

## Compiler checks

The stage 12 check runs the working twin of each file in refusals, then requires the corresponding diagnostic, location and reason. The cases return a view into a local catalog, clear a catalog under an audit, borrow one setting twice in a swap, reuse a moved queue, join twice and move Stdout to a worker. The stream check expects the transfer diagnostic inside the pinned task library. Its passing twin sends bytes back to the owner for output. Rust compiles and runs the first five twins and rejects all five mistakes, using a scoped JoinHandle for the fifth. Rust has no matching valvalia stream grant.
