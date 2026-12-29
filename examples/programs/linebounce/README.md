# Line Bounce

Replay synthetic accesses twice and list what changes when each field gets a
line of its own. For example, in `2 2 x=0 y=1 | 0Wx 1Wy 0Rx`, the write
at 1 removes core 0's copy even though the cores write different words.
Access 2 has to reload it. With padding there is no victim at 1, and access
2 hits. These are predictions for a model with unlimited space, no prefetch
and one total access order. The tool reads no hardware counters.

From the repository root, set `VALVALIA_COMPILER` to a valvalia binary with
its library alongside it. Use Python 3.10 or later and `rustc` on PATH.

```sh
p=examples/programs/linebounce
mkdir -p target
"$VALVALIA_COMPILER" run "$p/main.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" \
    --engine interpreter --grant input --grant out --grant threads=2 < "$p/fixtures/basic.in"
rustc --edition=2021 "$p/reference.rs" -o target/linebounce-rust
target/linebounce-rust < "$p/fixtures/basic.in"
```

## Input

Each printable ASCII line is a complete trace. Separate tokens with spaces.
Supply a line width in words (1–1000000), cores (1–8), 1–32 distinct
lowercase names (1–16 letters) with distinct one-word offsets (0–1000000),
a vertical bar and up to 1024 events. Numbers are unsigned decimal.
Each access joins a zero-based core, R or W and a declared name. The
final LF is optional. Input stops on a nonprintable byte or a limit of
65536 bytes per line excluding LF, 1024 traces or 1048576 bytes total.

An optional token immediately after the bar selects replay settings.
`@2,2,0,1,0` gives the defaults. Its five decimal values are slot count
(1–4), events per batch (1–1024), rotation (0 through slots minus one),
reversed delivery (0 or 1), and fault checks (0 or 1). Place `~N` after
any replay settings and before the events to pause after N events, from
zero through the end. For example, try `2 2 x=0 y=1 | @2,1,1,1,1 ~1 0Wx 1Ry 1Wx`.

## Reading a report

Output starts with trace number, width, cores, fields and accesses.
Field rows give ID, name, offset and floor(offset/width). Access rows
give ID, core, operation and field ID. IDs start at zero. Errors give a
one-based line and token column plus the reason. A missing token points
just beyond the line. Structural errors skip a trace. Stream errors stop
the input and an I/O error uses zero for both positions.

Layout 0 uses the given offsets. Layout 1 assigns one line per field in
declaration order. Original word offsets and field IDs remain stable.

* `event` gives layout, event, line, hit or miss before the access and
  the core supplying dirty data (`-` if absent). A read cleans the supplier.
  A write leaves exactly one holder, dirty.
* `fill` gives layout, event and `first` or the event that removed the
  previous copy. Later writes while absent do not become the reason.
* `lost` gives layout, event, line, writer, victim, written word (original
  offset), whether sharing is true, last victim event on that word or `-`,
  last victim event on the line and that event's word. A word counts until
  invalidation even after the core touches another word or gives up
  exclusive ownership. Victims appear in ascending core order.
* `retire` gives layout, fill, core, line, invalidating event (`-` for
  still present at close), last access and count. These rows are sorted by
  fill within each layout. Each following `run` gives layout, fill, field
  ID, first and last access, and count. Intervening events by other cores
  or on other lines do not split a run.
* `core` and `word` give layout, core or field ID, hits, misses, dirty
  data received, true and false invalidations caused. `pair` gives layout,
  sender, recipient, dirty transfers, true and false invalidations in that
  direction.
* `changes` gives the count and first affected event (`-` for none).
  Each `changed` row identifies a difference in hit status, transfer
  source or ordered losses including their evidence. Mere line
  renumbering does not count.

Per layout there are at most 1024 fills, losses, retirements and runs
each. A loss consumes a different fill, and a run contains a distinct
touch. Each model counter is at most 1024. There are at most 96 summary
rows per layout, 32 field rows and 1024 each of access and changed rows.
This gives fewer than 13000 rows of at most 128 bytes each, below the
2 MiB guard per trace. The program emits one trace at a time.

