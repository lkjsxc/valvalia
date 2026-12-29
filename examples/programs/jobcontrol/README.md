# Job Control

Replay invented pipeline logs on stdin. The owner writes the decisions to
stdout. This program never launches a process, sends a signal or opens a
terminal.

For example, one member stops while the other is still running.

```text
launch 1 ab fg 9 2
stop 1 1 9
why-interrupt
```

The third row shows why the shell keeps waiting. One of two unfinished
members is running. Job 1 still holds the terminal, so both members receive
the simulated interrupt in pipeline order.

```text
3 deliver [9, 2] cause=1@1 launch=1 changes=[2] diverged=0 basis=[2, 1] tty=1:1 | 1@1 running:1 1/2 9:S 2:R
```

## Run

From the repository root, export `VALVALIA_COMPILER` with the absolute path
to the executable beside its library. The checks use Python 3, rustc (edition
2021) and Linux /proc for sampling. They were developed on `68b1964e6`.

```sh
p=examples/programs/jobcontrol
mkdir -p target
"$VALVALIA_COMPILER" run "$p/main.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine interpreter --grant input --grant out < "$p/fixtures/04.log"
{ printf '%s\n' '@2r'; cat "$p/fixtures/13.log"; } | "$VALVALIA_COMPILER" run "$p/main.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine native --grant input --grant out --grant threads=2
rustc --edition=2021 "$p/model.rs" -o target/job-model
target/job-model < "$p/fixtures/04.log"
{ printf '%s\n' '@2r'; cat "$p/fixtures/13.log"; } | target/job-model
python3 -B "$p/check.py" interpreter --through 13 --exhaustive
python3 -B "$p/check.py" native --through 13 --exhaustive
```

`--through N` selects cumulative fixtures and checks through stage N. Omit
`--exhaustive` to skip the 1,296 serial histories. Python writes expected
output under target before byte comparison. Rust rescans jobs after each
event and uses scoped workers to check the tagged batches. The Rust reader
assumes the outer log fits the valvalia input limits.

## Log and decisions

One command per line. A single dot closes a log and resets numbering. EOF
also closes a pending log. Use printable ASCII with spaces, LF or CRLF.
Commands are `launch J NAME fg|bg ID...`, `stop J S ID`, `continue J S ID`,
`exit J S ID STATUS`, `interrupt`, `fg J S`, `bg J S` and `wait J S`.
J and ID are decimal 1..999. Launch assigns S in 1..64. Use one to 32
distinct IDs in pipeline order and one to 24 ASCII letters, digits, underscores
or hyphens for NAME. Status is 0..255. At most two outstanding jobs.
Each output starts with the event number. Syntax errors give the one-based
field and reason. A refusal never uses up a serial.

The reader accepts up to 1 MiB of UTF-8 and 16,384 physical lines including
headers and separators. A log holds up to 512 events. A command longer than
256 bytes produces a syntax error and replay continues. A read, size or
encoding failure prevents replay. Exceeding the line or event limit stops
processing and preserves output from earlier logs. Each event row fits in
4 KiB and the final `unwaited` row in 80 bytes before its newline.

`J@S` identifies one launch. Members start running (R). Only R can stop (S)
and only S can continue. Either can exit with a final numeric status.
Member snapshots follow pipeline order. Report codes 2, 3 and 4 identify
stop, continue and exit. Resume codes 6 and 7 identify fg and bg.

Snapshots include the aggregate state, the event that last changed it and
running/unfinished counts. A job stops only after its last running member
stops or finishes, provided another member is still unfinished.

The tty pair records the current serial (0 for free) and last transfer
event. A foreground launch takes a free terminal. Release occurs when
its running count reaches zero. Interrupt lists unfinished IDs, including
stopped members, without changing them.

`fg` requires a free terminal and an unfinished job. `bg` requires a stopped
job. Both resume every stopped member. Only fg claims the terminal.
An individual continue report never claims it.

Wait removes a done job and returns the rightmost member's status. The job
number is busy until then. Reuse never resets the launch serial. The
exhaustive check compares every prefix of four reports chosen from stop,
continue and exit for either of two members. Each history ends with an
interrupt and a wait. A separate control deliberately releases on any stop.
It loses both recipients in the example above. If 2 exits before 9 stops,
both versions give an empty list.

Use `why-interrupt` or `why-wait J S` for the same decision with evidence.
`cause` identifies the launch, `launch` gives its event and `changes` lists
accepted reports and effective resumes. `basis` gives each member's last
change or launch event in pipeline order. `diverged` is the first event at
which the rightmost member alone would have implied a different job state,
or zero if none. The tty pair identifies the last transfer, even for an
unrelated wait. With no owner the interrupt explanation ends at release.
References survive wait and job number reuse. The owner replays cited
commands and rescans each pipeline. Python derives member states from
accepted reports and finds the first prefix after takeover with no runner.
Rust retains complete state images.

