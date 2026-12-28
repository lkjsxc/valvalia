# Derive a move across two representations

Three pages each own a sample and a tag. A page rotation already exists.
Change the representation to two tracks of three buffers and derive its
rotation from the old one and a forward conversion. The tag track can run
in either direction. Both conventions have the same input and output types.

## Request an operation in source

Write the old operation and conversion as ordinary functions. Ask for the
new function in the form used in [requests.vva](requests.vva).

```rust
#[derive_moves(of = advance, via = columns)]
fn advance_columns(b: Banks) -> Banks;
```

[derive.py](derive.py) reads this experimental syntax outside the compiler.
It concatenates the supplied fragments, compiles everything before the first
request and checks that printed IR. From the two input functions it generates
an ordinary tuple pattern and constructor. Here the generated body is

```rust
{
    let ((v0, v1, v2), (v3, v4, v5)) = b;
    ((v1, v2, v0), (v4, v5, v3))
}
```

Use `#[check_moves(of = advance, via = columns)]` above a written definition
to keep its body and ask the same question. Both forms add an empty authority
ceiling. Supply a separate map for each conversion. This lets a reviewer
keep the old convention in force across an edit to both functions.

From the repository root, use Python 3.10 or later and a built compiler.
Choose a fresh directory for `--out`. The first command leaves `expanded.vva`
and its checked `expanded.vvair` there. The second runs the full test.

```sh
D=experiments/owner-transport
python3 -B "$D/derive.py" --compiler target/valvalia --out target/owner-demo \
    --map "$D/columns.map" --map "$D/by_axis.map" --map "$D/by_kind.map" \
    "$D/basis.vva" "$D/requests.vva"
python3 -B "$D/replay.py" --compiler target/valvalia
```

The source tool publishes its directory and approved paths only if the
whole batch passes. It exits 0 for all accepted, 1 for a refusal, 2 if any
answer is unknown and 3 if it cannot produce evidence. The optional `--pace FILE`
runs each compiler invocation through a Python launcher and passes through
deferral status 75. Use a private working directory and an unchanged compiler.
The experiment disables the library and store. Use the two-line, top-level
forms above with simple names, a named tuple alias and the shown spacing.
The input subset omits modules, macros, configuration, quoted literals,
block comments and other attributes except `#[authority()]`.

### Approve a conversion independently

[columns.map](columns.map) names the function on line one. The following
lines list result leaves in tuple order and the source of each owner.
Each input leaf must occur exactly once.

```text
columns
out.0.0 <- input.0.1
out.0.1 <- input.1.1
out.0.2 <- input.2.1
out.1.0 <- input.0.0
out.1.1 <- input.1.0
out.1.2 <- input.2.0
```

The agreed first tag belongs to the first page. [reversed.map](reversed.map)
assigns it to the last page and the last tag to the first. Both name
`columns`. The generator never reads these lists. Choosing a file supplies
the policy for this run. There is no authentication of the reviewer.

The replay reverses the conversion's tags and rotates the helper's tags
the other way. Either edit alone breaks the equation. Together they satisfy
it, even with distinct payloads. The old map still refuses the pair with
`columns out.0.0 approved input.0.1 got input.2.1`. Replacing only the map
with `reversed.map` accepts the same bytes. Restoring the old map refuses
them again. The reader reuses the four function traces and checks the
chosen map afresh on every request. A diagnostic equation check alone
returns no approved paths.

### Require the promise from the caller

A producer can edit the helper, the conversion and its own map together.
[caller.vva](caller.vva) supplies the reviewer's requirement independently.
The proposed syntax is read by [promise.py](promise.py) outside the compiler.
Keep it separate from the files given to `derive.py`.

```rust
owner_map PageColumns for columns(r: Rows) -> Banks =
    ((r.0.1, r.1.1, r.2.1), (r.0.0, r.1.0, r.2.0));

#[check_moves(of = advance, via = columns, map = PageColumns)]
fn through_call(b: Banks) -> Banks;
```

The position in the tuple names an output owner. The projection there names
its required input. The declaration executes no code. The reader consumes
one declaration and one signature with the spelling above. It checks the
tuple against the result type and uses each input leaf exactly once.

The full replay above includes this check. To call the library from the
experiment directory, supply the bytes of the already admitted
`expanded.vvair` produced by the replay's three source fragments. The
numeric bindings below belong to that fixture. The caller supplies them
separately because the IR erases the source aliases.

```python
from pathlib import Path
from promise import Caller, Relation

caller = Caller(dict(advance=0, columns=1, through_call=10), dict(Rows=19, Banks=21))

def check_pages(admitted_bytes):
    fragment = Path("caller.vva").read_text(encoding="ascii")
    offers = [Relation(0, 1, 10, Path("columns.map").read_text(encoding="ascii"))]
    return caller.check(admitted_bytes, fragment, offers)
```

