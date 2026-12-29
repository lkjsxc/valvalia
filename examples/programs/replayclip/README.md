# Replay Clip

Run from the repository root with VALVALIA_COMPILER set to a valvalia binary
with its library beside it. Rust and Python 3 are required for the comparison.

```sh
P=examples/programs/replayclip
"$VALVALIA_COMPILER" run "$P/main.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine native --grant input --grant out < "$P/fixtures/01-capture.in"
python3 -B "$P/check.py" interpreter --through 12
python3 -B "$P/check.py" native --through 12
rustc --edition=2021 -O "$P/witness.rs" -o target/replay-rust
target/replay-rust < "$P/fixtures/01-capture.in"
```

Each ASCII capture begins with `video WIDTH HEIGHT FPS WINDOW` and closes with
`end`. Use LF and one space per separator. Width and height are each 1–64,
rate 1–240 frames per second, window 1–32. Supply a complete frame per line
as two hex digits per row-major gray8 pixel. `get ID` prints the numbered frame.
Accepted IDs run from 0 to 4095. Errors report one-based line and column
then a reason. The whole script is limited to 131072 bytes. Size and input
failures use line zero. Only the owner reads stdin and writes stdout.

Only the latest WINDOW frames are queryable. Both `live` and `flat` print
that window oldest first. The former walks the deque across any wrap.
The latter passes a contiguous snapshot of IDs to one slice reader.
The Rust witness uses as_slices and make_contiguous directly.

`save NAME P` takes the last P accepted frames, or as many as are available.
At least one is required. Names are decimal integers 1–4095, fresh per capture.
P ranges from 1 to WINDOW. Output starts with
`clip NAME FIRST LAST WIDTH HEIGHT FPS COUNT TRUNCATED` followed by COUNT
hex rows, one complete gray8 frame each. FIRST and LAST are inclusive.

An optional Q after P requests 0–32 future accepted frames. Q defaults
to zero. Saves becoming ready together export in trigger order. An explicit
`end` exports short intervals with TRUNCATED set to 1.

There are four active slots. A fifth request fails without consuming its name.
`held` lists stored IDs in order, including evicted frames still needed by a
save. Each frame has at most five claims. At most WINDOW + 4 × (WINDOW + 32)
frame payloads can be live, at most 288 × 4096 bytes. Eviction precedes insertion.

`trace` puts a packet line before each raw export row. Packet format is
`packet NAME ID raw|xor HEX`. The first packet holds the whole frame.
Each delta is the bytewise XOR with the previous raw frame of that clip.
For a separate decoder, `audit NAME FIRST` resets the cursor and the same
packet lines as input yield `row NAME ID HEX` or a located error.

Use `stream` before saves for stepped delivery. `step MASK` accepts decimal
0–15 with bit zero for slot zero. A ready slot with permission sends one
packet or, on the first permission after its last row, a finish record.
`begin` carries the same fields as clip plus zero-based slot and generation.
Packets are followed by tagged decoded rows. Each step prints held IDs.
`finish NAME COUNT` closes an export. End grants all slots until done.

```sh
python3 -B "$P/check.py" interpreter --through 7 --mutation
python3 -B "$P/check.py" native --through 7 --mutation
```

`cancel NAME` releases unsent rows of a pending or exporting save. Discard
all rows for that name on `cancelled NAME SENT`. Slot generations advance
on each accepted save. `inject SLOT GENERATION NAME ID raw|xor HEX` checks
a delayed or duplicate packet against the current cursor. Even a matching
unsolicited packet lacks a request and is rejected without consuming a row.

`race MASK NAME` runs a step, joins four workers, then cancels NAME before
ordered delivery. `discard STEP SLOT NAME BYTES` accounts for an undelivered
packet. In streaming mode trace also prints `joined STEP 4`. Request IDs
start at one. A wait keeps encoder state and releases nothing.

At end the owner closes the live window and drains the remaining intervals.
After `stream` and before the first frame, `stats` requests three final rows.

- `peak STORE HISTORIES PACKETS` gives separate byte peaks for raw retention,
  encoder and decoder histories together, and all joined packets.
- `traffic SAVE_COPIES CODEC_COPIES` counts payload bytes copied for retention
  and for coding, including discarded replies. Both the payload and the next
  encoder base copy one frame. The decoder takes ownership of packet storage.
- `shutdown STEPS DRAIN ACCEPTED DISCARDED COMPLETED CANCELLED` gives total steps,
  the subset during drain, packet counts, and counts of retired saves.

These count logical payload at ownership boundaries. They exclude allocation
slack, transient expressions, text, bookkeeping and the independent audit reader.

### Storage experiment

Before the first frame in stream mode, `layout shared` selects the default
frame store. `layout copy` keeps a private pixel queue per save. For that
layout, the store keeps metadata for outstanding IDs but releases evicted
original pixels. Rust uses private queues for the ordinary witness and an
explicit shared layout uses Arc handles. Its counters model the selected
valvalia layout. Python retains every accepted frame and slices the capture
at each trigger. It independently derives deltas, counts, remaining ID sets
and raw exports, including every three-step permission schedule for two slots.

```sh
python3 -B "$P/benchmark.py" interpreter
python3 -B "$P/benchmark.py" native
python3 -B "$P/benchmark.py" rust
python3 -B "$P/benchmark.py" interpreter --hex
python3 -B "$P/benchmark.py" native --hex
```

Each script has 64 frames of 16 × 12 pixels, W=8, four saves of eight past
and four future frames, and eight steps withholding slot zero after frame
59. The overlap run triggers all four after frame 7. The disjoint run uses
7, 23, 39 and 55. The recorder drains at end. The benchmark times whole
processes with checked output, three samples per case. It runs fresh IR in
the interpreter and prebuilt executables for native and Rust. Build time
is excluded. Interpreter time includes loading and checking the IR.
`--hex` compares two output loops on 96 rows of 192 bytes.

[Measured timings and payload counts](measurements.md) cover both layouts.

### Compiler controls

Stage 12 compiles the six pairs under [controls](controls/) and runs each
passing twin. It checks the diagnostic, source location and relevant cause
for the refused form. Rust compiles the same first four files. The shared
writer case uses scoped Rust threads to reproduce the overlap. Rust has no
corresponding output grant rule.

| Mistake | valvalia | Rust |
| --- | --- | --- |
| Evict while holding a deque reference | E_BORROW | E0502 |
| Return a slice of a local frame | E_BORROW | E0515 |
| Overwrite borrowed history | E_BORROW | E0502 |
| Read packet bytes after delivery | E_MOVE | E0382 |
| Give two workers one writable history | E_BORROW | E0499 |
| Send the owner's output grant into a parallel call | E_AUTHORITY | — |
