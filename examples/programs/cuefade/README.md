# Cue Fade

Check a rehearsal on paper. Every level comes from the input. The program reads
stdin and writes text to stdout. It has no way to contact a lighting desk.

Run from the repository root with the valvalia executable next to its library.

```sh
export VALVALIA_COMPILER="$PWD/target/valvalia"
D=examples/programs/cuefade
"$VALVALIA_COMPILER" run "$D/main.vva" --no-store \
  --library-dir "${VALVALIA_COMPILER%/*}/library" --engine native \
  --grant input --grant out < "$D/fixtures/interrupt.txt"
```

The [interruption](fixtures/interrupt.txt) rises towards 100 for four ticks.
At tick 2 the second go starts from 50 and heads for zero in two ticks.
The [levels](fixtures/interrupt.out) are 0, 25, 50, 25 and 0.

## Sheet and log

One header, one or more tracks in priority order, one or more cues, then
commands ordered by tick. Separate fields with ASCII whitespace and records
with newlines. Numbers are unsigned decimal. Names are case sensitive and
contain 1–16 ASCII letters, digits or underscores. Cue names are unique
across all tracks. Track names have their own namespace.

```text
decode|play CHANNELS LAST
track NAME DEFAULT
cue TRACK NAME CHANNEL LEVEL [CHANNEL LEVEL ...]
go TICK CUE [DURATION]
```

Track defaults are tick counts, `snap` for zero or `length` for the length
of the track name. Channels start at 1. A cue may address each channel once.
An omitted duration uses its track default. The first go on a channel starts
from zero. A zero duration takes effect at once. Each tick evaluates existing
fades, runs commands in file order and samples once. With elapsed time k
clamped to duration d > 0, level is floor(((d−k) × start + k × target) / d).
The start of a replacement is the track's current integer level. Unlisted
channels keep advancing.

`decode` normalizes the decoded log and makes defaults explicit. `play` gives
one frame record per tick and channel. Errors give one-based line, field and
reason. A batch separates shows with `%` and strips surrounding whitespace
from each. A dot line terminates each answer.

A batch allows 256 shows, 262144 UTF-8 bytes and 8388608 bytes of replies.
A batch error has location 0 0 and ends processing. Each show allows 1–16
channels, last tick 0–4095 inclusive, at most 8192 tick/channel pairs,
8 tracks, 128 cues, 512 events, levels 0–255 and durations 0–1000000.

Commands can also be interleaved with go.

```text
release TICK TRACK CHANNEL
manual TICK CHANNEL LEVEL
clear TICK CHANNEL
black TICK 0|1
```

Highest claimed level wins, ties going to the earliest track, including ties
at zero. Release forgets that track's fade and name history on that channel.
A manual setting overrides the winner, including at zero, until clear.
Blackout (1) forces final output to zero until switched off (0). Neither
control pauses any fade. See the [covered change](fixtures/cover.txt).

```text
F TICK CHANNEL FINAL UNDERLYING TRACK CUE MANUAL BLACK
```

A dash marks an absent track, cue or manual setting. An unclaimed channel has
underlying level zero.

## Trace and inspection

Use `trace` in place of `play` for a complete tick 0 followed by changed
records in channel order. A change means any field after the channel
differs. To reconstruct each frame, keep the most recent record per channel.

`inspect TICK CHANNEL` requests an explanation after all commands for the
tick, even those following the request. The replies follow that tick's
frame records in request order. Each I line is followed by a C line for
each claim in priority order. An empty list means no track claims it.

```text
I TICK CHANNEL
C TRACK LEVEL START TARGET START_TICK DURATION FIRST_CUE LAST_CUE
```

The endpoints describe the last go even after the fade completes. The first
cue name dates from the first claim since release. Both names borrow the
sheet text. The temporary change slot can go away immediately.

## Seek after a completed tick

`jump CHANNELS LAST` takes the same show and commands except for inspect.
Append 1–64 `seek TICK` lines in any order (at most 512 requested channel
records in total). Each returns the entire frame and inspections of every
channel. The program indexes completed ticks 2, 5, 8 and so on. It restores
the most recent snapshot through the requested tick and plays any intervening
commands. Before tick 2 it starts empty.

The checkpoint stores the event cursor, blackout and manual settings, and
one entry per track/channel pair. An active entry includes both cue IDs, the
level, endpoints, start tick and full duration. This private encoding lives
for one show only.

## Replace a definition

Use `edit` instead of `trace`. Append a single
`replace TRACK CUE CHANNEL LEVEL [CHANNEL LEVEL ...]`. A successful edit
prints `edited FIRST_USE KEPT` before the revised trace. A dash for first
use means the cue never ran. KEPT counts the old checkpoints strictly before
that first use. Their trace bytes and state remain valid. Playback resumes
one tick after the last retained checkpoint, or from the beginning.

A replacement with a bad assignment or changed track prints
`rejected LINE FIELD REASON` followed by the unmodified trace. Syntax errors
outside the replacement still fail the show.

## Consecutive windows

