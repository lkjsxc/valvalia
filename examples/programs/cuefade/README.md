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
block CHANNELS LAST CUT SLOTS REVERSE RETRY
```

The log and output follow `trace`. CUT is 1–64 ticks and the final window
may be shorter. SLOTS is 1–4. Each slot owns a contiguous span of tracks in
priority order. It keeps its accepted claims between calls and proposes an
updated state plus typed claim, level and release messages for the half-open
window. It sends a completion even when it has no tracks or no changes.

REVERSE and RETRY are 0 or 1. Reverse presents replies in reverse order.
Retry needs at least two slots. On the second window (the only one for a
short show), it deliberately drops a completion, repeats a slot, shifts a
range, forges a slot ID, changes a revision and corrupts a proposed value.
Each test prints `rejected REASON BEGIN END` before the normal retry.

Validation checks coverage and shape before reading any producer-supplied
index. A shadow of each accepted slot checks message order and contents
against the instruction list, including silent holds and the final proposed
state. Only then does the owner merge by tick and priority, run the controls
in file order, inspect and commit. Controls cannot affect a track's fade.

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

Time the same two modes after parsing on each engine and in Rust.

```sh
for case in holds busy black; do
  for engine in interpreter native rust; do
    python3 -B "$D/speed.py" "$engine" "$case"
  done
done
```

One observation per cell on the shared devmain Linux host. The timer covers
window planning, execution, proposal checks, checkpoint encoding, mixing and
trace formatting. It excludes compilation, parsing and writing stdout. Rust
times expanding its desk tables and formatting its own mix, with checkpoint
sizes computed from the table contents. It has no proposal validator.
The ratio divides interpreter by native time. Both traces and all counters
were checked before reporting. These small single runs illustrate costs,
with no timing threshold.

| Case | Mode | Interpreter ns | Native ns | Ratio | Rust ns | Evaluations | F rows | Checkpoint B | Message B |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| holds | scan | 566920875 | 88176 | 6429.4 | 88386 | 1140 | 14 | 393 | 316 |
| holds | active | 278868402 | 41367 | 6741.3 | 65513 | 20 | 14 | 393 | 316 |
| busy | scan | 976935367 | 162665 | 6005.8 | 56216 | 372 | 123 | 273 | 1766 |
| busy | active | 927921067 | 133961 | 6926.8 | 47469 | 198 | 123 | 273 | 1766 |
| black | scan | 723357529 | 150773 | 4797.7 | 84819 | 728 | 48 | 273 | 1162 |
| black | active | 557564580 | 110397 | 5050.5 | 68077 | 208 | 48 | 273 | 1162 |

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

With Rust and Python 3 on PATH and the compiler selected above, run from
the repository root. The Rust program accepts the same valid request batches
on stdin and is an independent bounded-fixture comparison. Only the valvalia
entry enforces the byte and batch ceilings.

```sh
mkdir -p target/cuefade
rustc --edition=2024 -O "$D/compare.rs" -o target/cuefade/compare
target/cuefade/compare < "$D/fixtures/interrupt.txt"
for engine in interpreter native; do
  python3 -B "$D/check.py" "$engine" --through 12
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
