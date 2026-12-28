# Pane Grid

Replay a byte log into a stack of opaque terminal panes. Each pane has its own
cursor, decoder, history and styled cells. A frame compares the composed cells
with the last accepted frame and emits maximal changed runs. The separate
trace reader can reconstruct a full grid from those runs alone.

## Commands

From the repository root with a prebuilt valvalia and Rust 2021 on PATH,
set `VALVALIA_COMPILER` to the absolute path of the compiler. Use `interpreter`
or `native` for the engine.

```sh
P=examples/programs/panegrid
mkdir -p target
engine=native
"$VALVALIA_COMPILER" run "$P/main.vva" --engine "$engine" --grant input --grant out < "$P/fixtures/runs.log"
"$VALVALIA_COMPILER" run "$P/main.vva" --engine "$engine" --entry threaded --grant input --grant out --grant threads=2 < "$P/fixtures/paired.log"
"$VALVALIA_COMPILER" run "$P/main.vva" --engine "$engine" --entry timed --grant input --grant out --grant clock < "$P/fixtures/runs.log"
```

The ordinary program uses stdin and stdout. The timed entry measures each scene
in monotonic nanoseconds, including composition and trace encoding. It excludes
command parsing and writes to the host. A threaded entry grants a scheduling
width including the caller. Native execution can start a sibling and may fall
back to serial execution. The interpreter evaluates the paired calls in order.
No program entry needs a directory, arguments or network access.

## Log

Each nonempty line is one command. Fields are decimal integers separated by
whitespace. Coordinates and indexes start at zero. A pane origin or clip origin
uses biased coordinates, so `80 24` denotes the upper left of the viewport.
Subtract 80 and 24 respectively to obtain screen coordinates. This permits
negative origins without signed fields. Clips and ranges exclude the far edge.

| Command | Effect |
| --- | --- |
| `10 width height` | Begin a fresh scene. Both frame buffers start blank. |
| `11 id x y width height history` | Create a visible pane on top with a bounded ring of history rows. |
| `12 id col row` | Position the cursor in the live pane, clamping both axes. |
| `13 id style bytes...` | Decode and apply a complete UTF-8 record. A malformed record has no effect on the pane. |
| `14 id start end count` | Scroll that nonempty row interval up. Retain evicted rows, including blanks. |
| `15 id` | Dump cursor, live cells and history. |
| `16 id visible` | Hide (0) or show (1). |
| `17 id x y` | Move the pane. |
| `18 x y width height` | Replace the global clip. |
| `19` | Dump the current full composition without committing it. Use this after the last frame. |
| `20 id width height` | Resize from the top left. Drop clipped rows, clear cut pairs in live and retained rows and clamp the cursor. |
| `21` | Report and commit a cell diff, including an empty diff. |
| `22 reverse` | Present and commit a frame. Use 0 for row order or 1 for reverse run order. |
| `23 limit stop` | Preview a frame through a short writer without committing. |
| `24 limit stop` | Present through that writer. On failure retain all damage and the previous grid for retry. |
| `25 id count` | Erase at the cursor without moving it. |
| `26 id style bytes...` | Feed a pane's byte stream. Completed scalars apply immediately, even across frames. |
| `27 id` | Finish and reset a stream. Required before closing its pane, starting another scene or EOF. |
| `28 id position` | Move to an existing stack position. Zero is the bottom. |
| `29 id offset` | Look back this many rows, clamped to retained history. Zero follows the live screen. |
| `30 first_id` | Select the first submitted worker in the threaded entry. |
| `31 id col row width height` | Crop in pane-local coordinates. The crop moves with the pane. |
| `32 id` | Remove the pane and release its history. The ID can be reused. |

A byte list is either decimal octets or a quoted UTF-8 string. Quoted strings
support `\\`, `\"`, `\r`, `\n`, `\t` and two-digit `\xHH` escapes. For example,
this log changes only the style of A in the second frame.

```text
10 3 1
11 1 80 24 3 1 2
13 1 1 "A"
22 0
12 1 0 0
13 1 2 "A"
22 0
19
```

CR returns to column zero, LF advances or scrolls at the bottom, and tab
advances to the next multiple of four. NUL is ignored in panes. Remaining
scalars are glyphs. The cursor stops at the right edge without wrapping.
[The width table](fixtures/widths.txt) supplies exceptions to width one.
A zero-width mark replaces the previous mark on the preceding base. A wide
glyph that cannot fit is ignored. Writing either half clears its partner.
If clipping or occlusion separates a pair, the exposed half becomes an
empty cell of the same owner until the pair is visible again.

In a stream, style follows the first byte of a scalar. On invalid UTF-8,
retain the valid prefix, emit one error and ignore further bytes until
the terminator. The next stream starts at offset zero. No escape sequence
interpreter, font shaping or general Unicode width policy is implied.

### Paired logs

