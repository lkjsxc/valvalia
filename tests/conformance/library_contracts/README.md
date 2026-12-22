# Library contracts

Run `target/valvalia test tests/conformance/library_contracts --jobs 4`.
The duration cases pair the largest convertible inputs with their successors.
Unconditional calls fail admission with `E_CONTRACT`. The branched call reaches
the same hours guard at runtime. The other traps check an inherited Vec guard
and an inherent String guard. The trim client relies on the library's returned
view bound to discharge its own call.

## Comparing library revisions

The [client](bounds.vva) instantiates all 23 library clauses in its checked IR.
The clock reader contributes the private word decoder without reading a clock.
To compare the initial bounds with the precise ones, use the same compiler
and client for both library trees, from the repository root.

```sh
initial=$(git log -1 --format=%H --grep='^State initial call and return bounds')
work=$(mktemp -d target/library-contracts.XXXXXX)
git archive "$initial" library | tar xf - -C "$work"
casefile=tests/conformance/library_contracts/bounds.vva
target/valvalia ir "$casefile" --library-dir "$work/library" --no-store -o "$work/old.vvair"
target/valvalia ir "$casefile" --library-dir library --no-store -o "$work/new.vvair"
target/valvalia certificate "$work/new.vvair" --against "$work/old.vvair" \
    --no-store --policy --format note-json --limit 10000 >"$work/note.json"
```

The single-comparison policy leaves seven implications unproved (exit 1).
Three need transitivity from `start <= end && end <= bytes.len()` in
`net::{decimal, ipv4, ipv6}`. Both `split_off` results need nonnegativity of
the split index to recover the old upper bound from the exact difference.
The other two use Boolean results in `bytes::starts_with` and
`str::matches_bytes`. These are comparisons of two specifications. Runtime
checks of the implementations are separate.
