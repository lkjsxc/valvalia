# Log Merge

Run from the repository root with VALVALIA_COMPILER set to a valvalia executable
beside its library. The comparison needs Python 3 and Rust 2021.

~~~sh
P=examples/programs/logmerge
mkdir -p target/logmerge
rustc --edition=2021 -O "$P/witness.rs" -o target/logmerge/witness
target/logmerge/witness < "$P/fixtures/pipe.in"
"$VALVALIA_COMPILER" run "$P/main.vva" --no-store --library-dir "$(dirname "$VALVALIA_COMPILER")/library" --engine native --grant input --grant out < "$P/fixtures/raw.in"
python3 -B "$P/check.py" interpreter --through 12
python3 -B "$P/check.py" native --through 12
~~~

A session starts with `raw N` and LF followed by N lines (0 to 16384).
Each line is a decimal u32 tick, one space, I/W/E, one space, nonempty
printable ASCII text and LF. Leading zeros and spaces in text survive.
Limits are 4096 bytes per line including LF and 65536 bytes per job.
Success prints tick, job, zero-based entry number and lowercase hex
for each complete record followed by done. Failure prints error, job,
zero-based byte offset of the offending line and reason. Sessions can repeat.

`log N` supplies N commands for a single job. Use + followed by
contiguous hexadecimal pairs (possibly none) for a chunk, and ! for end.
A trailing partial line is an error at end. Each command ends with LF.
In log mode a space starts a continuation. A header closes the previous
entry and end closes the last. Blank lines and orphan continuations fail.
A line @ t closes an entry and promises future ticks >= t. Marks
start at zero and never decrease. Header times may arrive out of order.

A sort N J [K] session names N steps and J jobs (one to four). Each step
is one LF-terminated line with one command per job in ID order, separated
by single spaces. A dash is idle. The owner closes each step by printing
entries strictly below the lowest live mark in (tick, job, ID) order
and a step line giving its zero-based index and count. An ended job has
no mark. All jobs must end. Run fixtures/pipe.in as a two-job example.
K caps the rows printed per step (1 to 65536, default 65536).
After all declared steps and all ends, extra idle steps drain the backlog.
Use heap in place of sort for per-job ordered queues. A row past
position K in any job has K predecessors in the global order too.
Consequently the first K eligible rows per queue suffice. The heap
contains one key per nonempty batch. Replacing a head ends the guard
borrow and restores order before the next choice.
Trace mode (trace N J K) adds a queue line per job, listing waiting
entry IDs in next-first order before the step count. It checks the
partition of completed IDs after every transfer. A request and reply
carry the step, job and phase. The owner returns each unused batch
suffix before reading the next step. Only keys are copied during merge.

Errors end the affected session. The owner consumes any remaining
frames in that session for alignment. No row or count from a failing
step is published. Progress replies arrive in descending job order.
The smallest (job, byte offset) error wins. Script errors report a
reason such as hex, arity or end separately from log offsets.

Add --mutation to a stage 9 or later check to test the strict boundary
in a scratch copy. At mark 7, a later job 0 row at 7 must precede
job 1's already waiting row at 7.

Use stats N J K to print peaks before done. The five fields count bytes
in incomplete lines, open entries and closed queues at progress joins,
then batch payload at offer joins and decoded input in a step. These
logical peaks exclude allocation slack, metadata and hex expansion.
The offer bound is J times K entries. A silent job at zero can block
every publication while other jobs fill their queues up to the input
limits. With one stalled job the twelve-row fixture retains all twelve.

## Counting and timing

Use sort-work or heap-work for a work line before done. Fields count
key comparisons (ordering and heap maintenance), rows offered, rows
returned, payload bytes copied into records and peak queued bytes.
A split continuation can incur an extra carry copy. Moving a row or
reallocating vector storage copies no payload by application code.
The sort path transfers no batches. The heap comparison counter lives
only in the owner. The cutoff checks and trace assertions are excluded.

~~~sh
python3 -B "$P/speed.py" interpreter
python3 -B "$P/speed.py" native
python3 -B "$P/speed.py" rust
"$VALVALIA_COMPILER" run "$P/fixtures/repeated.vva" --engine interpreter --no-store --library-dir "$(dirname "$VALVALIA_COMPILER")/library"
~~~

Timing includes process launch, input and output. Interpreter runs start
from fresh IR, including loading and checking it. Native and Rust runs
use previously compiled binaries. The Rust comparison uses scoped
threads to parse owned bytes and a serial owner to choose rows.
A full sort follows any inversion in the new run or at its join with
the sorted backlog. The reduced case shows the cost of sorting an
unchanged backlog on every drain step.

## Ownership checks

Stage 12 checks six rejected programs and runs their twins. The first
five compare Rust verdicts and values on the same bodies. They cover
escaping a joined local line, growing a borrowed fragment, popping a
lent heap, reusing a moved batch and aliasing two mutable queue inputs.
The last pair checks valvalia authority. A parallel arm cannot receive
Stdout. Writing from the owner after the join is allowed.
