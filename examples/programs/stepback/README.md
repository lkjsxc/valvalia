# Step Back

Step Back reads a recorded execution and a command script. It never attaches
to a process or runs the recorded code. In the [sample](fixtures/recursive.trace),
two calls to `f` write `x` on the same thread at the same source line.
After the inner return, [ask](fixtures/last.script) who changed the outer
call's `x`. The frame ID is the call's **enter position**.

From the repository root, set `VALVALIA_COMPILER` to the absolute path of
a valvalia executable with its matching `library/` alongside it. For example,
with both in `target/`, run the following. If the compiler is already set,
the command keeps that path.

```sh
export VALVALIA_COMPILER="${VALVALIA_COMPILER:-$PWD/target/valvalia}"
p=examples/programs/stepback
mkdir -p target
{
  cat "$p/fixtures/recursive.trace"
  echo script
  cat "$p/fixtures/last.script"
} > target/stepback.in
"$VALVALIA_COMPILER" run "$p/main.vva" --no-store \
  --library-dir "${VALVALIA_COMPILER%/*}/library" --engine interpreter \
  --grant input --grant out --grant threads=2 < target/stepback.in
```

The debugger adds a dot line after the [expected answer](fixtures/last.out).
Event 5 returned from frame 3. Its write of 9 at event 4 doesn't belong
to frame 1.

```text
stop 5 thread 0 line 3 actor 3
event 2 frame 1 - -> 4
.
```

## Recording and commands

The first line lists `symbols` followed by distinct identifiers. Then each
event gives a thread (0..7), source line (1..999999), and `enter FUNCTION`,
`set LOCAL INT64` or `return`. The line `script` starts commands. `rows`
prints normalized events with one-based positions. Separate sessions with
`%%` on its own line. A dot ends each answer. Errors identify one-based row
and whitespace-separated field. Input is UTF-8 up to 4 MiB, 8192 bytes per
line, 12500 lines per session, 128 ASCII identifiers up to 32 bytes,
4096 events and 512 commands. Identifiers start with a letter or underscore
and can also contain digits after that. Replies are limited to 1 MiB per
session, excluding the dot line. An invalid input encoding or a file,
line or line-count overflow ends input with `error 0 0 input`.

`changes` prints each acting frame's enter ID and the affected local's old
and new value. A dash means absent. Each thread starts empty and can keep
64 live frames with a total of 128 live variables. An empty stack cannot
take a set or return. Ending with a live frame is valid.

`seek K` moves to the state after event K (zero for the empty prefix).
`where` identifies its actor, even if that frame just returned.
`show THREAD` lists live frames from top to bottom with locals in name order.

`next` and `back` move one global event. A miss preserves the stop. Undo
uses a detached image for a return, and the prior value for a set.

`tree THREAD` gives the full recording's call forest in breadth-first order
with enter, function, exit (dash if open) and parent (zero for roots).
`names THREAD` gives the same calls in enter order. The names are borrowed
from the symbol table and survive the temporary search index.

`thread T` selects a thread (initially zero). `step +` or `step -` moves
strictly to its next or previous event, crossing all other events on the
way. `over` requires the resulting depth to be at most the starting depth,
`out` strictly less. Both directions land after the qualifying event.

`break FUNCTION LINE [LOCAL VALUE]` installs or replaces a breakpoint.
`clear FUNCTION LINE` removes it. `continue +` and `continue -` seek the
nearest selected-thread hit strictly beyond the cursor. Conditions use
the acting frame after enter or set and just before return. Missing locals
fail equality even for zero.

`watch FRAME LOCAL` chooses a live frame on the selected thread by its
enter event. The local may still be absent. `find +` or `find -` moves
strictly to a change, printing its stop, actor, old and new value. A watch
retains that identity across returns, and only works on its own thread.
`last FRAME LOCAL` reports the most recent change **including** the cursor
without moving. Repeated writes of the same value and returns do not count.

`index K` builds checkpoints every positive K events and indexes sets
and changes by frame and local. Seeks restore the closest saved prefix at
or before the goal. Zero is implicit. Checkpoints use eight-byte words,
two per thread, three per frame, two per binding. More than 4 MiB of
payload rejects the request, retaining the previous index. `replay`
discards it and returns to scans and seeks from zero (the default).

## Numbered deliveries

For incremental validation put `record ID [serial|paired|reverse]` after
the symbols, then `batch ID NUMBER` before each group of events. Start
headers in column one with a space before the ID. IDs and numbers are
unsigned decimal integers. Numbers start at one.
Each reply gives the accepted batch number and cumulative event count,
or the rejected number, proposed event position and reason. A bad stamp,
decode failure or stack error leaves all threads and the expected number
unchanged. Fix and retry in the same input. Empty groups advance only the
batch number. A malformed header aborts the session. See
[the retry example](fixtures/retry.trace). Validation is by batch within a
bounded input. There is no disk state between runs.

