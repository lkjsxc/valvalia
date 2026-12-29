# Heap Lens

Read synthetic snapshots on standard input. Run from the repository root with
VALVALIA_COMPILER set to an executable with its library beside it, and rustc
and Python 3 on PATH for comparisons.

```sh
p=examples/programs/heaplens
"$VALVALIA_COMPILER" run "$p/main.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine native --grant input --grant out < "$p/fixtures/document.heap"
python3 -B "$p/check.py" interpreter --through 12
python3 -B "$p/check.py" native --through 12
```

Use one record per line with whitespace between words. Blank lines are ignored.
Separate snapshots with LF, three hyphens, LF. Each reply ends with a dot on its
own line. The whole input may contain up to 1 MiB of UTF-8. Errors give a
one-based line within the snapshot, or zero for stream errors.

* `object ID SIZE CLASS` declares an object. At least one is required.
* `root NAME ID` binds a unique name. At most 64 roots are allowed.
* `edge RULE FROM FIELD TO` is a strong reference.

Forward references work. Decimal object IDs are 1 through 4096 and unique rule
IDs are 1 through 8192. Sizes and their sum must fit an unsigned 32-bit byte
count. Names, fields and classes contain 1 to 64 ASCII letters, digits, hyphens
or underscores. The dump reply lists counts (objects, bytes, roots and rules)
and the resolved records in ID or name order.

Append `?live` to see each object with its minimum depth or unreachable status.
Totals list live count, live bytes, unreachable count and unreachable bytes.
Queries are separated by question marks. Each uses the same immutable dump.

`weak RULE FROM FIELD TO` records a non-marking reference. `map RULE MAP KEY VALUE`
marks VALUE one round after both inputs are live. They may coincide. A cycle
through VALUE cannot supply a missing input. All rule kinds share one ID space.

`?why ID` prints one reason per necessary object in depth then ID order.
At depth zero the alphabetically first root wins. Otherwise take the lowest
rule ID at the first possible depth. Each line starts with depth and object
ID, followed by `root NAME`, `edge RULE SOURCE FIELD` or `map RULE MAP KEY`.
Use `?replay ID` followed by these lines to verify the canonical proof. A
missing or unreachable object has no proof.

`?omit NAME ...` lists the number, bytes and IDs of objects lost when those
roots disappear together. `?rank` orders single removals by decreasing bytes,
then name. For the document fixture either root alone retains the buffer.
Removing both frees 4128 bytes. In `fixtures/weak.heap`, removing doc frees 10
of 11 bytes. Run the check command with `--mutant` to check the oracle against
a temporary version that ignores the key.

`?fields` groups the chosen reasons by field, with separate root and map
groups. Each line gives count and bytes. The retained line sums all groups.

`?audit [NAME ...]` omits the named roots, runs both the full scan and the
waiting index and compares every frontier with its chosen reasons. Step zero
lists roots. The final empty step establishes closure. The two cost rows give
rounds and visits. A scan visits every rule per round, including weak links.
The index counts a visit for each distinct live input of a marking rule.

`?serial` and `?reverse` accept the same omissions as audit. Four partitions
own rules by ID modulo four. Each batches row gives the round and one
`partition=unique-inputs/proposals` pair per worker. Reverse consumes the
same batches in reverse order, including their contents, after recording
them in partition order.

`?switch A B` stops the query omitting A after its first join. A new query
omitting B rejects the old replies and a future step before applying either.
It finishes on the reused index, then reruns all roots and compares with a
fresh team. Query versions belong to one team within one snapshot.

`?limit N [NAME ...]` allows 0 to 4097 joined steps. A complete result
includes reasons, classes, fields and losses. Until a whole round produces
no new IDs the only reply is `unfinished STEPS`. This also applies to a
zero budget with no active roots. `?fault duplicate` and `?fault missing`
exercise rejection of an extra or missing receipt before any marks change.

`?scan [NAME ...]` and `?wait [NAME ...]` each return rounds, visits, live
object count, bytes, sum of depths and sum of chosen non-root rule IDs.
From stage 11 the harness times a 128-object chain and 126 shared-key
entries with two roots. Each process answers four queries (omit none, doc,
cache, both). Python times wall seconds through stdout collection. Native
and Rust run prebuilt executables. Interpreter time includes loading and
checking freshly emitted IR. Expect process startup and load noise.

Compile the Rust reader and measurement comparison independently with
`rustc --edition=2021 -O examples/programs/heaplens/reference.rs -o target/heap-rust`.
It reads the same dumps with either no queries or scan and wait queries.

From stage 12 the command also runs six passing and rejected pairs under
`controls/`. The first five use the same Rust bodies with an entry adapter
and scoped threads for the worker visitor. A shared mutable capture fails
the visitor's Fn bound. Transferring Stdout into a parallel arm fails the
valvalia authority rule. For short host slots, use `--section core`,
`--section timings` and `--section controls` in separate invocations.
The default runs every applicable section.
