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
| 6 structural or malformed proof controls | 6 additional valvalia refusals, 4 of them also Lean refusals |

The harness runs each callee with its original instruction rows in a
checked IR driver. This lets the engines reach the overflow corner even
when source elaboration would diagnose a constant call. The driver calls
function zero. Both engines agreed with Python integer evaluation and
the returned interval at every accepted corner. All 249 modeled verdicts
matched Lean. Both engines gave all 251 expected valvalia verdicts.
Lean reads the same rows as check.vva. The first four structural controls are
copy-to-move, repeated binary operand, empty bound and dead return.
The move makes the final `drop 0` a second use. The local type and trailing
row controls edit text outside the Lean rows.

## Soundness boundary

[Slots.lean](Slots.lean) models the rows after the local table. In its slot
semantics `exec`, copy keeps its source. Move, assign, both binary operands,
drop and return consume. Reading an empty slot, writing a live one or
reaching the end without a return is a fault, distinct from an arithmetic
trap. `decode` is the value-free liveness checker. Each definition must
initialize the next fresh slot. Return must be the last row, with only its
slot live after all declared locals. It yields the `Rhs` list for
[Interval.lean](Interval.lean).

- `exec_project` shows that execution of decoded rows equals the value
  projection's `run`. It never faults and traps exactly where `run` does.
- `acceptRows_sound` combines this with `accept_sound`. Each accepted term
  returns a value in the result interval for every parameter store inside
  its bounds.
- `second_use_refused` shows that `decode` refuses any row list in which a
  row reads a slot an earlier row consumed. This holds wherever both rows
  occur. A dead slot below the next fresh index can never be redefined.
  `acceptRows_second_use` lifts this to the combined check.
- Kernel-reduced controls on the emitted `case0` rows check the projection,
  an accepted proof and the slot semantics. The copy-to-move twin is refused
  as an instance of `acceptRows_second_use` and faults when executed. The
  repeated-operand and dead-return twins are also refused.

The audit covers these 12 theorems with `accept_sound`. It permits
`propext` and `Quot.sound`. The proofs use natural numbers and explicit
u64 trap conditions.

The theorems begin after text decoding. Python transcribes each IR row into
a Lean constructor and masks literals to u64 without checking lifetimes.
The valvalia checker reads the IR rows itself. Applying the result to actual
execution assumes the type table, the local table, both text decoders, the
rule transcription, Lean's kernel and agreement of the modeled slot
semantics with checked execution. The corner tests sample that agreement.
Heap, stack, I/O, ELF and hardware failures are outside the model.

For corpus coverage, first measure checked arithmetic inside basic blocks
of larger functions. Each block would need justified bounds on every
incoming edge. The model also needs a theorem that check.vva and
`acceptRows` decide the same terms. Today that agreement is only sampled.
