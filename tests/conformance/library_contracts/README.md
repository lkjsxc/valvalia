# Library contracts

Run `target/valvalia test tests/conformance/library_contracts --jobs 4`.
The duration cases pair the largest convertible inputs with their successors.
Unconditional calls fail admission with `E_CONTRACT`. The branched call reaches
the same hours guard at runtime. An out-of-range split checks the guard inherited
from the Vec trait. The trim client relies on the library's returned view
bound to discharge its own call.

## Changes to private helper behavior

- Reading an eight-byte word at offset 1 in an eight-byte buffer previously
  trapped on the last byte access (`R0003`). Now `io::word` rejects that
  offset at entry (`R0009`).
- Parsing `b"7"` with the reversed range `1..0` previously returned `Some(0)`.
  Now `net::decimal` rejects that range at entry (`R0009`).

No existing caller passes either input. Run
`bash tools/spec-contracts-test.sh target/valvalia` for the
[regression cases](../../fixtures/library_contracts/) and valid inputs.
The suite copies both private definitions with their guards into each case
and runs both engines with debug assertions off.

## Comparing library revisions

The [client](bounds.vva) instantiates all 16 library clauses in its checked IR.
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

The single-comparison policy leaves six implications unproved (exit 1).
Three need transitivity from `start <= end && end <= bytes.len()` in
`net::{decimal, ipv4, ipv6}`. For `Vec::split_off`, recovering the old upper
bound from the exact difference needs the split index to be nonnegative.
The other two use Boolean results in `bytes::starts_with` and
`str::matches_bytes`. These are comparisons of two specifications. Runtime
checks of the implementations are separate.