The producer supplies data for each relation in operation, conversion,
candidate and map order. The reader requires exactly one record, checks
all three function indices, checks its map and equation on actual bodies,
then compares every origin with the caller's declaration. Only an accepted
answer carries a mapping. Each request checks both inputs afresh, even
when the unit and its move traces are reused.

On the coordinated edit the producer can satisfy its own map and equation.
The original caller gets `columns out.0.0 caller input.0.1 producer input.2.1`.
Reversing the caller's tag projections accepts those same bytes. Omitting,
duplicating or redirecting the relation to `backwards_tags` still fails.
That sibling has the same signature and moves as `through_call` in the
edited unit. Restoring the original declaration refuses the edit again.

This assumes the reviewer controls the fragment and the local bindings.
The replay pins the two probe calls to function 10. The library itself
checks a relation between functions. It cannot establish that a given
client uses that function or that the reviewed operation is the intended
rotation. It authenticates no source, binding or build.

### How the independent check works

The tool compiles the expanded program, runs ordinary IR admission again and
passes those bytes to [reader.py](reader.py). For each result leaf it traces
definitions backwards through fields, constructors, assignments and direct
unary calls. A call names a numeric function in this same unit. The callee's
input paths are substituted at the actual argument. All memoized traces
belong to one exact byte sequence. Changing any byte starts a new table.
This reader shares neither the parser nor the forward simulation used for
generation. It checks the numeric types, complete input and output coverage,
both inverse identities for the conversion's path map and the equation
`derived(via(r)) = via(original(r))` by owner.

[The replay](replay.py) uses [written controls](controls.vva), the paired
edit above and three independently admitted single edits. It changes just
the callee's tag order while holding the wrapper bytes fixed, redirects
just the call index, then changes just the conversion. Repeated payloads
hide the first error on both engines. The reader reports all three wrong tag
paths. A wrapper that rotates tags backwards before calling the backwards
implementation succeeds, exercising argument substitution.

