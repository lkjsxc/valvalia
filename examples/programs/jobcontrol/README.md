# Job Control

Replay invented pipeline logs. The only effects are reading stdin and writing
stdout. No commands, signals or real terminal operations.

From the repository root, set VALVALIA_COMPILER to the executable alongside
its library and put rustc (edition 2021) on PATH.

```sh
p=examples/programs/jobcontrol
"$VALVALIA_COMPILER" run "$p/main.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine interpreter --grant input --grant out < "$p/fixtures/01.log"
python3 -B "$p/check.py" interpreter --through 12
python3 -B "$p/check.py" native --through 12
rustc --edition=2021 "$p/model.rs" -o target/job-model
target/job-model < "$p/fixtures/01.log"
```

One command per line. A single dot closes a log and resets numbering. EOF
also closes a pending log. Use printable ASCII with spaces, LF or CRLF.
Commands are `launch J NAME fg|bg ID...`, `stop J S ID`, `continue J S ID`,
`exit J S ID STATUS`, `interrupt`, `fg J S`, `bg J S` and `wait J S`.
J and ID are decimal 1..999. Launch assigns S in 1..64. Use one to 32
distinct IDs in pipeline order and one to 24 ASCII letters, digits, underscores
or hyphens for NAME. Status is 0..255. At most two outstanding jobs.
Each output starts with the event number. Syntax errors give the one-based
field and reason. A refusal never uses up a serial.

Bounded input is at most 1 MiB UTF-8, 16384 lines including separators,
512 events per log and 256 bytes per command. Oversized input or a read
failure stops the run. Member snapshots list R, S or final status in pipeline order. Each event fits within 4 KiB.
The check writes expected bytes under target before comparing both readers.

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
number is busy until then. Reuse never resets the launch serial. The additional --exhaustive check
includes every prefix in the 6^4 four-report histories for a two-member
foreground job, with final interrupt and wait.

Each launch creates a linear ticket holding its name. A successful wait
settles it. The final unwaited row settles all remaining tickets in launch
order, even after bad syntax. For two tickets, first is the lexically
smallest borrowed name. The one-comparison sort constructs the ordered
vector directly and indexes it. On 68b1964e6, the documented linear loan
rule rejects sort and first with E_OBLIGATION. Invariant on a linear job is
outside the sealed-type contract. The probes directory includes direct
forms, the indexed twin and sealed and plain controls. To reproduce:

```sh
for f in "$p"/probes/*.vva; do
  "$VALVALIA_COMPILER" run "$f" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine interpreter
done
```

Consecutive reports split by member ID modulo two. Each slot sees a launch
directory, its own members and only its reports. A control, syntax error
or log boundary flushes the batch. The owner replays deltas and refusals in
event order, including repeated reports about the same member.

The owner checks slot and round uniqueness, each echoed input, prior state,
refusal reason, transition and complete next state against a private replay.
Only validated replies reach the terminal. A failed proposal is discarded and
retried serially. The audit entry tests 16 corrupt proposals with clean retries
and all eight partitions of four consecutive reports.

Use `why-interrupt` or `why-wait J S` to append the launch event, positions
of accepted member changes (including effective resumes), and first divergence
between the aggregate state and the rightmost member's state. Zero means no
divergence. The tty pair identifies the last transfer, even for an unrelated
wait. With no owner the interrupt explanation ends at release. References
still resolve after a wait or job number reuse. Python checks every prefix
through the reported divergence. Rust keeps complete state images.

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