The default `serial` sends one group through the same proposal checks.
In `paired` the owner moves even and odd threads' saved stacks, symbol IDs
and events into two jobs with `std::task::spawn`. Both finish before the
call returns. The owner joins once and checks the answers in slot order,
or in the opposite order under `reverse`. A scheduling grant can change
execution without changing slot identity. Only the owner performs I/O.

The owner saves and restores a copy of the accepted state before dispatch.
It checks the recording, generation, batch, first position and slot,
then reconstructs both transitions and final stacks using flat frames.
It reports the earliest bad event across slots. On success it installs the
stacks and merges records by global position. A slot with no work returns
an empty list and its unchanged state. It can receive work again.

[Delayed delivery](fixtures/delivery.trace) uses `hold ID NUMBER` in place
of a batch header. The owner saves one joined proposal until `deliver`.
A second hold reports `busy`. Delivering with nothing held reports
`no delivery`. A `reopen` starts the same recording at batch 1 with a new
generation and an empty history. The saved answer survives so the owner can
detect and reject a stale reply, even when the recording and number match.

### Other delivery models

Only scoped spawn and join were used here. These are design implications
for protocols absent from the tested library.

- A phase groups sends by producer in input order and preserves each
  producer's send order. Wait for all groups, then place each change at
  its global position and check that every position appears once.
- A pool could keep the latest proposed stacks and last event per slot.
  Rejecting an old reply would leave those worker mutations in place.
  Keep the accepted copy at the owner and seed each retry from it. Shut
  down once to recover the workers' latest states in original slot order.
  They may still include rejected work. The program must check freshness,
  contents and completeness before publishing any batch.
- A stream delivers one step in slot order. Send a tagged list per slot
  per batch, including `Some(empty)` for silence. Only `None` retires the
  producer. Buffer by batch and global position until all expected slots
  have answered. An early retirement with missing events is an error.

## Reproduction

Use Python 3, rustc with the 2021 edition, and Linux with procfs for the
native thread samples. The Rust comparison uses flat stacks and replays
from zero for debugger queries. The Python oracle snapshots every stop
and keeps each return's acting frame separately. From the same shell run

```sh
rustc --edition=2021 -O "$p/model.rs" -o target/stepback-model
target/stepback-model < target/stepback.in
python3 -B "$p/check.py" interpreter --through 13
python3 -B "$p/check.py" native --through 13
python3 -B "$p/limits.py"
```

Choose a stage from 1 through 13 for a cumulative check. The last stage
emits fresh valvalia IR, checks for a paired call inside `std::task::spawn`
and compares serial, paired and reversed deliveries at grants 1, 2 and 4.
A separate fixture corrupts joined replies before publication and retries
each rejected batch. On native the harness repeats a paired session 64
times and samples `Threads` from the executable's process status. The grant,
two logical slots and observed maximum are separate quantities. Samples
can span thread starts and exits.

The separate `limits.py` check exercises the larger bounds on Rust and
native, including exactly 4 MiB and one byte over, full stacks, 4,096
events, an oversized index, and output either side of the 1 MiB limit.

## Query benchmark

Stage 11 also runs `speed.vva` with `--grant clock` and the same two
stream grants, and `model speed` built by rustc -O. Only the benchmark takes
a clock. The harness supplies three validated traces, each followed by
`probes` and eight stops. Time covers the eight seeks and inclusive reverse
searches for frame 1's x, with K=8 or replay from zero. It excludes input,
compilation, indexing, output and the comparison. The three counts preceding
the times are events replayed, encoded checkpoint payload bytes (excluding
allocator and index overhead) and search records examined. A scan reads
one change per event. The index counts position probes plus one change on
a hit. Rust uses flat stacks and reports the equivalent encoded byte count.
These short samples describe only the supplied workloads.

## Ownership checks

Stage 12 runs the six passing twins under [ownership](ownership) and
requires a diagnostic for each bad body. They cover a returned local
view, invalidating a queued name, a short-lived caller name, reuse of a
moved box, concurrent exclusive captures and a second join. The Rust
adapter uses scoped threads and a consuming result wrapper. Rust checks
the move on a second join. Only valvalia requires a join on every normal
path. Frame identity, timeline order, stale replies, bounds and rollback
remain application checks. Valvalia also forbids even one exclusive view
captured inside a task. The passing pair moves independent owners instead.
