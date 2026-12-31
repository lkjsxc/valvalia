# Clocksplice

Each ASCII input line is one synthetic field recording. Separate records with
`;` and fields with ASCII whitespace. Interleave devices in acquisition order.

- `M device sample tick` records a shared clap at a known reference tick.
- `E device sample` records an event to place on the reference clock.

Numbers are decimal integers. Devices range from 0 to 31, sample counters
from 0 to 2^63 − 1 and ticks from −4 × 10^18 to 4 × 10^18 inclusive. A trace
has 1 to 1,024 records and at most 65,536 bytes excluding LF. A final LF is
optional. Empty input has no traces.

Any fall in a device's counter starts its next epoch, even on an event.
Within an epoch, identical markers collapse and different ticks at one
counter reject the trace. Distinct markers on the same device must advance
the reference clock strictly, including across resets.

Each consecutive pair of distinct markers in one epoch defines a segment.
For endpoints `(a,A)` and `(b,B)`, evaluate `A + (x-a)(B-A)/(b-a)` at sample
`x`. Round once to the nearest tick, breaking ties toward the later tick.
For example, −1.5 becomes −1. Products too large for u64 use binary long
division with a reduced remainder. The tick difference fits i64.

## Records

A successful trace emits `ok reset_count event_count` followed by one row per
event in the form `device ordinal epoch sample tick segment`. Ordinals count
only events across the whole trace, starting at zero. Epochs start at zero
per device. Segments start at one per epoch. At a shared endpoint use the
earlier segment. A lone anchor covers only its exact sample, with segment zero.

Rows sort by rounded tick, device and ordinal. Unmapped rows follow in
device and ordinal order. They end in `- before`, `- after` or `- unanchored`
according to coverage in that epoch. No segment crosses a reset.

A refused trace emits only `error` and one reason. Length and Encoding
checks precede record processing. Count, Syntax, Range (including invalid
integers), Conflict and Clock apply in record order. The batch continues
after each refusal and exits with status 2 if any trace failed, 0 on success
or 1 on an input read failure.

## Differential check

From the repository root, set `VALVALIA_COMPILER` to the absolute path of
a verified compiler with its matching `library` beside it. Use Python 3.10+
and Rust 2021 with `rustc` on PATH. Run the following steps separately.
The build driver uses `--no-store` and grants only input, output and status.
It records compiler, library, source, command and artifact hashes in
`target/clocksplice`. A changed input invalidates the affected receipt.

```sh
set -e
d=examples/programs/clocksplice
python3 -B "$d/build.py" check
python3 -B "$d/build.py" rust
python3 -B "$d/build.py" ir
python3 -B "$d/build.py" native
python3 -B "$d/check.py" --ledger replay --interrupt-after 3 || test "$?" = 75
python3 -B "$d/check.py" --ledger replay --resume --time
```

Choose a new ledger name for each fresh comparison. Omit `--interrupt-after`
and `--resume` for one uninterrupted run. The interruption exits 75 after
atomically saving the field fixture, limits and first 16 seed pairs. The
resumed process requires the same builds, driver and ordered input bytes,
rejects duplicate or out-of-order ranges and rechecks saved answers with
Rust. A partial ledger provides credit only for its verified prefix. Ledgers
are private local receipts, assuming a trusted writer and stable checkout.

The original population consists of 7 field and 23 boundary traces with
hand-computed answers, plus seeds 3238789120 through 3238789343 and copies
shifted by 1,000,000,007 ticks. Check all 478 traces in bounded batches.
Each child has an empty private working directory and a 600 second timeout,
adjustable with `CLOCKSPLICE_TIMEOUT` in seconds. Compare ordered stdout,
stderr and exit status without normalization and reject any file creation.
Controls alter the expected tick and substitute a different executable.

`--time` rotates all three routes over the first 16 unshifted traces for
five runs. Execution time includes startup, input and output, and interpreter
loading and checking of serialized IR. Build timings are separate.