The [paired log](fixtures/paired.log) starts with `10`, two `11` declarations
in stacking order, then `30`. Use pane edits 12–17, 20 and 25–27, clip 18
and frame 22. End each section on a frame, optionally followed by 19.
Two independent workers share read-only width rules. Each owns one pane and
borrows commands for up to 16 frames at a time. The collector combines updates
by frame and ascending pane ID, retaining the original stacking order for
composition. Reversing submission leaves output unchanged.

### Cell and decoder records

For isolated probes, `1 col row`, `2 scalar style` and `3 count` edit two-row
buffers with widths 4 and 8. Each edit emits a snapshot. `4 cut bytes...`
decodes the byte list split at the specified byte boundary. These diagnostics
are grouped before scenes, first by row width and then by decoder record.

## Trace

Each cell is a decimal unsigned 64-bit word. Bits 0–20 hold the base, 21–41
the mark, 42 the wide head flag, 43 the continuation flag, 44–47 zero,
48–55 the style and 56–63 the owner. Empty pane cells still have an owner.
Zero denotes uncovered background.

| Record | Meaning |
| --- | --- |
| `F`, `R row start end words...`, `.` | Start, zero or more maximal changed ranges and commit. Words are always left to right. |
| `G words...` | Full row-major grid. |
| `K frame id col row` | Cursor update at a paired frame, numbered from 1. |
| `C col row words...`, `H count words...` | Live rows and retained rows from oldest to newest. |
| `D events...` | Scalars as decimal or CR, LF, TAB. An optional `!offset` marks the invalid lead byte. |
| `E id offset` | Invalid pane input, byte offset from the start of the record or stream. |
| `M index word ...` | Row-major changes within candidate intervals. |
| `W calls status bytes...` | Number of short writes including a failing call, then `ok` or `!offset` and accepted decimal bytes. |
| `T ns` | Timed interval. |
| `ERROR line field reason` | Invalid command or trace. Line and field are one-based, with zero for an unavailable location. |

The in-memory writer accepts at most `limit` bytes (1–7) per call, stopping
exactly at `stop` accepted bytes. A further attempt fails there. Only run
lines pass through it. Use a large stop value for success. A failed prefix
never becomes part of the committed frame.

The replay entry accepts a dimension line followed by frame records and
optional K, E, W and G records. Each completed frame emits a full G record.
A supplied G must match the committed state. The reader checks order, range
bounds, maximality, unchanged words and separated pairs. It cannot infer
an omitted change without another reference. Run it on a trace as follows.

```sh
{ head -n 1 "$P/fixtures/runs.log"
  "$VALVALIA_COMPILER" run "$P/main.vva" --engine "$engine" --grant input --grant out < "$P/fixtures/runs.log"
} > target/panegrid.trace
"$VALVALIA_COMPILER" run "$P/main.vva" --entry replay --engine "$engine" --grant input --grant out < target/panegrid.trace
```

## Bounds and checks

Input is limited to 1 MiB, 8,192 commands, 4,099 fields per command and
decimal operands up to 1,000,000,000. Dimensions are 1–80 by 1–24, with
up to 32 live pane IDs drawn from 1–255. Each ring holds 0–256 lines.
A scroll count is at most 256. Biased origins and global clip sizes extend
to 160 by 48. Local crops extend to 80 by 24. Clips can be empty. Styles
are 0–255. Playback accepts full u64 cell words and at most 16 MiB of
expanded dumps. Normal replay accumulates text in memory, so large numbers
of full or history dumps can reach the engine heap limit.

```sh
for engine in interpreter native; do
    nice -n 19 ionice -c 3 python3 -B "$P/check.py" "$engine" --through 13
    nice -n 19 ionice -c 3 python3 -B "$P/mutation.py" "$engine"
    nice -n 19 ionice -c 3 python3 -B "$P/roundtrip.py" "$engine"
done
nice -n 19 ionice -c 3 python3 -B "$P/observe.py"
```

[check.py](check.py) accepts cumulative stages 1–13. To run the final
interpreter check in smaller jobs, select each part separately. Each invocation
reports only the selected part.

```sh
for part in fixtures sparse scroll move loans paired; do
    nice -n 19 ionice -c 3 python3 -B "$P/check.py" interpreter --through 13 --part "$part" || exit 1
done
```

The harness writes the Rust
answer and actual bytes under `target/panegrid`. [Rust](reference.rs) scans
every cell. [Python](replay.py) applies runs to a blank canvas and reconstructs
ASCII frame fixtures from pane edits. The timing paths each present 120 frames
on an 80 by 24 grid. [Ownership pairs](fixtures/loans/) use shared source
forms. [mutation.py](mutation.py) checks a scratch copy that ignores style.
[roundtrip.py](roundtrip.py) exercises the separate trace consumer.
[observe.py](observe.py) samples Linux tasks on a compiled two-worker replay.
Sampling can miss a short-lived sibling.