```text
block|parallel CHANNELS LAST CUT SLOTS REVERSE RETRY
```

The log and output follow `trace`. CUT is 1–64 ticks and the final window
may be shorter. SLOTS is 1–4. Each slot owns a contiguous span of tracks in
priority order. It keeps its accepted claims between calls and proposes an
updated state plus typed claim, level and release messages for the half-open
window. It sends a completion even when it has no tracks or no changes.

REVERSE and RETRY are 0 or 1. Reverse presents replies in reverse order.
Retry needs at least two slots. On the second window (the only one for a
short show), it deliberately drops a completion, repeats a slot, shifts a
range, forges a slot ID, changes a revision, corrupts a proposed value,
damages a message and miscounts the evaluations. Each test prints
`rejected REASON BEGIN END` before the normal retry. Each refusal checks
that the encoded board, accepted slots, trace position, previous samples
and counters still agree with the last completed boundary.

Validation checks coverage and shape before using a producer-supplied
index to address a slot or channel. A shadow of each accepted slot checks
message order and contents against the instruction list, including silent
holds and the final proposed state. Only then does the owner merge by
tick and priority, run the controls in file order, inspect and commit.
Controls cannot affect a track's fade.

Both window modes allow one final `replace`. Here KEPT counts complete
windows before the first affected block. At that boundary the owner asks
for the block under the old definition, installs the new definition and
then takes delivery. The genuine old replies have the right tick interval
and a stale revision. They produce `rejected revision BEGIN END` even if
the edit repeats the old targets. The next attempt starts from the same
accepted slots. An unused cue keeps every window. A bad replacement keeps
the original show. See [a change during blackout](fixtures/late.txt) and
[the resulting trace](fixtures/late.out).

## Scoped workers

`block` produces the replies one slot at a time. `parallel` uses
[`std::task::update`](dispatch.vva) for two slots. Both jobs read one
snapshot. The library calls `spawn` and joins its worker answer once
before handing both owned proposals to the owner. The callback only
collects them. For one, three or four slots, `std::slice::par_for_each`
fills separate result cells. In both paths the owner can reverse the
delivery after the join. Only the owner holds input and output grants.

Slot identity survives changes of system thread. The owner keeps the
latest accepted cells, their first cue IDs, start levels, targets, times,
last cues and active sets in priority order. At each parallel boundary
[the audit](audit.vva) checks the slots against the board, including
the hidden claims, the event cursor and the last printed samples.

```sh
for n in 1 2 4; do
  "$VALVALIA_COMPILER" run "$D/main.vva" --no-store \
    --library-dir "${VALVALIA_COMPILER%/*}/library" --engine native \
    --grant input --grant out --grant threads="$n" < "$D/fixtures/restart.txt"
done
```

The optional Threads grant defaults to one. The [restart case](fixtures/restart.txt)
uses two slots, a zero tie, equal rising fades and a release. After silent
windows the front track returns under blackout with a new first cue.
[The answer](fixtures/restart.out) names both claims at the tie. A manual
zero and blackout mask the fade without preventing the other track from
reaching 53 at tick 8.

### Ordering with other task designs

The library used here has no phase, pool or stream API. These are design
considerations for the same protocol.

* A phase would group sends by producer in input order, keeping local
  order. Request one completion per producer. To recover time order,
  keep a cursor per group and consume the current tick in priority order,
  just as [the merge](merge.vva) does for a vector of replies.
* With a pool, rejecting an old reply would leave worker mutations intact.
  Have workers prepare private proposals and install only the accepted
  versions. One shutdown would return the latest installed state per slot
  in input order, including holds and unfinished fades. Pool identity and
  version alone cannot check a cue revision, ticket interval, contents,
  ownership of channels, coverage or tie breaking. Those remain program
  checks.
* A stream could deliver one window per step in slot order. Each live slot
  must return a completion, including `Some(batch)` with no messages on a
  hold. Reserve `None` for the end of that producer. Validate the complete
  step, then merge by tick and track before beginning the next step.

## Cost of scanning

`scan` and `active` take the block header and append
`counts EVALUATIONS CHANGES CHECKPOINT_BYTES MESSAGE_BYTES`. A scan visits
all slots and all channels each tick. The active path keeps a bit per moving
fade, clears it upon completion and resamples channels with messages or
control changes. It still emits holds at tick 0 and answers every inspection.
A blackout transition dirties every channel. Normal blocks use this path.

Evaluations count the producer's ongoing level calculations before events.
The validator checks that count and the final work list. Changes count F
rows, including tick 0. Checkpoint bytes are the actual encoded board body
saved at each block end for these modes. Message bytes use the packed sizes
in [metrics.vva](metrics.vva), including empty completions. Neither includes
allocator overhead, trace text or the proposed slot returned by ownership
transfer.

Time the same two modes after parsing on each engine and in Rust. The
separate [profiling entry](profile.vva) takes a Clock grant in addition
to input and out. It expects the small trusted benchmark sheets.

```sh
for case in holds busy black; do
  for engine in interpreter native rust; do
    python3 -B "$D/speed.py" "$engine" "$case"
  done
done
```

