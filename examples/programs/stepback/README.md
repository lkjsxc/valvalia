# Step Back

Read an offline recording and its command script. No access to a live process.
From the repository root, with `VALVALIA_COMPILER` set to an absolute path
and its library alongside it, run

```sh
p=examples/programs/stepback
{ cat "$p/fixtures/recursive.trace"; echo script; cat "$p/fixtures/rows.script"; } |
  "$VALVALIA_COMPILER" run "$p/main.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine interpreter --grant input --grant out
python3 -B "$p/check.py" interpreter --through 1
python3 -B "$p/check.py" native --through 1
```

The first line lists `symbols` followed by distinct identifiers. Then each
event gives a thread (0..7), source line (1..999999), and `enter FUNCTION`,
`set LOCAL INT64` or `return`. The line `script` starts commands. `rows`
prints normalized events with one-based positions. Separate sessions with
`%%` on its own line. A dot ends each answer. Errors identify one-based row
and whitespace-separated field. Input is UTF-8 up to 4 MiB, 8192 bytes per
line, 12500 lines per session, 128 ASCII identifiers up to 32 bytes,
4096 events and 512 commands. Replies are limited to 1 MiB per session.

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

For incremental validation use a `record ID` line after the symbols, then
`batch ID NUMBER` before each group of events. Numbers start at one.
Each reply gives the accepted batch number and cumulative event count,
or the rejected number, proposed event position and reason. A bad stamp,
decode failure or stack error leaves all threads and the expected number
unchanged. Fix and retry in the same input. Empty groups advance only the
batch number. A malformed header aborts the session. See
[the retry example](fixtures/retry.trace). Validation is by batch within a
bounded input. There is no disk state between runs.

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
These short samples are workload observations, not throughput estimates.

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
