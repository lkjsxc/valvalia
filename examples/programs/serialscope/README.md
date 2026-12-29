# Serial Scope

Find the first bad echo in an invented, saved two-wire capture. The analyzer
reads standard input and writes plain text to standard output. It never opens a
device. The [review example](fixtures/review.txt) sends byte 0 and gets byte 1
back three ticks later. Bit 1 on the send wire has samples low, high, low.
Tick 5 lies between thresholds, so run 1 still determines its value. All three
return samples are high. The parity votes agree, which makes the returned byte
fail its parity check.

From the repository root set `VALVALIA_COMPILER` to the absolute path of a
valvalia binary with its matching `library/` beside it. Run the example with

```sh
s=examples/programs/serialscope
"$VALVALIA_COMPILER" run "$s/main.vva" --no-store \
  --library-dir "${VALVALIA_COMPILER%/*}/library" --engine interpreter \
  --grant input --grant out < "$s/fixtures/review.txt"
```

The ordinary entry needs input and output grants. With no thread grant,
paired calls run in order. The measurement entry also needs a clock.
For the checks use Linux with Python 3.10 or newer and a recent Rust compiler
on PATH. Run one engine at a time.

```sh
mkdir -p target
rustc --edition=2021 -O "$s/model.rs" -o target/serial-model
target/serial-model < "$s/fixtures/review.txt"
python3 -B "$s/check.py" interpreter --through 13
python3 -B "$s/check.py" native --through 13
python3 -B "$s/mutant.py" interpreter
python3 -B "$s/mutant.py" native
```

The checks are cumulative through any stage from 1 to 13. The Python oracle
sweeps threshold changes and intersects voting windows with high intervals.
Rust scans individual ticks. Both compare complete text with the analyzer.
The check writes inputs and expected results under `target/serialscope/`.
The byte matrix includes 256 values, both parity outcomes, both stop levels
and a clean delayed reply for every combination.

The [center test](fixtures/center.txt) changes only tick 6 in the first row.
The correct result is zero with both error flags clear in both rows. The test
replaces majority with the center sample in a scratch copy. It requires the
first row to change to byte 1 with a parity error and the second to stay clean.

## Format

Write one request per UTF-8 line and separate tokens by ASCII whitespace.
Each ordinary request has one capture. The two pipes are required. Either
wire may be empty.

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

Output begins each request with `@N`, numbered from 1. A parse error gives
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
  error and stop error. A high start vote rejects the trial. Parity counts
  data and bit 9. Bit 10 must be high. A short trial gives wire, trial,
  start, exclusive end, next bit, data bits known, value, partial count
  and mask. Missing high data bits contribute zero.
* `echo` pairs complete frames by one-based ordinal, including bad frames.
  Each side gives byte, parity error and stop error. Then come signed start
  delay (return minus send), changed, early and late. Equality with the
  delay limit passes. Missing and extra rows name ordinal and surviving
  frame fields after both wires end.
* `sample/WIRE/TICK` gives the tick, covering run, first tick, exclusive
  end, level and bit. The forcing run has the same interval and level
  fields. A held level before the first forced value prints `initial`.
  An absent tick prints `no sample`.
* `review/first` locates the first changed, early, late, missing, extra
  or erroneous complete frame. `clean N` counts clean pairs and ignores
  incomplete trials and false starts. `review/N` selects an ordinal
  explicitly. For a pair, each `inspect` row gives bit number and four
  flags for different decisions, a split vote, parity or stop failure,
  and a timing violation at the start. The sample evidence on both wires
  follows. For a missing or extra frame the surviving side gives every
  vote. An absent ordinal prints `no frame`.
* `proof/WIRE/TRIAL/BIT` locates the covering run and last forcing run for
  each sample, then checks both wires with the opposite parity. It gives
  the first changed parity flag per wire, or none. For example, try
  `proof/1/1/1 300 700 3 | 5 100 1 500 1 900 33 100 4 900 |`.
  Tick 5 holds low from run 1, tick 6 is high and tick 7 is low.
