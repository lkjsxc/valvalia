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

[The test](check.py) emits three source programs, alters five copies of
the slot IR, checks all eight IR files and runs each selected entry with
both `--engine interpreter` and `--engine native`. The two outputs must each
match an independent expectation. For each entry it also builds, hashes
and runs a separate standalone ELF, which returns status zero without
printing the scalar. Each run writes to a fresh directory under `target/`
and prints its path. A change to function numbering, field layouts or
expected sites can require updating the fixture. An optional `--pace FILE`
prefixes each compiler invocation with `python3 FILE`.

Use that output directory as `D` to inspect one result. The positional
arguments are the checked IR, entry, zero-based function number to watch
and policy.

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
  Multiple possible roots give `unknown` at the first affected store.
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
