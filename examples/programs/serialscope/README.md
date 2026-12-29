# Serial Scope

Read a saved two-wire capture on standard input. The examples use invented
levels only. No device access, files, network, environment or argument grant
is involved. The first line of [center.txt](fixtures/center.txt) has one
wrong sample at tick 6. The byte is still zero. Its first data bit voted low
at ticks 5, 6 and 7. Change the command to `votes` to see mask 2.

From the repository root with a valvalia binary beside its matching library
and Rust on PATH, run

```sh
s=examples/programs/serialscope
"$VALVALIA_COMPILER" run "$s/main.vva" --no-store \
  --library-dir "${VALVALIA_COMPILER%/*}/library" --engine interpreter \
  --grant input --grant out < "$s/fixtures/center.txt"
python3 -B "$s/check.py" interpreter --through 12
python3 -B "$s/check.py" native --through 12
python3 -B "$s/mutant.py" interpreter
python3 -B "$s/mutant.py" native
rustc --edition=2021 -O "$s/model.rs" -o target/serial-model
target/serial-model < "$s/fixtures/center.txt"
```

## Format

One capture per UTF-8 line. Separate tokens by ASCII whitespace. The two
pipes are required. Either wire may be empty.

```text
COMMAND LOW HIGH DELAY [PRESET] | LENGTH LEVEL ... | LENGTH LEVEL ...
```

Use unsigned decimal integers up to 99999. Levels and thresholds are
0 through 1023 with LOW < HIGH. The delay limit is 0 through 32768 ticks.
Choose E4 (default), O4, E8 or O8 for even or odd parity at four or eight
ticks per bit. The send wire is 1, return wire 2. Each starts at tick zero.
Positive lengths give half-open intervals. Each wire has at most 128 runs
and 32768 ticks. A falling edge consumes at least one low run and needs
another high run to rearm, so there are at most 64 trials per wire,
704 completed votes and 64 frames. Sample times fit within 32768 + 88.
The file limit is 524288 bytes, 2048 rows, 8192 bytes per line and 16 MiB
of result rows plus a terminal error if the output limit is reached.

Output begins each capture with `@N`, numbered from 1. A parse error gives
`error SECTION FIELD REASON` with header section 0, then wires 1 and 2.
Fields start at 1. Field 0 denotes the whole section or line. Size, input
and encoding errors end processing. Boolean values print as true or false.

* `runs` gives low, high, allowed delay, width, odd, send end and return end.
  Each run gives wire, one-based run number, first tick, end and level.
* `levels` gives wire, run, tick, high and most recent forcing run. At or
  below LOW sets low, at or above HIGH sets high. In between, retain both
  bit and source. Initial high has source zero. Every fall is listed.
* `votes` gives wire, one-based trial, bit, three tick numbers, mask and
  majority high. The earliest sample is the low bit of the mask. The center
  for bit k is start + k × width + width / 2. A vote needs all three ticks.
* `data` reports false starts and bytes once all eight low-bit-first data
  bits have arrived. Each row gives wire, trial, start and decision tick.
  A data row adds the byte. Ignore falls through the last deciding tick.
* `frames` gives the same prefix at the stop decision and adds byte, parity
  error and stop error. A high vote rejects a start. Parity counts data
  and bit 9. Bit 10 must be high. At end a short trial gives wire, trial,
  start, exclusive end, next bit, data bits known, value, partial count
  and mask. Missing high data bits contribute zero.

The Python oracle sweeps threshold crossings and intersects each voting
window with high intervals. Rust scans ticks. Both compare complete text
with the analyzer. The center test changes one expression in a scratch
copy and requires exactly byte 1 and a parity error for the first row,
with the unflipped second row unchanged.
* `echo` pairs complete frames by one-based ordinal, including bad frames.
  Each side gives byte, parity error and stop error. Then come signed start
  delay (return minus send), changed, early and late. Equality with the
  delay limit passes. Missing and extra rows name ordinal and surviving
  frame fields after both wires end.
