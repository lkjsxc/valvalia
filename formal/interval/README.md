# Interval proof terms for straight-line u64 functions

[check.vva](check.vva) is an optional valvalia program. It decides whether
the proposed intervals cover all values the function can produce under the
given input bounds. The production compiler never consults its answers.

## Reproduce

From the repository root on x86-64 Linux, use Python 3.10+, the compiler
from this revision and [Lean 4.19.0](../README.md#reproduce-on-linux-x86-64).

```sh
VALVALIA_INTERVAL_JOBS=4 python3 formal/interval/replay.py
```

[replay.py](replay.py) defaults to two workers, `target/valvalia` and
`lean`. Set `VALVALIA_COMPILER` and `LEAN` to override the executables.
The recorded run used the first compiler built from the stored seed on
`a906e6b7` with the bootstrap inline limit of 64 and no store. Its SHA-256 was
`d95ec0943e7d0940a9d4b457be058c6fce2535ff1576f89fb905864184100051`.
This experiment makes no bootstrap or release qualification claim.

## What was available

The screen at `a906e6b7` selected tracked `.vva` files containing an
explicit `-> u64` spelling with optional whitespace. It asked the compiler
to emit checked IR with each selected file as an independent root.

| Directory | Files | Candidates | Emitted roots | Plain u64 result instances | Eligible | Arithmetic sites |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| tests | 4,538 | 77 | 41 | 87 | 4 | 0 |
| examples | 86 | 2 | 2 | 2 | 0 | 0 |

The 36 unsuccessful test roots include rejection tests and files that need
another root. The four eligible instances include three specializations of
`base` in [constant_parameter](../../tests/conformance/trait_resolution/constant_parameter.vva)
and [constant_parameter_receivers](../../tests/conformance/trait_resolution/constant_parameter_receivers.vva)
and the identity [profile_value](../../tests/fixtures/profile.vva).
The screen misses implicit or aliased returns in other roots and excludes
library bodies, handwritten IR and other file sets.

**A non-u64 parameter excluded 54 of the 85 remaining instances.** Counting
only the first exclusion in order gives 54 with other parameter types,
24 with other local types, one with contract rows, four with shifts and two
with calls. These counts do not predict admissions after relaxing one rule.

Both example instances are `word(bytes: &[u8], at: usize)` in
[history](../../examples/history/history_store.vva) and
[journal](../../examples/journal/journal_store.vva). They also need a loop,
indexed loads, casts, shifts and bitwise OR. A focused next experiment
within all-u64 bodies could test shift counts and OR on the
[four rotation functions](../../tests/conformance/pass/native_u32_selection.vva).
In particular, `reference64` needs a count in 1 through 63 for both the
count and `64 - count` to be valid shifts. A separate manual check used
the same single-callee IR driver with `value = 1`. On both engines, counts
1 and 63 returned 9223372036854775808 and 2. Counts 0 and 64 trapped with
R0001 at lines 74 and 73 respectively. These probes are outside the proof.

## Experiment

A term is one `bound LO HI` line per local in slot order followed by one
canonical `fn` through `endfn` block. The first bounds are the precondition.
All endpoints are inclusive decimal u64 values. For example, save the
following as `target/term.txt`.

```text
bound 0 18446744073709551614
bound 0 18446744073709551614
bound 1 1
bound 1 18446744073709551615
fn "increment" 1 7
local "x" 7 let
local "$" 7 let
local "$" 7 let
local "$" 7 let
@1:31 read 1 copy 0
@1:35 int 2 1
@1:31 binary 3 "+" 1 2
@1:1 drop 0
@1:1 return 3
endfn
```

```sh
target/valvalia run formal/interval/check.vva --no-store --grant input --grant output <target/term.txt
```

Expect `1`. Lower the last upper bound by one to see `0`. Separate terms with
a blank line. The program expects UTF-8 and ordinary successful stream I/O.
Supply only bodies from checked IR with u64 at type index 7. Local definitions
must initialize consecutive fresh slots. The checker tracks live slots,
consumes moves, assignments, drops and both arithmetic operands, and requires
a single live result at return. It checks interval inclusion after guarding
each operation against overflow or underflow.

The generated arithmetic boundary tests use five expressions, each with four
constants from 2 through 5. The expressions compute `(x + y) + k`,
`(x - y) - k`, `(x * y) - k`, `(x + y) * k` and `(x - y) * k`.
For each, the harness matches both arithmetic sites to the function index,
instruction ordinal and source coordinates in the residual report.
A separate [handwritten IR control](edge.vvair) moves its input, multiplies
by zero and adds the bit pattern for u64::MAX.

| Cases | Observed outcome |
| --- | --- |
| 4 corpus instances, 20 generated functions with 40 sites, 1 IR control | 25 acceptances and 87 exact corner results per engine |
| 2 endpoint edits at each of 5 definitions per generated function | 200 refusals |
| 1 wider input box per generated function, with descendant bounds recomputed | 20 refusals and 20 located R0001 traps per engine |
| 6 structural or malformed proof controls | 6 additional valvalia refusals |

The harness runs each callee with its original instruction rows in a
checked IR driver. This lets the engines reach the overflow corner even
when source elaboration would diagnose a constant call. The driver calls
function zero. Both engines agreed with Python integer evaluation and
the returned interval at every accepted corner. All 245 modeled verdicts
matched Lean. Both engines gave all 251 expected valvalia verdicts.

## Soundness boundary

[Interval.accept_sound](Interval.lean) proves that for every initial store
inside the parameter intervals, Lean acceptance implies a successful
evaluation and a result in the stated interval. Its axiom audit permits
`propext` and `Quot.sound`. The proof uses natural numbers and explicit
u64 trap conditions. The induction extends the store invariant by one fresh
definition at a time.

The theorem begins after decoding. Python checks operand lifetimes and
projects copies, moves and assignments to reads, erases drops and preserves
every computation in order. The valvalia checker reads the IR rows itself.
Applying the result to actual execution assumes the type table, both
decoders, the projection, the rule transcription, Lean's kernel and the
agreement of modeled arithmetic with checked execution. The corner tests
sample that agreement. Heap, stack, I/O, ELF and hardware failures are
outside the model.

The next proof obligation is to relate the live-slot transitions to the
value projection, including refusal of a second use after consumption.
For corpus coverage, first measure checked arithmetic inside basic blocks
of larger functions. Each block would need justified bounds on every
incoming edge.
