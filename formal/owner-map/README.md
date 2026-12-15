# A measured Owner destructor map across a unit boundary

Run this optional proof from the repository root on Linux x86-64 with Lean 4.19.0.

```sh
LEAN=/absolute/path/to/lean-4.19.0/bin/lean sh formal/check-owner-map.sh
```

[The runner](../check-owner-map.sh) pins the stored compiler, the
[authority harness](../../tests/fixtures/authority_ceiling.vva) and
[drop_contract.vvair](../../tests/fixtures/authority_ceiling/drop_contract.vvair).
It stages the harness closure in a private directory and adds one call
after the whole-program cleanup control. It appends the unit recorder from
[the File measurement](../file-link/capture.vva), up to `capture_split`,
and [the Owner recorder](capture.vva). The original checks still run.
The native and interpreted captures must agree byte for byte.
[QuoteIR](../QuoteIR.lean) quotes all 166 LF-terminated rows. The proof
build uses only the listed modules and Lean's bundled `Init`, with the
source policy, dependency check, kernel sweep and named axiom audit.
[The File measurement](../file-link/README.md) and its runner are unchanged.

## What the measurement fixes

The recorder splits the fixture into a provider that defines
`provider::drop` and an app that imports it. The app also defines
`app::decoy`, a local function with the provider's body, signature,
declared ceiling and rows. Type and function slots are renumbered
independently. Projection restores the provider's type order and sorts
function symbols.

| Table | Owner | OwnerRef | Functions in slot order | Registration |
| --- | --- | --- | --- | --- |
| provider local and public | t7 | t8 | `provider::drop` | `destructor 7 0` |
| app local, accepted | t8 | t7 | `app::decoy`, `provider::drop` stub, `app::dispose` | `destructor 8 1` |
| app public | t7 | t8 | `app::decoy`, `app::dispose`, `provider::drop` | `destructor 7 2` |
| app local, refused | t8 | t7 | the same three functions | `destructor 8 0` |

The import map sends provider t7 to app t8, t8 to t7 and public f0 to
local f1. The two app candidates differ in one number. Before the split,
the recorder checks both registrations as whole programs with all bodies
present: each passes, with raw rows empty, empty and `stdout_write`.
`check_unit` admits the first candidate and refuses the second with
exactly one problem, recorded as
`refused E_UNIT 0/1:1 imported destructor was omitted, replaced or newly introduced`.

## What the proof checks

[OwnerMap](../OwnerMap.lean) states the obligation for one mapped
interface. `Preserved` requires valid tables, a total injective map in
each index space and, for every mapped type pair, that the destination
registers exactly the translated function. A destructor whose function
has no translation fails. `registered` and `absent` are the two
consequences for a mapped type with and without a destructor.

[OwnerMapFixture](../OwnerMapFixture.lean) rebuilds the complete capture
from its tables and proves it equal to the measurement (`measured`). An
independent reader then recovers the five programs, both projections and
the import map from the rows (`decoded`). `operands` follows the drop in
`app::dispose` to the Owner slot, its registration and the receiver type
in both candidates, and shows that they share types and bodies.
`projections` checks the same obligation for both local-to-public
projections. `pair` runs the map check on the two parsed candidates: the
first passes and the second fails, although its tables and map are
otherwise valid. `single_target` covers every function index at the
Owner slot. `only_registration` covers every destructor list: for this
interface and map the only admissible list is `[(8, 1)]`, so an omitted,
replaced or added registration fails. The runner also demands the
specific Lean failure for the claim that the stand-in passes.

[OwnerMapLink](../OwnerMapLink.lean) keeps this apart from effects.
`same_row` shows that the two functions have equal signatures, ceilings
and rows, that both app graphs carry the same rows, and that the ordinary
effect check and linker accept the stand-in graph. `results` admits the
intended candidate through the map check, both projections and the
linker, and returns nothing for the stand-in. For the admitted image,
`linked` proves that the Owner cleanup edge names the import stub, that
the stub resolves only to the provider definition and never to the
decoy, and that the provider publication and the re-export survive.
The provider body drops only a borrowed receiver, so the closed trace is
empty (`closed_trace`). At the open app boundary the `stdout_write`
charge comes from the imported contract (`open_charge`).

## Limits and trusted assumptions

- The input files and stable staging, the pinned compiler, the harness
  and its fixed authentication keys.
- The checked-unit accessors and canonical IR printing. The refused
  candidate is printed from the value later passed to `check_unit`.
- Quotation, hashing and the selected Lean kernel with `propext` and
  `Quot.sound`.
- `Preserved` is an authored model of the destructor loop in
  `check_unit`. It agrees with production at the two measured points.
  Production was measured only for the replaced registration. The
  omitted and added cases are results about the model.
- The map must be total here. Production imports may be selective.
- The reader uses the section offsets of this capture.
- The effect graphs are authored from the parsed route. Their contracts
  and rows enter the capture equality through shared definitions. The
  signature tokens assume the common public type order.

This is a fixed correspondence check for one split. It proves neither
general extraction nor production checker correctness. It establishes
no dynamic reachability, destructor invocation, count or order, trap
state, runtime behavior, ISA, ABI or native refinement.

A next witness can record the omitted registration, an untranslated
destructor function and two imports with conflicting destructor claims
as production refusals beside their model results.
