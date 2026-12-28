# Checking implication certificates

`valvalia proof` checks whether the conjunction of one function's
`requires` clauses entails its single `ensures` clause. The function supplies
an admitted signature and [clause graphs](ir.md#function-specifications).
All parameter and result positions vary independently. In particular, an
`ensures` that describes the body correctly can fail this stronger test.
The command makes no claim about an execution, caller compatibility, effects
or ownership. It leaves runtime guards unchanged. Guard policy can also invoke the
same kernel on its own admitted graphs.

A position has one value here. A clause that reads a
[field](ir.md#function-specifications) of a parameter or of the result is
outside the kernel, because two fields of one parameter are different values.
A proof over such a clause fails with `E_PROOF`.

For example, the [transitive fixture](../tests/fixtures/proof-kernel/obligations.vva)
has `x <= y && y <= z` as hypothesis and `x <= z` as goal.

```sh
tool=target/valvalia
input=tests/fixtures/proof-kernel/obligations.vva
digest=$("$tool" proof-digest "$input" --entry transitive)
printf 'valvalia-proof 1\n%s\nsum 3 8 1 9 1 10 1\n' "$digest" >target/transitive.proof
"$tool" proof "$input" --entry transitive --proof target/transitive.proof
```

Both commands accept source or explicit `.vvair` and use original checked IR.
`proof` reads a regular UTF-8 certificate file under a separate
`--input-bytes` allowance of the same size as the program input budget.
Success is silent. A malformed, stale, overflowing or insufficient proof
fails with `E_PROOF`. A refusal alone says nothing about validity.

## Guard policy

For an unproved guard change, the policy driver supplies all candidate
clauses of the changed kind as hypotheses and one baseline clause at a
time as the goal. It uses the original positional signature after checking
correspondence and signature equality. A result remains an independent
slot. An owned parameter length always denotes its entry value. Admission
still checks every observation and arithmetic operation.

The following example uses two checked sources to request and replay a
proof. The first comparison should exit 1 for the transitive implication.

```sh
tool=target/valvalia
mkdir -p target
printf '#[requires(x <= z)]\npub fn f(x: usize, y: usize, z: usize) {}\n' >target/old.vva
sed 's/x <= z/x <= y \&\& y <= z/' target/old.vva >target/new.vva
"$tool" certificate target/new.vva --against target/old.vva --policy 2>target/goals.log
"$tool" run tools/guard-search.vva <target/goals.log >target/guards.proof
"$tool" certificate target/new.vva --against target/old.vva --policy --proof target/guards.proof
```

The [search tool](../tools/guard-search.vva) reads diagnostic lines and
proposes sums of one to three unit-weight rows, optionally below one split.
It targets small comparisons and disjunctions, with up to 32 slots and
64 active rows. It can miss proofs. Its output has no authority until
the compiler checks it against the two inputs.

`--proof` takes one regular UTF-8 file under its own `--input-bytes`
allowance. Concatenate standalone certificates with LF between them.
Each digest can occur once. The driver looks up each required digest
and checks the selected certificate, including its binding, from scratch.
Unselected trees have no effect. If the built-in proof fails, every
baseline clause of that kind needs a checked certificate. Missing or
invalid evidence leaves the change refused. A counterexample, signature
change or lost function cannot use this path.

The [policy test](../tools/guard-proof-test.sh) checks network byte ranges,
Vec split length and two Boolean results against the same library bodies.
Both engines run search and replay the selected graphs. The CLI checks
both complete programs and refuses the reversed comparisons.

## Binding

The first two lines are `valvalia-proof 1` and 64 lowercase SHA-256 hex digits.
The driver selects the obligation. The [kernel](../src/proof.vva) recomputes
the digest over these UTF-8 lines with LF after every line.

1. `valvalia-proof 1`
2. One `slot TAG N:NAME` per parameter in order, then the result. N counts
   bytes of the IR type name. Tags are `bool`, `signed`, `unsigned` or
   `length` for the remaining types. Only admitted length reads can observe
   a nonscalar slot. Unobservable positions have no effect.
3. One `hypothesis` line per clause, then one `goal` line. Each keyword
   is followed by the complete canonical IR node sequence, each node preceded
   by one space. Parameter names and diagnostic locations are omitted.

## Refutation tree

After the header, separate tokens by one space or LF. One final LF is
optional. Use zero-based indices and decimal numbers. The whole tree must
be consumed.

* `split CLAUSE NODE LEFT RIGHT` chooses an active disjunction and supplies
  two subtrees in order. Hypotheses come first, then the negated goal.
  Positive OR and negated AND take the corresponding left and right operands.
  Numeric disequality takes less then greater. Boolean equality takes true/true
  then false/false, and Boolean disequality takes true/false then false/true.
  If both Boolean polarities are active, the first activated choice wins.
  Siblings start with identical parent facts.
* `sum COUNT INDEX WEIGHT ...` cites COUNT active facts with nonnegative
  integer weights. Each row is an affine expression greater than or equal to
  zero. A leaf closes only if the weighted sum has all slot coefficients zero
  and a strictly negative constant. All weight parsing, products and running
  sums must fit signed i128, including intermediate coefficients.

Facts start with lower then upper bounds for each slot, including the result.
Bool ranges over 0 and 1, signed scalars over i64, and unsigned words and
lengths over 0 through 2^64 − 1. Next expand hypotheses in order and the
negated goal, depth first, left before right. Each chosen branch appends
its consequences. A shared node contributes once per polarity per branch.
Negation flips polarity. Expand conjunctions directly and numeric equality
as ≤ then ≥. A strict comparison subtracts one from its non-strict row.
A positive flag contributes `flag - 1`, a negative flag contributes
`-flag`. Truth contributes zero and falsehood contributes −1.

In the example, indices 0 through 7 bound four slots. Facts 8 through 10
are `y - x`, `z - y` and `x - z - 1`. Unit weights give −1.

## Evidence and limits

The kernel trusts clause admission, obligation selection, its own translation
and arithmetic, SHA-256 and the executing toolchain. It performs no search.
The [gate](../tools/proof-kernel-test.sh) checks both engines and deletes
three individual predicates in private copies. Run it with
`bash tools/proof-kernel-test.sh target/valvalia`.

The [two-word oracle](../tests/fixtures/proof-kernel/oracle.py) regenerates
5,120 C1 pairs, pins the original batch digest and checks its integer solver
on 4,096 three-bit pairs by exhaustive enumeration. Run it with Python 3
to verify the compressed fixture, or add `--write` to regenerate it.
The native pass admits both IR files, compares every compact node sequence
to its IR graph and checks every certificate. The interpreter replays the
same trees against the compact graphs with the same five signature shapes.
It checks digest binding separately on the focused cases. Agreement tests
these implementations without proving their equivalence.

Of 2,002 valid pairs the fixture writer finds 1,988 proofs using at most
three rows per leaf. All 3,118 invalid pairs must fail. Some valid claims
need integer reasoning beyond these sums. For example, pair `g01099`
assumes `1 - x == x`, impossible for integer x but satisfiable at 1/2.