Medians of eight observations per cell on the shared devmain Linux host.
The order alternates between scan first and active first. The timer covers
window planning, execution, proposal checks, checkpoint encoding, mixing and
trace formatting. It excludes compilation, parsing and writing stdout. Rust
times expanding its desk tables and formatting its own mix, with checkpoint
sizes computed from the table contents. It has no proposal validator.
The ratio divides interpreter time by native time. Both traces and all counters
were checked before reporting. The shared host adds scheduling variation.
The test has no timing threshold.

| Case | Mode | Interpreter ns | Native ns | Ratio | Rust ns | Evaluations | F rows | Checkpoint B | Message B |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| holds | scan | 582415825 | 58950 | 9879.8 | 68037 | 1140 | 14 | 393 | 316 |
| holds | active | 217150360 | 28634 | 7583.7 | 66750 | 20 | 14 | 393 | 316 |
| busy | scan | 849949532 | 125144 | 6791.8 | 40571 | 372 | 123 | 273 | 1766 |
| busy | active | 930738630 | 124709 | 7463.3 | 41517 | 198 | 123 | 273 | 1766 |
| black | scan | 766572588 | 89813 | 8535.2 | 64831 | 728 | 48 | 273 | 1162 |
| black | active | 571664139 | 77074 | 7417.1 | 64911 | 208 | 48 | 273 | 1162 |

The [interruption-heavy sheet](fixtures/busy.txt) still needs 123 frame
rows in either mode. On the interpreter the scan was faster here. The
active path saves 174 evaluations but maintains the moving set in both
producer and validator. Previously they set a bit again on every visit.
Clearing it only at completion and updating it on instructions changed
the busy active median from 967,763,207 to 930,738,630 ns on the interpreter
and from 123,887 to 124,709 ns on native. The run does not establish
a consistent speedup from this change. The larger savings come from
skipping long holds.

## Compiler controls

The [paired sources](mistakes/) cover a name outliving temporary text,
mutation while a cue is borrowed, aliasing exclusive views, a consumed
closure called again, a batch consumed twice and a worker result left
unjoined. Each rejection is pinned to the diagnostic code and line. The
passing partner must produce its exact value. Rust checks the five shared
pairs with a scalar-printing entry. Joining is a valvalia obligation.
Range, content, priority and freshness checks belong to Cue Fade.

While developing the example, an unsuffixed captured integer in a generic
policy call produced E_TRAIT. The program spells it `0usize`. Direct
`self.last = *item` from a mutable name slot produced E_BORROW. The program
reborrows the slot as shared for that assignment. The generic helper taking
an optional mutable channel worked directly. Two mutable inputs given the
same lifetime can also leave the origin of a returned pair ambiguous.
The exclusive-view pair here uses two fields of one input.

## Reproduce the comparisons

With Rust (edition 2024) and Python 3 on PATH and the compiler selected above, run from
the repository root. The Rust program accepts the same valid request batches
on stdin and is an independent bounded-fixture comparison. Only the valvalia
entry enforces the byte and batch ceilings.

```sh
mkdir -p target/cuefade
rustc --edition=2024 -O "$D/compare.rs" -o target/cuefade/compare
target/cuefade/compare < "$D/fixtures/interrupt.txt"
for engine in interpreter native; do
  python3 -B "$D/check.py" "$engine" --through 13
  python3 -B "$D/interrupt.py" "$engine"
done
```

The harness writes its input and expected output under `target/cuefade`.
The Python model builds a history per playback and channel, evaluates the
segment in force with exact fractions and floors at the point of use.
The Rust model fills complete playback tables before mixing. The trace
test expands changes back to dense rows. It exhausts the 128 two-command
scripts over eight choices at equal or adjacent ticks. The interruption
test changes one expression in a scratch copy and requires exactly
0, 25, 100, 50, 0 from that copy.

Use `--through N` for any checkpoint from 1 through 13. At 13 the harness
emits fresh valvalia IR, follows the update call to spawn and join, checks
both paired call sites and runs the entire batch at thread grants 1, 2
and 4. The Rust comparison assigns whole playbacks to scoped workers by
stride and restores priority before mixing. For each threaded script the
harness compares the complete response with serial windows, including
errors. It also checks the valid frames and explanations against playback
from tick zero with the final sheet.

On Linux the native check builds an executable per grant and samples
`/proc/PID/task` during 32 copies of [five playbacks](fixtures/groups.txt)
with one-tick windows, first with two slots and then four. The sample
includes the main thread. Counts can miss short-lived workers and a
directory read may span starts and exits. The harness checks every reply
and reports observations separately from the grant and slot count.

Observed on devmain with the checked executable for each grant.

| Threads grant | Slots | Peak tasks | Samples |
| ---: | ---: | ---: | ---: |
| 1 | 2 | 1 | 19 |
| 1 | 4 | 1 | 22 |
| 2 | 2 | 3 | 127 |
| 2 | 4 | 4 | 143 |
| 4 | 2 | 2 | 98 |
| 4 | 4 | 4 | 227 |