## Who owns a copy

A slot owns both tables for its lines across calls. The destination is
(line + layout + rotation) modulo slots. Two slots use `std::task::update`.
Both jobs read one immutable snapshot and return owned proposals.
Other slot counts use `std::slice::par_for_each` over distinct mailboxes.
Only the owner does I/O. The slot number stays stable even if the thread
changes between calls.

After the join, the owner can reverse reply delivery. It checks trace,
batch, slot, line, event range, ordering, coverage, victims and table
shape before installing either change. In fault-check mode it also looks
back in the trace to verify each reported transfer, miss, victim and
resident history. It injects bad replies and checks the cursor, slots and
logs are unchanged on rejection, then accepts the original proposals once.
These extra scans can be expensive on long traces.

A pause finishes a copy of the state against the prefix, checks an empty
round on the retained slots and resumes them. Only the complete trace goes
to stdout. The owner compares each layout against uninterrupted serial
replay, including final retirements. For every returned residency the
owner moves one linear history through clean and dirty states and consumes
it to produce the runs. The checker requires each such history to be used.
The program separately matches fills to retirements and expands every run
against the input to ensure each event belongs to exactly one history.

A phase could collect the per-producer messages in order. A pool could
retain the slots and reject stale replies, but a rejected version would
still leave any worker mutations in place. Proposed edits must stay
separate until coverage is known. In a stream, `None` would end that
producer for the stream, so an empty batch would need an explicit message.
Even with one outcome per step in worker order, slot 0 may have event 7
while slot 1 has event 2. The event number lets the owner restore order
and detect missing or repeated work across layouts. These three APIs
are prospective. This program uses only the scoped calls above.

## Checks

```sh
for engine in interpreter native; do
    python3 -B "$p/check.py" "$engine" --through 13
    python3 -B "$p/check.py" "$engine" --through 13 --replay-only --threads 2
    python3 -B "$p/check.py" "$engine" --through 13 --replay-only --threads 4
    python3 -B "$p/check.py" "$engine" --through 13 --mutation
    python3 -B "$p/exhaustive.py" "$engine"
done
python3 -B "$p/threads.py"
```

The cumulative check defaults to a grant of one. It writes expected text
under `target/linebounce` before execution and compares every byte from
Rust and valvalia. The Rust witness uses a map per core and runs both
layouts in one thread scope. It checks the settings and computes a serial
answer per layout without injecting delivery faults. The Python oracle
looks backwards from each event to the latest foreign write. The exhaustive
check runs all 585 traces of lengths 0 through 3 over two fields, two cores
and two operations, in batches of 39. Run checks one at a time.

The mutation check uses [three controls](fixtures/sharing.in). The scratch
version consults just the last word when classifying the victim. Only the
first trace's original line should change, from true to false, along with
the corresponding core, word and pair totals. The victim
read x and then y before the write to x. Removing the first read or
separating the words makes both versions agree.

On Linux, `threads.py` checks paired calls in fresh valvalia IR and samples
the native process under `/proc` with two and four slots at each grant. Each
run checks 128 repetitions of a 24-event trace. The grant sets a maximum.
A sample can miss a short-lived thread.

The [six mistakes](mistakes) each have a passing file ending in `_ok`.
The expected diagnostic and line are in the first comment. The checks
also compile each adapted source with Rust, replacing the linear and
sealed modifiers with ordinary structs and using a scoped pair of jobs.
Rust accepts the early return because a live vector can be dropped, while
valvalia requires discharge on every normal path. Both reject retiring
twice, appending under a live view, assigning a private endpoint, sending
one slot twice, and using a moved output vector.

## Measuring work

```sh
python3 -B "$p/speed.py" interpreter
python3 -B "$p/speed.py" native
"$VALVALIA_COMPILER" run "$p/main.vva" --entry measure --no-store \
    --library-dir "${VALVALIA_COMPILER%/*}/library" --engine native \
    --grant clock --grant out --grant threads=1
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
