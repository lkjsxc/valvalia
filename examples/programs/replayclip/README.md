# Replay Clip

Save overlapping gray8 clips from a synthetic capture script. A slow
export can keep reading after the live window has wrapped. The recorder
does no screen capture. It writes the export to standard output.

Run from the repository root with VALVALIA_COMPILER set to a valvalia binary
with its library beside it. The checks use Python 3.10 or newer, rustc
and Linux procfs for native thread sampling. The comparison was run with
Rust 1.97 and the main-5f793c0e2 valvalia binary.

```sh
P=examples/programs/replayclip
"$VALVALIA_COMPILER" run "$P/main.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine native --grant input --grant out --grant threads=1 < "$P/fixtures/01-capture.in"
python3 -B "$P/check.py" interpreter --through 13
python3 -B "$P/check.py" native --through 13
rustc --edition=2021 -O "$P/witness.rs" -o target/replay-rust
target/replay-rust < "$P/fixtures/01-capture.in"
```

Use `--through N` for cumulative stages 1–13. Each invocation checks one
engine against written fixtures, a Rust comparison and, for generated
captures, a full-history Python model. The harness reassembles streams, discards
cancelled clips, then writes and reads completed gray8 files under `target/`. It runs all 64 two-slot schedules of three
steps from stage 7 onward.

## Capture and export

Each ASCII capture begins with `video WIDTH HEIGHT FPS WINDOW` and closes with
`end`. Use LF and one space per separator. Width and height are each 1–64,
rate 1–240 frames per second, window 1–32. Supply a complete frame per line
as two hex digits per row-major gray8 pixel. `get ID` prints the numbered frame.
Accepted IDs run from 0 to 4095. Errors report one-based line and column
then a reason. The whole script is limited to 131072 bytes. Size and input
failures use line zero. Only the owner reads stdin and writes stdout.
A bad line prints `error LINE COLUMN REASON`. Invalid frames consume no
ID and never advance a countdown. Missing `end` is an error on the next
line. The bounded script is read into memory before processing commands.

Only the latest WINDOW frames are queryable. Both `live` and `flat` print
that window oldest first. The former walks the deque across any wrap.
The latter passes a contiguous snapshot of IDs to one slice reader.
The Rust witness uses `as_slices` and `make_contiguous` directly. The pinned
valvalia library refused both methods, so the two valvalia paths use
iteration and a contiguous ID snapshot. Mutable pair iteration over the
pending countdown deque works directly.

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

## Streaming and cancellation

Use `stream` before saves for stepped delivery. `step MASK` accepts decimal
0–15 with bit zero for slot zero. A ready slot with permission sends one
packet or, on the first permission after its last row, a finish record.
`begin` carries the same fields as clip plus zero-based slot and generation.
Packets are followed by tagged decoded rows. Each step prints held IDs.
`finish NAME COUNT` closes an export. End grants all slots until done.

`cancel NAME` releases unsent rows of a pending or exporting save. Discard
all rows for that name on `cancelled NAME SENT`. Slot generations advance
on each accepted save. `inject SLOT GENERATION NAME ID raw|xor HEX` checks
a delayed or duplicate packet against the current cursor. Even a matching
unsolicited packet lacks a request and is rejected without consuming a row.

`race MASK NAME` runs a step, joins four workers, then cancels NAME before
ordered delivery. `discard STEP SLOT NAME BYTES` accounts for an undelivered
packet. In streaming mode trace also prints `joined STEP 4`. Each step
has its own number starting at one. Every worker receives its step, slot,
generation, clip name and next frame number. The owner compares all five
before delivery. A wait keeps encoder state and releases nothing.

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

## Worker assignment

After `stream` and before the first frame or step, choose `workers serial`
(the default), `workers forward` or `workers reverse`. The latter two
run `std::slice::par_for_each` over a persistent vector of four worker
states. A reversed assignment maps logical slot zero to vector index three.
Masks and delivery always use logical slot order. A worker may run on
different Linux threads in successive steps. Rust uses scoped threads for
both parallel assignments and joins before applying any replies.

Each worker borrows its input for the duration of one call. Two exporters
can read the same frame. A packet owns its payload and stays in that
worker's slot until every call has joined. The owner collects the replies
and can cancel a clip before delivering them. It alone writes output and
decrements frame claims. A pause, a pending countdown and an unused slot
all return a waiting reply. Interpreting a wait as stream end would lose
the next packet or prevent a later save from starting. A permitted
completion retires a finished clip. Cancellation retires it explicitly.

Use `ledger` before the first frame or step in stream mode to check ownership
and print `release NAME ID REMAINING` for each claim removed. Name zero is
the live window. The owner checks the per-ID counts against outstanding
ranges, compares borrowed inputs with joined payloads before cancellation,
and checks encoder and decoder histories after delivery. In
[the example](fixtures/13-rounds.in) clip 1 releases frame 1 while clip 2
is paused. Only the cancellation of clip 2 releases the last claim.
Clip 4 then reuses that slot with a fresh generation.

```sh
sed 's/workers serial/workers reverse/' "$P/fixtures/13-rounds.in" |
  "$VALVALIA_COMPILER" run "$P/main.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine native --grant input --grant out --grant threads=4
```

Stage 13 checks for paired calls in fresh valvalia IR and compares
packets, decoded rows, releases and shutdown with the serial results at
grants of 1, 2 and 4 on each engine. It samples `Threads` in the built
recorder's `/proc/PID/status` while processing 96 captures. A grant is a
maximum. The [observed counts](measurements.md#worker-samples)
cannot establish simultaneous execution of any particular two worker calls.

A future `phase` could collect the owned replies after the join. A `Pool`
could carry the states, issue step versions and enforce shutdown. The
program still owns permissions, slot generations, frame and clip identity,
ordering, cancellation, release accounting and the final drain. Neither
API is available on the tested pin. This program uses no `std::task`.

## Storage experiment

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

## Compiler controls

The mutation check runs the same three-frame save twice. A scratch encoder
that freezes its history after the first frame must produce final packet
`14` instead of `0a` and decoded pixel `00` instead of `1e`. Any other
difference, trap or refusal fails the check.

```sh
python3 -B "$P/check.py" interpreter --through 13 --mutation
python3 -B "$P/check.py" native --through 13 --mutation
```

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
