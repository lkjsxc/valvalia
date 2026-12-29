# Heap Lens

Read synthetic snapshots on standard input. Run from the repository root with
VALVALIA_COMPILER set to an executable with its library beside it, and rustc
and Python 3 on PATH for comparisons.

```sh
p=examples/programs/heaplens
"$VALVALIA_COMPILER" run "$p/main.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine native --grant input --grant out < "$p/fixtures/document.heap"
python3 -B "$p/check.py" interpreter --through 4
python3 -B "$p/check.py" native --through 4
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
