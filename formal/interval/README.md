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
indexed loads, casts, shifts and bitwise OR. [Shift and OR coverage](#shift-and-or-coverage)
tests the [four rotation functions](../../tests/conformance/pass/native_u32_selection.vva),
which are the census's four shift exclusions.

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
by zero and adds the bit pattern for u64::MAX. The residual report bounds
checked u64 operands, so it discharges both control sites and leaves every
corpus and generated site residual.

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

## Shift and OR coverage

[bits.py](bits.py) tests whether check.vva covers u64 `<<`, `>>` and `|`.
It uses the same compiler and needs no Lean.

```sh
python3 formal/interval/bits.py
```

check.vva models only `+`, `-` and `*`. The harness checks 4 corpus
functions and 15 generated ones. Each has a candidate proof from a
Python rule: `>>` maps the box endpoints, `<<` widens to all of u64 when a
bit can be lost, and `|` keeps the larger lower bound. Its upper bound is
the smaller of the sum and the operand bit-width mask. The harness
checks the rule exhaustively in 900 small boxes near 0, 2^32, 2^63 and
u64::MAX. Neither Lean nor the compiler uses these rules.

| Cases | Observed outcome on both engines |
| --- | --- |
| 19 functions with a shift or OR | 19 checker refusals, recorded as unsupported with each operator's location |
| 5 constant-count twins using `*` and `+` | 5 checker acceptances with the same interval and equal values |
| 48 claims tightened at one endpoint, or derived from unsound rules | 48 checker refusals, each refuted by a value the engines returned |
| 100 box corners and interior points | Exact Python value, inside the candidate interval |
| 7 counts of 64 or more and one overflowing addition | Located R0001 traps at the expected line |

The unsound rules are endpoint images for `<<` and `>>`, and
`[x.lo | y.lo, x.hi | y.hi]` for `|`. Returned values refute them in
`reference64`, `shl1_cross`, `shr_var` and `or_carry`. A shifted-out bit
does not trap: `u64::MAX << 1` returns 18446744073709551614.
`reference64(1, 0)` traps at line 74, where `64 - count` is 64, and
`reference64(1, 64)` traps at line 73. The residual report keeps every
shift as a `shift` site. It discharges a u64 shift whose count is a literal
below 64 and leaves other shifts residual. OR has no trap site.

The harness checks its inventory and fails on any changed checker verdict.
To exercise this, pass a mutant through `VALVALIA_INTERVAL_CHECKER=PATH`.
With the sound rules added to check.vva (OR upper bound from the sum only),
18 unsupported rows flip to acceptance. `or_carry` stays refused because of
the looser bound, and no control flips. With the unsound rules, 7 controls
also flip, including all 4 refuted naive claims. Replacing the `<<` oracle
with endpoint images fails the exhaustive check.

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

The model also needs a theorem that check.vva and `acceptRows` decide the
same terms. Today that agreement is only sampled. The
[block census](#basic-blocks-in-larger-functions) measures what real
functions would need beyond straight-line bodies.

## Basic blocks in larger functions

[blocks.py](blocks.py) reuses the census screen and emitted roots, then
splits every function at its control rows (`if`, `else`, `end`, `loop`,
transfers, `return` and `trap`). It uses the same compiler and needs no Lean.

```sh
VALVALIA_INTERVAL_JOBS=4 python3 formal/interval/blocks.py
```

Each checked `+`, `-`, `*` or integer negation is sliced backward through
literals, whole-local copies, assignments and checked arithmetic in its own
block. Other definitions, locals live at block entry and locals with an
exclusive loan become leaves. Leaves start with their type's whole range.
A checked operation's result keeps only its normal-edge range. The harness
then tries three sources of a tighter leaf, one at a time:

- an edge fact from the comparison on the block's only incoming edge,
  through `!` and the loop-guard `break`, when the guard copied the leaf in
  the branch's own block and nothing writes it afterwards;
- one leaf rule, none of them in check.vva: an unsigned cast from a narrower
  unsigned type, `& c`, `% c`, `>> c` or a single-literal `let`;
- for one remaining unsigned leaf, the widest single bound that suffices.

For every function, the site inventory must equal the compiler's
`residual --entry` rows for checked arithmetic, division and shifts.
Disposition comes from that report. The result does not depend on the job
count. `target/interval-blocks/sites.tsv` lists every site in a function
with two or more blocks.

| Population | Functions | With control flow | Blocks with sites | Sites there | Discharged | Residual |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| U: plain u64 results, per root, as in the census | 89 | 19 | 14 | 39 | 4 | 35 |
| C: other functions outside `library/`, distinct bodies | 234 | 73 | 82 | 120 | 16 | 104 |
| L: library functions, first body per name | 452 | 190 | 272 | 384 | 103 | 281 |

U is the census's 87 test and 2 example instances; C contains U's corpus
functions. Residual sites in C's larger functions:

| Slice types | Trivial | Edge fact | One leaf rule | One other bound | Unresolved |
| --- | ---: | ---: | ---: | ---: | ---: |
| all u64 | 0 | 5 | 0 | 9 | 17 |
| other unsigned | 0 | 6 | 1 `&` | 3 | 11 |
| signed | 1 | 2 | 0 | 0 | 49 |

Only the five all-u64 edge-fact sites fit check.vva's types. They are
`index += 1` under `while index < N` in [profile](../../tests/fixtures/profile.vva)
lines 5 and 27 and [process/common](../../tests/fixtures/process/common.vva)
line 3, and `depth - 1` after `depth == 0` in profile line 10 and
[abi-recursive](../../tests/conformance/regalloc/abi-recursive.vva) line 9.
Reading the source of the 12 one-bound C sites found no local justification.
They need caller preconditions, state behind `&mut`, a callee
postcondition or a loop invariant.
Of the 82 C blocks, 13 are proved entirely by block-local intervals, 3 with
only u64 slices; 8 of the 13 hold a residual site.

The smallest real case needs no new checker rule, only one input bound. In
`work` at profile line 5, the third block's only incoming edge is the false
edge of `if !(index < 160000000) break`. Slot 2 has no writer between that
guard and site 22, `binary 16 "+" 15 14`, whose slice is `int 14 1` and
`read 15 copy 2`. check.vva accepts the transcribed slice with
`index` bounded by `0 159999999` or `0 18446744073709551614`, and refuses
it with the whole u64 range, on both engines. The smallest leaf rule
covers [float_text](../../library/float_text.vva) line 37:
`limbs[index] as u64 * factor as u64` multiplies two casts from u32, and
check.vva accepts that product with both inputs bounded by `0 4294967295`.
[blocks-terms.txt](blocks-terms.txt) holds these five terms:

```sh
target/valvalia run formal/interval/check.vva --no-store --grant input --grant output <formal/interval/blocks-terms.txt
```

Expect `1 1 0 1 0`, one per line, with `--engine interpreter` and
`--engine native`.

The tables above are the record at `ab4db743`. There the compiler's
residual report left all five u64 edge-fact sites residual, because its
operand guards used `ir::U64`, which is type index 4, source `usize`.
The report now bounds residual arithmetic with the checked unsigned
64-bit representation, so both word types get the same guard evidence. Rerunning blocks.py with that compiler on its parent discharges
exactly these five sites. C's larger-function residual sites drop from 104
to 99 and U's from 35 to 30. One library site, float_text line 139, is
also discharged. check.vva still models only type index 7.
