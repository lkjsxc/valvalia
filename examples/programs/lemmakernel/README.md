# Lemma Kernel

A small natural deduction checker for intuitionistic first-order logic with
equality. The signature is unsorted. Each symbol and arity names a distinct
operation or predicate. The result of a proof is a sequent. Only an empty
context gives an unconditional theorem.

## Run from the repository root

Set `VALVALIA_COMPILER` to an absolute path to valvalia. The program reads
UTF-8 text on standard input and writes results on standard output.

```sh
d=examples/programs/lemmakernel
"$VALVALIA_COMPILER" run "$d/main.vva" --no-store --engine native \
  --grant input --grant out < "$d/fixtures/08.in"
python3 -B "$d/check.py" interpreter --through 13
python3 -B "$d/check.py" native --through 13
```

The harness requires Python 3 and Rust 2021 (`rustc` on PATH), builds under
`target/`, and compares exact output with the fixtures and Rust. Choose a
smaller stage number for a prefix of the checks. The speed check alone
uses a clock and output, with no input grant.

## A script

```text
proof reflexive-implication
p assume : P(x)
id impi p : P(x)
all alli id : x
instance alle all : f(y)
end
```

Each nonempty line between the header and `end` gives a fresh step name,
a rule, earlier names in premise order and, where needed, a colon followed
by the argument. Names are local to one script. A line starting with `//`
is a comment. On failure the checker reports the one-based logical step,
name, rule and reason, skips to `end` and resumes with the next script.
The final step above gives `instance |- P(f(y)) -> P(f(y))`.

Identifiers start with an ASCII letter and continue with letters, digits
or underscores. Lowercase names are free variables, lowercase applications
are functions (`c()` is a constant), uppercase names are predicates.
The keywords `false`, `forall` and `exists` are reserved. Write equality
as `s = t`. In decreasing binding strength the operators are `!`, `&`,
`|` and `->`. Implication associates right. A quantifier such as
`forall x. P(x) -> Q(x)` extends to the end of its group. Bound variables
print as fresh z-names. Internally they count outward from zero.

| Rule | Premises in order | Argument and effect |
|---|---|---|
| assume | none | A gives A under hypothesis A |
| refl | none | t gives t = t |
| andi | A, B | form their conjunction |
| left, right | conjunction | project one side |
| orl, orr | A | B gives A or B, or B or A |
| ore | A or B, C, C | discharge A in the first branch and B in the second |
| impi | B | A gives A implies B and discharges A |
| impe | A implies B, A | conclude B |
| noti | false | A gives !A and discharges A |
| note | !A, A | conclude false |
| absurd | false | conclude the supplied formula |
| alli | A | generalize variable x, fresh in every assumption |
| alle | universal | instantiate with the supplied term |
| exi | instance | `term; exists x. A` checks the instance |
| exe | existential, B | variable w opens the body, discharged in the branch proving B. It must not escape in B, the existential or remaining context |
| eqe | s = t, A | replace s by t, or supply `x; F` with F[s/x] equal to A to select positions |

Assumptions form an ordered set and discharge can be vacuous. Rule arguments
are parsed inside the kernel. External callers receive opaque theorem
references and use slot numbers for subsequent steps. Slots always resolve
in the receiving kernel. Accessors assume an existing slot.

## Derived steps and tactics

- `mt` takes A implies B and !B. `double` takes A to !!A. `stable` takes
  !!!A to !A. Unrestricted classical double-negation elimination is absent.
- `sym` reverses an equation. `trans` joins two equations with the same
  middle term.
- `auto : FORMULA` repeatedly introduces implications or splits conjunctions.
  `then : FORMULA` introduces once, then splits. Both close leaves by
  assumption or reflexivity. Rebuilding consumes the saved proofs once.
- `norm EQ... : LIMIT; TERM` uses the first listed matching equation at the
  first position in preorder. Matching is exact, including free variables.
  Use `sym` to change orientation. Each successful replacement proves a new
  equation by elimination. A cycle reaching the limit reports the residual
  term. A normal form reached at exactly the limit succeeds.