## Ownership

Each launch creates a linear ticket holding its name. A successful wait
settles it. The final unwaited row settles all remaining tickets in launch
order, even after bad syntax. For two tickets, first is the lexically
smallest borrowed name. The one-comparison sort constructs the ordered
vector directly and indexes it. On 68b1964e6, the documented linear loan
rule rejects sort and first with E_OBLIGATION. Invariant on a linear job is
outside the sealed-type contract. The probes directory includes direct
forms, the indexed twin and sealed and plain controls. Expect refusals for
`sort`, `first` and `linear`. The others pass. The inspection replay uses a
sealed counter with `live <= launched`. At shutdown the owner checks one
receipt per launch, matching waits to the rightmost member's exit and
unwaited jobs to the remaining table.

```sh
for f in "$p"/probes/*.vva; do
  "$VALVALIA_COMPILER" run "$f" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine interpreter
done
```

## Report batches

The default replay uses two serial slots. An optional first line of each
log selects `@1`, `@2`, `@3` or `@4` slots. Append `r` to inspect joined
replies in reverse order. Headers do not count as events. One slot is
serial. Two use `std::task::spawn` and join the remote result once. Three
and four use `std::slice::par_for_each` on separate records. Use
`--grant threads=N` for parallel work. The grant is independent of the
number of slots. The owner keeps all I/O.

A control, syntax error or log boundary ends a run of consecutive reports.
Member ID modulo width selects a slot. Each owned request carries the
launch directory, that slot's prior cells and only its reports. Every slot
returns a proposed state and a delta or refusal per input position. Even a
slot without reports must reply. In fixture 13 with two slots, stops of 2
and 4 leave the other slot idle with member 1 still running.

The owner checks slot and round uniqueness, launch identity, each echoed
input, prior state, refusal reason, transition and complete next state
against a private replay. It retains the last accepted records until the
whole round passes. On failure it retries serially from those same records.
It then applies validated changes in file order, preserving every intermediate
terminal decision. The audit tests 16 corrupt proposals with clean retries,
all eight partitions of four reports, stale rounds and final receipts.

The checks compare ten logs at all four widths in both inspection orders
with serial replay at grants of 1, 2 and 4. They check for paired calls in
the emitted valvalia IR and sample Linux task counts during 96 repetitions
at widths two and four. Samples can span thread starts and exits.

A future phase could collect one typed reply from each producer, including
empty batches. It would preserve send order within producers and group them
by input order. The owner would still merge by event position. A pool could
retain cells, versions and accepted, refused and idle counts across rounds.
Rejecting an old reply would leave worker writes in place, so proposed cells
must stay private until validation. Identity and version alone cannot check
a reported prior state. Each pool would need exactly one shutdown. A stream
producer with no reports would send `Some(empty_batch)` because `None` ends
the producer. These are protocol comparisons. This pin has no phase, pool or
stream calls.

## Measuring replay

The check grants only clock and out to speed.vva. It compares four decoded
workloads against speed.rs and an independent Python calculation. The long
case has 32 members, repeated stops use eight, the 16 short jobs have one
to three, and the skewed case has 16 IDs all divisible by four. Reports
address resolved offsets. Both kernels project a seven-byte reply per report
(u16 event, prior, next in little-endian order and one refusal byte). This
counts logical bytes, excluding the typed envelope and allocation overhead.
Visits count target, full-scan, rightmost divergence and query reads.
The scan retains all reports. The incremental path retains only changes.

Every sixteenth report and the last one query running, live, last aggregate
change, release, divergence and rightmost status. The clock covers replay and
query collection, excluding compilation, parsing, scheduling and formatting.
Short single-run times are sensitive to allocator and scheduling noise. The
normal log emits every prefix and checks counts in that same display pass.

```sh
for f in speed scan; do
  "$VALVALIA_COMPILER" run "$p/$f.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine interpreter --grant clock --grant out
done
rustc --edition=2021 -O "$p/speed.rs" -o target/job-speed
target/job-speed
```

## Compiler controls

The checker runs mistakes/good.vva, then makes six independent one-use
changes in scratch files. It checks location, code and reason. Settling
twice and joining twice must give E_MOVE. Leaving before settlement must
give E_OBLIGATION. Keeping the name after settlement and editing a borrowed
member must give E_BORROW. Sending Stdout to a worker must give E_AUTHORITY
at the paired call. The Rust projection rejects double use and the two loan
errors. Ordinary Rust allows the early drop and moving a writer to a scoped
worker. Only the passing control needs out and threads=2.
