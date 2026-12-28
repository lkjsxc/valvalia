# Checking each write to a state field

An experiment in advice on already checked, unoptimized valvalia IR.
A perfectly valid final value can hide a skipped step. In
[slots.vva](slots.vva), compare `clean0` and `hidden0`. Both return 10.
The first writes 0 → 1 → 2 to all five phase fields. The second writes
0 → 2 → 1 → 2 to the fifth through a helper and two direct assignments.

## Run

Use Python 3.10+ on Linux x86-64 with the compiler built from
`427460cfcd06fa8efc0d024409890a09c0bb3448`. From the repository root, run

```sh
python3 -B experiments/step-writes/check.py target/valvalia
```

[The test](check.py) emits six source programs, alters six copies of
their IR, checks all twelve IR files and runs 61 entry selections with
both `--engine interpreter` and `--engine native`. The two outputs must each
match an independent expectation. For each entry it also builds, hashes
and runs a separate standalone ELF, which returns status zero without
printing the scalar. Each run writes to a fresh directory under `target/`
and prints its path. A change to function numbering, field layouts or
expected sites can require updating the fixture. An optional `--pace FILE`
prefixes each compiler invocation with `python3 FILE`.

Use that output directory as `D` to inspect one result. The positional
arguments are the checked IR, entry, zero-based function number to watch
and policy. The optional `--choose` names the helper by function number.

```sh
python3 experiments/step-writes/audit.py "$D/slots.vvair" hidden0 24 zero
python3 experiments/step-writes/audit.py "$D/slots.vvair" hidden1 24 all
python3 experiments/step-writes/audit.py "$D/bucket.vvair" main 5 bucket
```

The [reader](audit.py) reports the call path, entry values and first
problem per call. Read `f24@29:13 > f3@10:23` as a call from function 24
at line 29, column 13 to the write in function 3 at line 10, column 23.
A refused or ambiguous policy is a successful observation. Unsupported
replay exits 2 with `unknown`. Never use the reader to admit IR.

## Which loan does the helper return?

In `Slot::ambiguous`, `choose` returns a mutable byte borrowed from one
of two phase fields. Its [return declaration](../../docs/ir.md#returned-views)
says `return-leaf 0 bound 0 or 1`. This leaves the write in `prepare`
ambiguous. With the optional summary, the same reader can distinguish
a legal step from a repeated write.

```sh
python3 -B experiments/step-writes/audit.py "$D/matrix.vvair" case01_true 46 all
python3 -B experiments/step-writes/audit.py "$D/matrix.vvair" case01_true 46 all --choose 4
python3 -B experiments/step-writes/audit.py "$D/matrix.vvair" case01_false 46 all --choose 4
```

Expect unknown, accepted, then refused on argument 1 for 1 → 1.
The [producer](loans.py) follows parameter positions through the two
branches to the returned local. A second reader takes fresh IR text,
checks the signature and declaration, connects the returned local back
to each borrow and the branch to the Boolean parameter, and requires
exactly one correct arm for each Boolean value. It handles only this
straight two-arm shape. It verifies the entire summary before replay.
The replay selects the actual input loan by argument position and keeps
any ambiguity already present on that loan.

The test generates `matrix.vva` from [slots.vva](slots.vva). It observes
each phase just after `prepare` and after both calls to `resume`. The four
decimal digits of the result are the two phase pairs in order, padded
on the left with zeros. For (0, 1) the two results are 1122 and 0122.
It exercises all nine pairs and both choices on this IR and again on
`swapped.vvair`, which exchanges just the two borrow origins. Both
programs pass ordinary checking. On the second the old summary must
fail and a fresh one must reverse the choices. The test also rejects
missing, overlapping and incorrect guards, a false result leaf and
an incorrect origin on the unselected arm.

## Which phase is still zero at the join?

The test appends [a caller](join.vva) to [slots.vva](slots.vva). Both
slots start at zero. The caller prepares b on true and a on false. It
then passes the same Boolean to `choose` and prepares the returned byte.
In the second version only the true arm changes, to prepare a.

```sh
python3 -B experiments/step-writes/join.py "$D/join.vvair" 33
python3 -B experiments/step-writes/join.py "$D/repeat.vvair" 33
```

The [analysis](join.py) reads the method once without an entry choice.
It checks the two copies of the Boolean, the branch, the setter body,
the verified helper summary and the reborrow. It keeps a phase pair per
guard through the join. Forgetting the guard leaves two possible targets
for the second store and gives `unknown` in every row.

| Program | first | After first prepare | After second prepare | After resume | With guard |
|---|---|---|---|---|---|
| join | true | 01 | 11 | 22 | accepted |
| join | false | 10 | 11 | 22 | accepted |
| repeat | true | 10 | 10 | 22 | refused on a, 1 → 1 |
| repeat | false | 10 | 11 | 22 | accepted |

Both engines return these six digits as one integer, omitting a leading
zero. The unchanged pair in the third row alone cannot distinguish a
repeated write from no write. The assignment in `prepare` supplies that
evidence. The test checks both predicted writes against concrete replay.
The two `resume` calls run in the driver outside the analyzed method.
Only the emitted one-join shape with these two distinct slots is covered.

## Scope

- `zero` requires each selected slot to start at zero. `all` admits
  zero, one and two. Both require 0 → 1 or 1 → 2 at each phase store.
  A write of the current value counts. A call with no phase writes
  can pass. An entry refusal takes precedence over write advice.
- Every mutable Slot argument of the chosen function identifies one
  place for the duration of that call. Construction is outside the
  observation. A replacement at that place writes its phase even when
  its old value is discarded. The rule stays with the storage. A write
  to `tag` is disjoint. The map of places grows with the arguments.
- For reborrowed fields the reader follows storage identity. For loans
  returned by a call it uses the declared result origins for advice.
  Unless refined by a verified summary, multiple possible roots give
  `unknown` at the first affected store.
  Concrete replay still takes the actual Boolean arm to compute the
  program result. The unique-origin controls change both the code and
  the checked origin declaration.
- [limiter.vva](limiter.vva) is the unchanged Wake Ring token bucket from
  `examples/programs/wakering/limiter.vva` at
  `90b367dcef08c15b1c4502841e93eddec4f6090d`. The test appends
  [a driver](claims.vva). For a claim at a given time, `bucket` permits
  spending one available token or refilling by the number of complete
  periods since the entry timestamp, up to capacity. `change` also
  forbids writing the current count. Three legitimate refills violate
  that stricter policy. An injected overfill at time 25 violates
  `bucket` even though the normal refill immediately masks it.
  Neither policy limits how many steps a call can take.

This tests finite executions of these programs with direct calls,
scalar branches and the observed record and option operations. It
assumes the printed layouts, ordinary checking and successful runs on
the stated inputs. It does not cover arbitrary aliases, loops, cleanup
effects, trap paths, concurrency, machine stores or every possible
input. The [sealed invariant](../../docs/language.md#mutable-sealed-invariants)
and [unit transition law](../../docs/units.md#finite-transition-laws)
keep their existing meanings.
