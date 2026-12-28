# Method selection

Run the four [finite grammars](grammar.py) with a built compiler and Python 3.
The command needs no Rust installation. It uses both engines with the store off.
This is a focused differential check outside the bootstrap suite.

```sh
python3 -B tests/selection/check.py target/valvalia --report target/selection
```

Use a fresh report directory or omit `--report`. The report records each
observation in `results.tsv` and saves each differing program as a standalone
`.vva` file. To inspect one row without running the compiler, use
`python3 -B tests/selection/check.py --show method-0339`.
The compiler process timeout is 600 seconds per invocation (`--timeout`).
The small cases use two test workers by default (`--jobs`). Use `--grammar impl`
to run just the implementation pairs. The model still checks every row.
The command exits nonzero for a different value, an acceptance against
Rust, an engine disagreement or an incomplete run. Both kinds of refusal
are counted separately. Review extra acceptances independently, including
those where a later use fixes the type.

| Grammar | Complete product | Rows |
| --- | --- | ---: |
| method | 4 marker sets × 5 choices at each of 2 heads × 4 reference depths × 3 literals | 1,200 |
| impl | every unordered pair of 18 headers × 2 self forms × 14 receivers | 4,284 |
| literal | 5 places × 10 bounds × 2 result signatures × 5 uses | 500 |
| leak | direct or nested contradictory obligations × type-specific fallback or shift | 4 |

In **method**, each of `&W<T>` and `&&W<T>` can have no method, an
unbounded method, a direct or nested marker bound, or two traits offering
the same method. The marker holds for any subset of `{u16, i32}`. The
receiver has zero to three shared references and contains `4`, `4u16` or
`4i32`.

In **impl**, the heads are `T` and `W<T>` under zero to two shared references.
Each can be unconstrained or have a direct or nested marker bound admitting
only `u16`. Both methods take `self` or both take `&self`. The same six shapes
around `4` and `4u16`, plus `W { v: &4u16 }` and a shared reference to that
record, give the fourteen receivers. The two bodies return 1 and 2.

In **literal**, a by-value method competes with a borrowed fallback on a
number, record, Option, one-tuple or boxed record. The bounds cover a direct
marker, a nested marker, no witness, two witnesses, disjoint or intersecting
bounds, an identity projection, obligations on Option and tuple, and a float
marker. The methods return either the same type or associated types `u8` and
`u16` with values 1 and 300. The number is unsuffixed, suffixed with either
of two types or constrained to either type after the call. The types are
`u16` and `u8` for integers, `f32` and `f64` for floats.

In **leak**, a failed candidate might give the number type `u16`.
One observation distinguishes the fallback methods for `u16` and `i32`.
The other distinguishes the widths by shifting 65535.

## Evidence

[The table](rustc.tsv) binds each row ID to its exact standalone source digest
and the value printed by Rust or the error codes it produced. Recreate it
with rustc 1.101.0 (4fe83d837), edition 2024, on x86-64 Linux. Only the
freeze command invokes Rust.

```sh
RUSTUP_TOOLCHAIN=1.101.0 python3 -B tests/selection/freeze.py > target/selection.tsv
cmp tests/selection/rustc.tsv target/selection.tsv
python3 -B tests/selection/check.py --verify
```

The [Rust runner](freeze.py) shares identical declarations in one module.
An error on a shared header rejects all its probes. A body error rejects
only the named probe. The runner recompiles the remaining probes and reads
every surviving result. The valvalia test runner compiles the small cases
separately with the library disabled. A deliberately impossible expectation
makes it print every observed value or diagnostic with its filename. Cases
needing the library use separate modules and write the values in order.
A missing observation, trap or failed process invalidates the run.

[The model](model.py) checks overlap before lookup. A downstream type can
satisfy a local marker through a shared reference. The local record prevents
this overlap. At each dereference depth the model tries the receiver and
then its shared borrow. It considers possible literal types before fallback.
It checks the resulting value or refusal against Rust. Rust diagnostic
wording and valvalia refusal codes are outside this comparison.

The check alters the model one rule at a time and prints a witnessing row
for each changed verdict. It also deletes each winning candidate with a
viable later alternative. These mutations measure sensitivity of the finite
examples. They do not establish general correctness of compiler lookup.

## Baseline

On `fa1878410` the two engines agreed on all 5,988 observations.

| Grammar | Right | Refused valid | Both refused | Extra | Wrong value |
| --- | ---: | ---: | ---: | ---: | ---: |
| method | 605 | 20 | 572 | 0 | 3 |
| impl | 714 | 787 | 2,772 | 0 | 11 |
| literal | 358 | 0 | 0 | 90 | 52 |
| leak | 2 | 0 | 0 | 0 | 2 |

Each implementation pair and receiver runs as its own crate. An earlier
experiment grouped several pairs in modules with shared imports and the
standard library. It found 460 right answers and nine wrong values. The
standalone cases reproduce all nine and add `impl-1558` and `impl-3714`.
Both take `&self` and call the method on `&W { v: 4 }`. The two additional
wrong values also reproduce individually with the library enabled.

The extra acceptances include 70 cases with a later constraint and 20
unsuffixed calls with two witnesses or intersecting bounds. The direct
shift in `leak-direct-shift` returns 4 where Rust returns 3. Its nested
counterpart returns 3 on all three routes.
