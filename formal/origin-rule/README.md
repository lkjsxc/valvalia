# The root rule for `resolve_origin`, decided before it enters the checker

```sh
LEAN=/absolute/path/to/lean-4.19.0/bin/lean sh formal/check-origin-rule.sh
```

This changes no checker code. It records what the production checker does today on
the programs that define the rule, and decides the rule's open points in a model.

## The rule under review

`resolve_origin` (`src/check/kernel.vva:909-996`) links a borrow to every holder it
dereferences. For `&(*s).items[0]`, with `s: &mut It` and `items: &[T]`, the item is
linked to `s` and to the storage of `it.items`, although it lives in the slice.
The proposal: when a shared borrow steps through a holder whose stored reference is
shared and copyable at that instruction, continue from that loan's own sources and
parents, discard the links gathered before it, and add no link for the holder.

## Baseline matrix

The stored seed checks 14 programs in [spec/](spec). Each `.expect` is the exact
standard error; an empty file means accepted.

| Program | Today | Under the rule as written |
| --- | --- | --- |
| `gap-direct` | refused at 4:13 | accepted (the intended change) |
| `gap-copy`, `overwrite-direct`, `overwrite-copy`, `sibling-plain`, `sibling-direct-quiet` | accepted | unchanged |
| `stored-mut`, `stored-mut-outlive`, `guard`, `holder-borrowed`, `referent-dead`, `referent-mutated` | refused | must stay refused with the same text |
| `sibling-copy` | refused at 6:5 | refused, no change |
| `sibling-direct` | refused at 6:5 | **accepted unless the patch keeps a footprint** |

The runner also quotes five instructions of `gap-copy` and two of
`sibling-direct-quiet` from the IR the checker admitted. Refused programs emit no
IR, so `gap-direct` and `stored-mut` are bound by their diagnostics only.

## What the model decides

`formal/OriginRule.lean` imports the Slice 1 ancestry model unchanged
(`AncestryJoin`, `AncestryGhost`, pinned by hash to the unlanded commit `71c7dc4d`).

1. **Reduction.** `rule_step_shared`, `copy_step` and `rule_forgets_path` hold for
   every state: the rule's step and the copy form's step run the same continuation,
   seeded with nothing and with the one link to the temporary. `gap_rule_is_copy_form`
   computes both rows for the quoted borrow.
2. **Exclusive holder.** `rule_step_exclusive` and `stored_mut_rule_keeps_link`: the
   rule changes nothing there, and `no_copy_form_for_exclusive` shows there is no
   copy form to reduce to. `exclusive_holder_refuted`: the unlinked item's first use
   is refused beside its own lender. The runner requires the kernel to refute the
   two opposite claims. In the store, `exclusive_holder_writes_item` gives the write
   that an untied item would observe, and `shared_holder_cannot_write` shows a shared
   holder offers none.
3. **The dropped link is not vacuous.** `dropped_link_not_vacuous`: when the copied
   reference ends, today's item keeps that reference's whole footprint and a write to
   a sibling field is refused; the rule's item is bounded by its own field. The seed
   confirms it: `sibling-copy` and `sibling-direct` are refused, `sibling-plain` is
   accepted. So the rule accepts strictly more than the copy form. The write cannot
   reach the item (`item_survives_holder_write`), so accepting it is sound in this
   store, but it is a second change of verdict and the patch must choose it openly.
4. **Termination.** In this fragment each step consumes one dereference, so `walk`
   is structural and needs no guard. Where a loan source contains a dereference,
   `unguarded_cycle_never_ends` shows that discarding the links, which are the cycle
   guard, loops for every fuel, and `guarded_cycle_ends` shows a kept visited set ends it.
5. **Outer effects.** Not modelled. `scoped::Effects::check` skips an effect the
   access holds, so effects are permissions and dropping the outer ones can only
   refuse more. Equality with the copy form needs them dropped. This is a reading of
   `src/check/kernel/scoped.vva:167-200`, not a theorem.

## Trusted assumptions and limits

- The model is hand-written from the kernel text. No theorem relates `walk`,
  `useRefused`, `endLink` or `writeRefused` to the production functions.
- Places are field paths of local roots; an index is written as a field. No
  partitions, joins of several sources in one borrow, enum activity, calls or guards.
  The `guard` row is pinned by the seed only.
- No patched kernel was run. The third column of the matrix is the model's
  prediction, and misapplying the rule to `&mut` is predicted to leave the verdict
  of `stored-mut` refused with the same text. Only exact messages on
  `stored-mut-outlive` and `guard` can detect that mistake in a patch.
- `Parent::covers` after a join is outside this slice.
