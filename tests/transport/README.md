# Disjoint return contracts

A function can expose two mutable result leaves derived from one exclusive input:

```rust
fn split_pair_mut<'a>(values: &'a mut [i64], i: usize, j: usize)
    -> (&'a mut i64, &'a mut i64)
{
    values.disjoint_mut(i, j)
}
```

The ordinary signature selects one exclusive input through its lifetime. No new
source annotation is needed. A producer emits only a candidate relation; the
independent checker verifies separation for every possible pair of actual returned
bounds at every normal return, using ordinary disjoint fields or private
partitions. The caller instantiates fresh partition edges on its actual input provenance. No callee partition ID crosses
the interface. Generic helpers, inherent and trait methods, named view structs, forwarded
or reversed pairs and independently proved early returns use the same rule.

## Reproduction

```sh
VALVALIA_GATE_JOBS=4 sh tools/bootstrap.sh
bash tools/transport-test.sh target/valvalia
VALVALIA_GATE_JOBS=4 bash tools/disjoint-loans-test.sh target/valvalia
VALVALIA_CENSUS_COMPILER=target/valvalia bash tests/gap-census/reproduce.sh
```

`transport-test.sh` is part of the hosted native gate. It first verifies every
static refusal without executing any refused fixture, then exercises check,
build, native run and independent-interpreter run, then checks both engines with
inline limit 64 in both debug modes. It also builds a fixture
against the real checker and runs authenticated source-unit changes.
`VALVALIA_TRANSPORT_OUT` selects the retained log directory;
`VALVALIA_TRANSPORT_TIMEOUT` selects the public-route watchdog in seconds.

| Obligation | Deciding control |
| --- | --- |
| Prior expressiveness boundary | The existing `disjoint_loans/opaque_pair_return` passes unchanged and returns 42. `plain_signature`, `elided` and `selected_lifetime` cover signature binding; `ambiguous_input` retains the multiple-input refusal. Carried-input and outlives-alternative declaration controls preserve the previous conservative signatures. |
| Groups and payloads | `triple` and `optional_triple` carry three leaves, `enum_contract`, `optional_*` and `variant_groups` carry leaves in enum payloads. Every two leaves that can exist together are compared: `triple_outer_overlap` overlaps only in the first and third leaf, `optional_branch_overlap` and `second_variant_overlap` only in a payload. `joined_payload` returns the same halves in either order. |
| Owner/lifetime binding | `wrong_owner`, `wrong_lifetime`, `escape_local`, and one-leaf-live owner accesses refuse. |
| Trait calls | `trait_pair` exercises the declared path, generic dispatch and an erased receiver. `trait_default` borrows fields below another method result. `trait_mixed` checks two witnesses with opposite field order. The `reject_trait_*` cases retain the alias, owner and second-call refusals. |
| Dynamic contracts | `raw_slot_partial` uses an incomplete group. `raw_slot_unproved` supplies an implementation with only bounds. Both refuse `E_DYN`. `raw_shared_group` checks the limit on shared leaves. |
| Branches and recurrence | Independently checked return branches pass. Overlapping branch selection, recursive owner refresh and retained fixed-region refresh refuse. Completed-loan iterations pass. |
| Untrusted summaries | Raw malformed/mixed/duplicate pair declarations refuse `E_SEPARATION`, and so do leaves that never exist together (`raw_exclusive_variants`). `raw_forged_summary` cannot use a return declaration to license ordinary overlapping dynamic borrows. |
| Serialization | `transport_core.vva` round-trips valid text, program/function binary, and malformed flag combinations through the real decoder and checker. |
| Authenticated imports | The core fixture rejects forged and stale imported signatures with `E_UNIT`. Source units reuse a caller after an in-contract body edit; widening its selected lifetime or changing the body to overlap refuses before replacing the previous image. |
| Execution/ownership | Both engines preserve 42 through direct, generic, recursive and forwarded calls. `drop_order` expects `BACD`, showing exact old/replacement owner cleanup across a helper return. |
| Dynamic guards | Equal indices still trap R0003; transported contracts do not discharge runtime bounds or inequality checks. |

The transport census adds `opaque-pair-return` and keeps the original corpus
sources. On the successor queue, outcomes inherited from earlier compiler
changes are recorded in the [current census replay](../gap-census/README.md).

## Trust boundary and limits

The new trusted rule is in `src/check/kernel/separation.vva`. It uses only IR
data and existing independent checker provenance. Ordinary syntax and resolution
remain unchanged. Elaboration proposes the relation from lifetime-selected
leaves. Independent body checking establishes it. The interpreter also checks
that the witness supplies every separation promised by its interface. Native
execution uses the existing split operation.

Two or more reference leaves share one exclusive input leaf. At most one output
may be shared. Result paths use struct fields and enum payloads. A branch join that
loses pair correlation can still refuse even when separate early returns would
pass. Ambiguous source inputs still receive no separation claim.
Other return origins keep their existing conservative behavior.

## Generalization design note

Multiple groups in one result would need explicit parent/input binding and a
checked identity model; neither a producer-assigned group name nor a group
length proves separation.

Range splitting additionally needs a checked footprint relation, including
empty ranges and nested subdivisions. The existing element operation does not
prove arbitrary arithmetic separation. A dedicated checked range operation or
a validated interval proof can supply the common separating ancestor.
