# Line Bounce

Feed synthetic traces on stdin. From the repository root, set
`VALVALIA_COMPILER` to a valvalia binary with the library alongside it.

```sh
p=examples/programs/linebounce
"$VALVALIA_COMPILER" run "$p/main.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" \
    --engine interpreter --grant input --grant out < "$p/fixtures/basic.in"
python3 -B "$p/check.py" interpreter --through 12
python3 -B "$p/check.py" native --through 12
rustc --edition=2021 "$p/reference.rs" -o target/linebounce-rust
target/linebounce-rust < "$p/fixtures/basic.in"
```

Each printable ASCII line is a complete trace, for example
`2 2 x=0 y=1 | 0Rx 0Ry 1Wx`. Separate tokens with spaces. Supply a line
width in words (1–1000000), cores (1–8), 1–32 distinct lowercase names
(1–16 letters) with distinct one-word offsets (0–1000000), a vertical bar
and up to 1024 events. Numbers are unsigned decimal. Each access joins a
zero-based core, R or W and a declared name. The final LF is optional.
Input stops on a nonprintable byte or a limit of 65536 bytes per line
excluding LF, 1024 traces or 1048576 bytes total.

Output starts with trace number, width, cores, fields and accesses.
Field rows give ID, name, offset and floor(offset/width). Access rows
give ID, core, operation and field ID. IDs start at zero. Errors give a
one-based line and token column plus the reason. A missing token points
just beyond the line. Structural errors skip a trace. Stream errors stop
the input and an I/O error uses zero for both positions.

Each event row gives layout, event, line, hit or miss, and the core supplying
dirty data (`-` if absent). Writes invalidate other live copies in ascending
core order. A lost row gives layout, event, line, writer, victim, written word
(original offset), whether sharing is true, last victim event on that word
or `-`, last victim event on the line and that event's word. A word counts
until invalidation even after the core touches another word or gives up
exclusive ownership. No capacity evictions or prefetch occur.

Append `--mutation` to either check command to test just the class decision
with [the three controls](fixtures/sharing.in). The scratch version forgets
all but the last word when classifying the victim. Only the first trace's
original line should change, from true to false.

Layout 0 uses the given offsets. Layout 1 assigns one line per field in
declaration order. Original word offsets and field IDs remain stable.
Core and word rows give layout, core or field ID, hits, misses, dirty
data received, true and false invalidations caused. Pair rows give layout,
sender, recipient, dirty transfers, true and false invalidations in that
direction. Changes gives the count and first affected event (`-` for none).
Changed rows identify every difference in hit status, transfer source or
ordered losses including the evidence, ignoring line renumbering.
The separate exhaustive.py ENGINE check covers the 585 traces of lengths 0 through 3 over two fields, two cores and two operations.

Retire rows are ordered by fill event within a layout. They give layout,
fill, core, line, invalidating event (`-` for still present at close),
last access and count. Each following run gives layout, fill, field ID,
first and last access, and count. Intervening events by other cores or on
other lines do not split a run. The owner carries a linear history through
clean and dirty states and consumes it to produce the runs.

Fill gives layout, event and `first` or the event that actually removed
this copy. Later writes while absent do not become the reason. Each fill
must account for one retirement. The owner checks the sequence of touches
against the input and expands the runs to verify exact coverage.

The grouped replay assigns each layout and line to a stable slot. The
owner sends numbered events in short batches, then orders replies by
event and layout. The model keeps victims in ascending core order. Each
layout is compared with a serial pass including all touches and final
retirements. The Rust witness keeps a separate map per core and runs the
two layouts in one thread scope. The Python oracle works back from each
event to the last foreign write.

An optional token immediately after the bar selects replay settings.
`@2,2,0,1,0` gives the defaults. Its five decimal values are slot count
(1–4), events per batch (1–1024), rotation (0 through slots minus one),
reversed delivery (0 or 1), and fault checks (0 or 1). The destination is
(line + layout + rotation) modulo slots. The last flag exercises wrong
trace, batch, slot coverage, missing, duplicate, late and misrouted replies.
The owner keeps its previous snapshot on refusal and accepts the complete
batch once. Rust checks the settings and supplies the same serial answer
within each layout. It does not inject delivery faults.

Place `~N` after any replay settings and before the events to pause after N
events. N ranges from zero to the number of events. The owner finishes a
copy of the paused state against that prefix, checks an empty round on the
retained slots and resumes them. Only the complete trace goes to stdout.

## Measuring work

```sh
python3 -B "$p/speed.py" interpreter
python3 -B "$p/speed.py" native
"$VALVALIA_COMPILER" run "$p/main.vva" --entry measure --no-store \
    --library-dir "${VALVALIA_COMPILER%/*}/library" --engine native --grant clock --grant out
target/linebounce-rust --measure
```

The measurement entry uses [four eight-event workloads](fixtures/speed.in).
IDs 0–3 are hits, adjacent writes, four readers and already separated writes.
Variants 0 and 1 keep their slots across every cut. Variants 2 and 3 replay
from the start at each cut. Even variants keep the full log and odd ones
coalesce consecutive touches to a word within a residency. Each round takes
one event. Every variant must match the same final outcomes and histories.

Each raw row gives workload, variant, line lookups, invalidations, returned
records (one outcome per lookup and one retirement per invalidation), live
copies before final close, stored records across all final-trace histories,
runs, hits, dirty transfers, true and false losses, then elapsed nanoseconds.
The first three work counters include repeated prefixes. Timers surround
replay including final close. Compilation, parsing, checks against the serial
reference and output are outside that interval. Python checks the counters
before reporting times in workload and variant order. Rust includes scoped
thread creation and uses per-core maps. The clocks measure tool work only.

## Compiler controls

The [six mistakes](mistakes) each have a passing file ending in `_ok`.
The expected diagnostic and line are in the first comment. The checks
also compile each adapted source with Rust, replacing the linear and
sealed modifiers with ordinary structs and using a scoped pair of jobs.
Rust accepts the early return because a live vector can be dropped, while
valvalia requires discharge on every normal path. Both reject retiring
twice, appending under a live view, assigning a private endpoint, sending
one slot twice, and using a moved output vector.