For inspection outside a script use `terms`, `subst`, `parse FORMULA`,
`auto FORMULA` or `then FORMULA`. The latter two display pending subgoals.
`step RULE INDEX... : ARG` uses zero-based primitive slots, including those
created by derived steps. `reset` clears these slots.

## Proof records

Change the opening line to `record NAME` to append a certificate to a
successful script. Feed the certificate alone back to the program to recheck
it. A certificate starts with `replay`, contains consecutive zero-based rows
and ends with `finish N` where N is the number of rows. Each row contains
`INDEX RULE PARENTS... : ARG`, one tab and the claimed sequent. Arguments
have their tabs converted to spaces. Only references to earlier rows are legal.
The final row is the result. A verifier checks each row and the final count.
A different valid proof can also pass. Compare the resulting sequent to the
intended goal when consuming a certificate.

The verifier in replay.vva shares syntax, binding operations and the printer
with the producer. It derives contexts and claims without calling the kernel.
The Python oracle uses its own parser, tuples for trees and de Bruijn indices.
The Rust witness compiles the same rule sources with a standard input adapter.

## Limits and evidence

Syntax errors report one-based byte columns within the argument. Parsing
limits recursion and operator chains to 128, and repetition has 128 levels
of fuel. The program retains its input, output, interned terms, proofs and
primitive history for the active script. It assumes well-formed UTF-8 and
available heap and stack. Bound untrusted input and grant only the streams
needed. The rewrite step limit alone does not bound term size.

The test suite covers rule failures, external attempts to forge or mutate
theorems, twenty successful scripts, certificate replay and corruptions.
A scratch copy skips the freshness check in universal introduction. Both
versions must run to completion on fixtures/fresh.in. The harness requires
the original refusal and the mutant's exact unsound theorem.

## Timing

Stage 11 builds an optimized Rust witness and runs `speed.vva` on the
chosen engine. Each program times two operations internally in nanoseconds.
The first generates and checks 200,000 primitive steps, starting with
reflexivity and using that equality on the previous result at each step.
It retains the primitive history and checks the last sequent. The second
builds 50,000 oriented rules x0 to x1 through x49999 to x50000, normalizes
x0 with the script selector and substitution routines, and checks the
normal form, exact step count and completion flag. This second measurement
includes building the rule index and excludes constructing an equality
proof for each replacement. Both intervals include teardown. Compilation
is included only in the separately reported wall time. The harness allows
2,100 seconds per timing invocation.

```sh
"$VALVALIA_COMPILER" run examples/programs/lemmakernel/speed.vva \
  --no-store --engine interpreter --grant clock --grant out
```

Stage 12 compiles the pairs in `tests/` against the actual logic and
kernel modules. It checks for privacy violations on construction, mutation
and clearing assumptions. It also compares both compilers on four lifetime
or ownership errors. A goal view survives a pop, two exclusive borrows of
the table overlap, a builder consumes its saved proofs twice, and an
iterator escapes its formula. Each passing twin must compile.

## Two scripts with shared axioms

```sh
d=examples/programs/lemmakernel
"$VALVALIA_COMPILER" run "$d/parallel.vva" --no-store --engine native \
  --grant input --grant out --grant threads=2 < "$d/fixtures/pair.in"
```

The batch format has three sections separated by a line containing
`---` with LF line endings. Write named `assume` steps in the first
section. Each remaining section contains one script body without the
`proof` and `end` lines. Both read the same checked axiom source. Each
worker builds local term handles, assumptions and proof history. Axioms
stay visible as hypotheses in results. The output contains the two
transcripts in input order with a separator. An error in one script stops
only that script.

The worker supports primitive rules, derived rules and `norm`. The
parallel call graph must be statically closed, so use the sequential
entry for `auto` and `then` with boxed closures. Width one runs in order.
The interpreter provides the reference execution. On Linux x86-64
stage 13 compares both orders at widths one and two on both engines.
For a separate native run it samples the executable's own thread count
via Linux procfs and checks every line of 8,192 implication eliminations.