* `proof/WIRE/TRIAL/BIT` locates the covering run and last forcing run for
  each sample, then checks both wires with the opposite parity. It gives
  the first changed parity flag per wire, or none. For example, try
  `proof/1/1/1 300 700 3 | 5 100 1 500 1 900 33 100 4 900 |`.
  Tick 5 holds low from run 1, tick 6 is high and tick 7 is low.
* `ticks` and `jump` print the complete vote, trial, wire end and echo
  traces. Each end includes tick, level, source, trials, active and ended.
  The final row counts visited ticks on each wire. Jumping visits the
  first tick of every run and every scheduled sample, counting overlaps
  once. All other commands use jumping unless explicitly measuring ticks.
* `cut/SEND/RETURN` splits each wire at an independent exclusive tick.
  Round 2 drains remaining send data. Round 3 is empty. Round 4 ends send
  and drains return. Round 5 ends return. Each round shows paired and
  pending counts and each wire's tick, high, source, trial count, decided
  count and end flag. A live state adds start, bit, known bits, value,
  partial count and mask. Run IDs survive cuts. The final trace should
  match `jump` except for visit counts.
* `retry/SEND/RETURN` exercises the acceptance protocol. After the cuts,
  drain send, drain return, submit an empty batch and then submit two
  empty ends. Reject a duplicate after each nonterminal round and data
  after end. Before draining return, test wrong offset, capture, wire,
  preset, range and payload. Each refusal lists the still-expected round,
  accepted ticks and trial counts per wire, paired and pending counts.
  Validate the two proposals against tick stepping on the saved input
  before accepting either. The final trace includes each pair once.
* `count-ticks` and `count-jump` prefix those traces with visits, original
  run entries (including the first), completed votes, peak and final
  unmatched counts, and complete return bytes. Peak samples send then
  return. The final count includes missing and extra bytes.

## Measurements

Stage 11 generates a separate batch at `target/serialscope/measure.txt`.
For either engine, run the following after the check.

```sh
"$VALVALIA_COMPILER" run "$s/main.vva" --no-store \
  --library-dir "${VALVALIA_COMPILER%/*}/library" --engine native \
  --entry measure --grant input --grant out --grant clock \
  < target/serialscope/measure.txt
target/serial-model --measure < target/serialscope/measure.txt
```

The clock covers the two scans and frame pairing. It excludes compilation,
input parsing, rendering and I/O. Counters and full traces must match the
interval oracle before timings print. Five passes rotate the first case.
The idle and held cases have 2048 ticks on each wire. The adjacent case
has four bytes each way. Short glitches exercise rejected starts.
Rust uses its tick scanner as the reference and schedules only samples
and run boundaries for the jump timing. Optimizers can collapse pure
loops, especially Rust's idle path. Visit counts describe the algorithm.
These short observations include clock overhead and host scheduling noise.

## Compiler controls

Stage 12 writes six pairs of small programs under `target/serialscope/mistakes`.
Each working twin must return 42. The valvalia check pins the first diagnostic
and its source location. Rust also runs the positive twins.

| Mistake | valvalia | Rust |
| --- | --- | --- |
| Forge thresholds outside the module | E_SEAL with public fields | E0451 with private fields |
| Return a sample of a local capture | E_BORROW | E0515 |
| Clear the run list before reading the sample | E_BORROW | E0502 |
| Consume a frame batch twice | E_MOVE | E0382 |
| Lend one decoder exclusively to both jobs | E_BORROW | E0499 |
| Leave a scoped answer unjoined | E_OBLIGATION | Scope completes, returns 42 |

Rust has no direct equivalent to the sealed representation rule or the
linear join right. The comparison uses private Rust fields and scoped
Rust threads. The actual threshold constructor checks order and range.
The invariant language in this compiler supports a single comparison, so
the sealed predicate checks order. The associated default uses the named
enum constructor. Level validation uses an ordinary numeric comparison.