* `ticks` and `jump` print the complete vote, trial, wire end and echo
  traces. Each end includes tick, level, source, trials, active and ended.
  The final row counts visited ticks on each wire. Jumping visits the
  first tick of every run and every scheduled sample, counting overlaps
  once. The ordinary decoding path uses jumping. Acceptance checks replay
  individual ticks over the proposed ranges.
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

## Scoped workers

The [team examples](fixtures/team.txt) cover two and four slots. Run them
in either engine with a grant of 1, 2 or 4.

```sh
"$VALVALIA_COMPILER" run "$s/main.vva" --no-store \
  --library-dir "${VALVALIA_COMPILER%/*}/library" --engine native \
  --grant input --grant out --grant threads=4 < "$s/fixtures/team.txt"
target/serial-model < "$s/fixtures/team.txt"
```

Replace COMMAND with `team/SLOTS/ORDER/SEND/RETURN`. Each capture has its own
thresholds, delay, preset and two exclusive cuts. Append a second capture
on the same line with `; pair/SEND/RETURN LOW HIGH DELAY [PRESET] | ... | ...`.
ORDER is `forward` or `reverse` and selects inspection order after all joins.
Each capture log begins with `capture N` in input order. Team input errors
use `error team` followed by `header`, `group`, a capture number with `cut`,
or a capture number with the usual section, field and reason.

| SLOTS | Captures | Assignment |
| --- | --- | --- |
| serial | 1 or 2 | Reference with no parallel calls |
| 1 | 1 | Both wires in a single slot |
| 2 | 1 | Send worker and local return via `std::task::spawn` |
| 3 | 2 | First two wires separately, second pair together |
| 4 | 2 | One wire per slot |

The two-slot path joins the worker answer once. One, three and four slots
use `std::slice::par_for_each`. Slots have stable positions across rounds.
Each job gets an owned batch of clipped runs with original IDs and a saved
decoder. Both jobs may read the original capture. Only the owner does I/O.

After the initial cuts, deliver up to one tick in each of two rounds,
drain both wires, submit an empty batch and finally send empty end markers.
For a cut at 2 in the first example, ticks 1, 2 and 3 of the start vote
arrive in three separate calls. A round without a byte can still hold one
or two samples. Discarding that state would lose a valid frame.

The owner checks the capture, wire, preset, round, offsets, end markers,
returned events and proposed state before committing any reply in the group.
An independent pass over the original runs checks sample masks and counts
the union of clipped run starts and scheduled samples. The refusal log
includes a forged visit count as well as the retry errors. Each failure
leaves accepted decoder and pairing state intact.

Rust uses scoped workers and recomputes prefixes from tick zero. Stage 13
checks the two parallel call sites in freshly emitted IR. It runs identical
inputs and compares every vote, flag, state and refusal with the serial
answers under each explicit grant. Native runs also sample the child
process's Linux thread count during 96 repetitions per grant and slot count.
A sample can span starts and exits. An observed peak does not establish
a bound on simultaneous work.

The library used here has no phase, pool or stream API. A phase could
collect tagged votes, completed trials and proposed states by producer
in input order, preserving local send order. A pool would keep each
decoder, partial mask and pending events by slot. Rejecting a superseded
reply would leave worker changes in place, so keep proposals separate
until acceptance and shut down the pool once. In a stream, an empty
live batch must still produce a message because `None` retires a producer.
Only the analyzer can check that a reported majority matches the three
original levels under these thresholds.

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
On the compiler at `68b1964e6`, combining the two bounds with `&&` in
`Invariant::holds` gives E_CONTRACT. The sealed predicate checks order.
Both `Self::Even(4)` in the associated constant and `0..=MAX_SAMPLE` in
a pattern give E_UNSUPPORTED. The preset names `Preset::Even(4)` and
the level check uses an ordinary comparison with `MAX_SAMPLE`.