Two more models use the horizontal branch of
[entityfield's exchange](../../examples/programs/entityfield/collision.vva)
and one adjacent [panegrid crossing](../../examples/programs/panegrid/stack.vva).
Linear tokens stand for components in a pair of velocities and for each pane's
screen, history and stream. The example isolates the moves. It leaves out
contact selection, real storage, loans, damage computation and rendering.

The evidence concerns straight-line tuple moves of opaque linear `Buffer`
leaves on normal return. The reader gives `unknown` for recursion, loans,
unsupported control flow or missing information. The recursive probe runs
with a 65,536-byte stack to test the located trap. Python memory and recursion
limits apply. This experiment confers no authority and gives no equivalence
guarantee for traps, destructors, layout, optimized IR or native instructions.

## Original permutation trial

[The basis](basis.vva) only specifies the old operation and the two
conventions. [The experiment](transport.py) reads valvalia IR and emits
ordinary source for an inverse and a direct rotation per convention. On
freshly emitted IR of the complete program it checks each input owner by
position, independently of payload equality. The required equation for
every input `r` is

```text
advance_columns(columns(r)) = columns(advance(r))
```

The same equation applies to `mirrored` and its own derived rotation.
The audit follows each projected move and each constructor in declaration
order. It requires two inverse laws, no live leaf at drop, no leftovers
at return and the specified position of every incoming owner on exit.
The [probe](probe.vva) also executes the crossed case on distinct digits.
With ordinary tags, rotating the other way returns tags `624` instead of
`462` for samples `351`. Even this wrong operation has period three.

### Replay from the repository root

Use an existing compiler, Python 3.10 or later and an empty private output
directory. The snippets share a shell. The optional Rust check needs
edition 2024.

```sh
set -eu
V=$PWD/target/valvalia
D=experiments/owner-transport
T=target/transport
mkdir -p "$T"
valvalia_probe() { "$V" "$@" --no-store --no-library; }
valvalia_probe ir "$D/basis.vva" > "$T/basis.vvair"
valvalia_probe check "$T/basis.vvair"
python3 "$D/transport.py" emit "$T/basis.vvair" > "$T/derived.vva"
cat "$D/basis.vva" "$T/derived.vva" "$D/probe.vva" > "$T/full.vva"
valvalia_probe ir "$T/full.vva" > "$T/full.vvair"
valvalia_probe check "$T/full.vvair"
python3 "$D/transport.py" audit "$T/full.vvair"
for engine in interpreter native; do
    result=$(valvalia_probe run "$T/full.vvair" --engine "$engine")
    test "$result" = 462351264351624351
done
```

The three groups of six digits are the ordinary result, the mirrored result
and the wrong operation used on ordinary input. The four symbolic pairings
must give two matches and two mismatches. In each convention, of 720
mathematical permutations, 81 return to the identity after three steps,
40 of these move every leaf, and one satisfies the equation. This first
probe compiles the two derived operations. A wrapper that calls the correct
operation runs successfully and must give `unknown` to this audit.

A source that reuses a moved field must fail the ordinary checker. Then
change only the tag constructor in the admitted IR. On the recorded
compiler this constructor uses destination 16 at line 39 column 6. If
printer output changes, inspect the emitted function and update the
mutation. A failed substitution must fail this control.

```sh
sed 's/(r\.1, r\.2, r\.0)/(r.1, r.2, r.1)/' "$D/basis.vva" > "$T/twice.vva"
if valvalia_probe check "$T/twice.vva" > "$T/twice.log" 2>&1; then exit 1; fi
grep E_MOVE "$T/twice.log"
sed '/^fn "advance_columns" /,/^endfn$/s/struct 16 13 14 15$/struct 16 14 15 13/' \
    "$T/full.vvair" > "$T/wrong.vvair"
if cmp -s "$T/full.vvair" "$T/wrong.vvair"; then exit 1; fi
valvalia_probe check "$T/wrong.vvair"
if python3 "$D/transport.py" audit "$T/wrong.vvair" > "$T/wrong.log" 2>&1; then exit 1; fi
grep 'advance_columns expected (3, 5, 1, 2, 4, 0), got (5, 1, 3, 2, 4, 0)' "$T/wrong.log"
for engine in interpreter native; do
    result=$(valvalia_probe run "$T/wrong.vvair" --engine "$engine")
    test "$result" = -1
done
```

Compare Rust's ordinary non-Copy moves on the same source. Remove the
valvalia authority annotations and linear qualifier and print the value.

```sh
sed -e '/^#\[authority()\]/d' -e 's/^linear struct /struct /' \
    -e 's/^fn main()/fn result()/' "$T/full.vva" > "$T/witness.rs"
echo 'fn main() { println!("{}", result()); }' >> "$T/witness.rs"
rustc --edition 2024 "$T/witness.rs" -o "$T/witness"
test "$("$T/witness")" = 462351264351624351
```

### Check all forty alternatives

Every permutation of six positions that moves them all and returns to the
identity after three applications consists of two disjoint three-cycles.
The [second generator](variants.py) builds those cycles directly. Fixing
the cycle through position zero gives five choices for the next position
and four for the one after it. The remaining cycle has two orientations.
The generator writes forty functions with direct tuple projections. It
does not read the IR or the original generator's permutations. The audit
then uses the first script's move tracker to check every emitted order.

```sh
sed '/^fn main()/,$d' "$T/full.vva" > "$T/variants.vva"
python3 "$D/variants.py" emit >> "$T/variants.vva"
valvalia_probe ir "$T/variants.vva" > "$T/variants.vvair"
valvalia_probe check "$T/variants.vvair"
python3 -B "$D/variants.py" audit "$T/variants.vvair"
for engine in interpreter native; do
    result=$(valvalia_probe run "$T/variants.vvair" --engine "$engine")
    test "$result" = 4040101
done
```

Each function runs on both layouts with distinct payloads and again with
three identical sample values and three identical tag values. Each page
in the second case is `(1, 2)`, still with separate owners. Read the result
in pairs of digits from the right, starting with the two distinct-data
counts in ordinary and mirrored order, then the two repeated-data counts.

| Input | Ordinary matches | Mirrored matches |
|---|---|---|
| All digits distinct | 1 | 1 |
| Repeated pages | 4 | 4 |

The unique matches by origin are `perm_120453` and `perm_201453`.
With repeated data either track can rotate either way and the values
still look right. Now change the ordinary winner to duplicate the mirrored
one in the IR. The auditor must catch the difference even though both
repeated-data counts stay at four.

```sh
sed '/^fn "perm_120453" /,/^endfn$/s/struct 4 1 2 3$/struct 4 2 3 1/' \
    "$T/variants.vvair" > "$T/swapped.vvair"
if cmp -s "$T/swapped.vvair" "$T/variants.vvair"; then exit 1; fi
valvalia_probe check "$T/swapped.vvair"
if python3 -B "$D/variants.py" audit "$T/swapped.vvair" > "$T/swapped.log" 2>&1; then exit 1; fi
grep 'wrong owner moves in perm_120453' "$T/swapped.log"
for engine in interpreter native; do
    result=$(valvalia_probe run "$T/swapped.vvair" --engine "$engine")
    test "$result" = 4040200
done
```

The Rust check above works for `variants.vva` with the expected result
`4040101`. Unused helper functions can produce warnings.

### Scope of the original trial

This is an untrusted experiment on the original printed IR of these
fixtures. The compiler still admits each program independently. The
generator and audit share a reader and move tracker. The explicit reference
orders, executed observations and mutation check them from outside.
Changing the declared convention can still specify the wrong policy.

The argument covers straight-line tuple moves of opaque linear tokens on
normal return. It excludes custom destructors, calls, views, aliasing,
allocation, branches and overlapping writes. Host and stack limits still
apply. Neither binary layout equality nor equivalent failure behavior
follows. No compiler, trusted IR rule or execution permission changes.
