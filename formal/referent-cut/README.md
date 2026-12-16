# The cut of a stored shared reference

```sh
LEAN=/absolute/path/to/lean-4.19.0/bin/lean sh formal/check-referent-cut.sh
```

Lean 4.19.0 only; no compiler is needed. The runner takes a few seconds.

The referent of a `&T` stored in parameter storage has a root of its own
([docs/ir.md](../../docs/ir.md), "A `&T` stored behind a parameter"). A loan
over the storage no longer covers the referent. The paragraph gives three
facts for that. This is a model of the rule, with the links by which the
kernel excuses an access, and a proof from those facts.

## What is modeled

`ReferentCut.lean` transcribes the kernel test at a3d1f352:

- the names: `is_prefix`, `path_overlaps`, `holds_reference`,
  `overlaps_bound`, `bound_covers`;
- the links: `Parent` with `live`, `same_loan`, `covers` and `along`,
  `RetiredLoan`, `unexcused`, `covered_retired`, `prune_covered`;
- the test: `conflicts_at` with its retired branch, `conflicts`,
  `crossed_conflicts` with its excuse, and the conflict test of `access`
  against one loan;
- the walk: `name_cut`, and one step of `walk_origin` through a holder and
  the end of its path, as `resolve_place` uses them;
- `check_external_write` for one reference;
- how a loan comes by its links: `inherit_parent` with `extend_bounds`, the
  loan `Op::Borrow` records through `Loans::push`, its shared form through
  an exclusive holder (`copies_reference` refuses to copy there), and what
  `Loans::remove_place` leaves of the loans that outlive an ended one
  (`retire_parent`, `drop_parent`, `overlaps_sources`). `extend_bounds` is
  a union here; the kernel also sorts it and drops duplicates.

The runner pins the text of those 25 functions and of five blocks: three
inside `walk_origin` and `access`, and in `check_function_body` the loan a
parameter holds at entry and `Op::Borrow`. It greps four lines the model
relies on, each inside its function. A kernel change there fails the runner
until the model is transcribed again.

The fragment has parameter roots, `Field` and `Deref` projections, exact
sources and one source per holder. A dereference carries the kind of the
reference it reads; the kernel takes it from the type of the place. A holder
is named by a number.

`ReferentCutGhost.lean` is the independent side: logical cells, a memory that
says which cells hold a reference, the cell a name denotes, and which loans a
reference was derived from. The facts are statements about that memory.

| Fact | In the model |
| --- | --- |
| 1. The caller lent the storage while the stored loan was live | `Lent`: no name through a stored shared reference denotes a cell of the storage |
| 2. A callee cannot make a stored reference point elsewhere | `Stable`: every name means what it meant at entry. `body_stable` derives it from `check_external_write` |
| 3. A path that reads the stored reference reads its storage | `Touches` counts the cell of every reference an access dereferences. The test checks it through `crossed` |

## The link invariant

A link excuses. The test skips a loan when the access carries a proven live
link to its holder, and skips a retired footprint when the access carries a
proven link to the same ended loan. The proof needs to know that such a link
is true.

`Ancestry` is the history: which loans the reference in a holder was derived
from. `LinkSound` is the invariant:

- a reference descends from its own loan;
- if a link of a holder's loan is proven for the cell the holder points to,
  the reference descends from the loan the link names.

"Proven for a cell" is `Permits`: the link is definite, and `only` is empty
or one of its bounds stands for the cell (`Denotes`). The invariant is stated
about cells, as [the ancestry join](../ancestry-join/README.md) states its
own. It is asked only of a holder that points into storage. A holder that
points into a referent needs no excuse: `referent_access_untouched`.

The access theorems assume `LinkSound` of the accessing holder. For the
loans a borrow records it is proved, as follows.

## The kernel keeps the link invariant

The history moves with the program and reads no link:

- `borrowedHistory`: after a borrow through a holder, the new reference
  descends from its own loan and from every loan the reference in that
  holder descends from, and from no other;
- `endedHistory`: after a holder ends, its loan is named by the record it
  retired with, and no reference descends from a live loan of that holder.
  A loan the holder records later is another loan.

`Recorded` are the loan states the kernel reaches from the loans the
parameters hold at entry by two steps: `Op::Borrow` through a held reference,
exclusive or shared through an exclusive holder, and the end of a held
reference (`Loans::remove_place`).

- **`stepped_link_sound`.** One step of the walk keeps the invariant. Of the
  links `walk_origin` gathers through a holder and `inherit_parent` joins, a
  definite one names that holder's loan or a loan the reference in it
  descends from. The holder may carry any links, also ones a join left
  proven for some bounds only.
- **`borrow_linkSound`, `borrow_frame`.** The loan a borrow records has the
  invariant under `borrowedHistory`, and every other holder keeps it.
- **`outlive_linkSound`.** A holder that outlives an ended loan keeps the
  invariant under `endedHistory`, whether `remove_place` retires its links to
  that loan or drops them.
- **`recorded_kept`.** Every state of `Recorded` has the invariant for every
  holder. It has no live link to a holder without a loan, and no reference
  that descends from a live loan of such a holder. The last two keep a later
  loan of a holder apart from the one that ended there.
- **`recorded_access_untouched`, `recorded_write_unread`.** The two access
  theorems below for those states. They assume nothing about links.

Outside `Recorded` the invariant stays a hypothesis; "What the model does not
cover" says which steps those are.

## What is proved

The cut:

- **`cut_separation`.** The overlap the cut removes is no overlap in memory.
  If `holds_reference(a, b)`, no cell of the storage of `a` is reached from
  `b`. Facts 1 and 2 carry it.
- **`resolvePlace_wellCut`.** The typed walk keeps the cut at the first shared
  dereference of a path, and a crossed storage is a storage name.
  `holdsReference_storage` shows that `holds_reference` then says what its
  comment says.

The test with links:

- **`admitted_access_untouched`.** An access the test admits touches no cell
  that a live exclusive loan covers, unless the accessing reference descends
  from that loan. The access is a read or a write of `holder.* ++ rest`. It
  touches the cell of every reference it dereferences, the cell it ends at
  and everything reached from there.
- **`admitted_write_unread`.** A write, a move or an exclusive borrow the test
  admits changes no cell that a live loan may read, with the same exception.
  This is the side that accepts `let t = w.r; w.r = t;`.
- **`retired_access_untouched`, `retired_write_unread`.** The same for an
  ended loan whose footprint a live loan retains. The exception is a
  reference that descends from the live loan or from the ended one.
- **`pruned_access_untouched`, `pruned_write_unread`.** The loop rule keeps
  the restriction it drops. After `prune_covered` has removed a retired link,
  the carrier's own sources stand in for its footprint.
- **`unlinked_access_untouched`, `unlinked_write_unread`.** With no links on
  the accessing holder the exception is empty. These are the statements the
  model had before it had links.
- **`external_write_same`, `body_stable`, `body_access_untouched`.** A
  reference write that `check_external_write` accepts writes back what the
  slot already holds, so fact 2 is a consequence of the kernel check.

Covering in memory:

- **`boundCovers_sound`.** `bound_covers` is containment: what the inner
  bound stands for, the outer bound stands for. The cut is what makes it so.
- **`covers_permits`.** A link that `Parent::covers` calls proven for a source
  is proven for every cell the source stands for.
- **`coveredRetired_inside`.** A retired link that `covered_retired` prunes
  has its footprint inside the carrier's own sources, held as strongly.

Every result depends on `propext` and `Quot.sound` at most.

## What the three facts do not carry

The proof needs four things the paragraph in `docs/ir.md` does not name.
None is a defect of the kernel rule.

- **`Unique`: exclusive storage is a tree.** Each cell of the storage has one
  name that crosses no shared dereference. Prefix overlap rested on this
  before the cut, and the cut does not change it. `cut_separation` does not
  use `Unique`; the access theorems do, for names that both stay in the
  storage.
- **An exclusive loan and a write name storage.** Their path crosses no shared
  dereference. velvalia's typing refuses the rest; the model takes it as a
  hypothesis (`gOwned`, `kOwned`, `target`).
- **`WellCut`: the cut is the first shared dereference.** The model proves it
  is kept by `resolve_place` and assumes it of each loan's sources.
- **`LinkSound`**, for loans that `Recorded` does not reach. See above.

## `bound_covers` before a3d1f352

a3d1f352 put the cut into `bound_covers`. Before it, `Parent::covers` had the
cut spelled out and `covered_retired` alone used the text without it. The
model answers what that text could do.

- **It admitted nothing wrong in this fragment.**
  `old_pruned_access_untouched` and `old_pruned_write_unread` are the two
  loop rule theorems for the old text. The two texts differ only where the
  footprint is inside a referent (`old_text_agrees_on_storage`). An exclusive
  loan names storage, and a write changes storage only, so no access that
  could conflict with such a footprint exists.
- **Its reason was false.** The loop rule says an accessor meets the
  carrier's own sources instead. `old_text_uncovered`: the old text says
  `*w` covers `*w.r`, and the referent is no cell of `*w`.
  `old_text_prunes_referent` is a link the old text dropped and the new text
  keeps.
- **It rested on typing, and the new text does not.**
  `old_text_untyped_control` drops the hypothesis that an exclusive loan
  names storage: an ended exclusive loan on `*w.r`. The old text prunes its
  link and the test then admits a read of `*w.r`; with the cut the test
  refuses. No program has such a loan. A guard holds a shared loan, and the
  borrow word supplies its exclusion.
- **The excuse needs the cut for the same reason.** `old_covers_unpermitted`:
  read with the old text, a link proven for `*w` alone would count as proven
  for `*w.r`, which none of its bounds stands for. No kernel had that reading.

## Controls

`ReferentCutControls.lean` has one parameter `w: &mut W` with
`W { r: &T, x }`. Each control drops one thing, keeps the rest, and shows an
access the test admits that touches a cell a loan covers.

| Theorem | Dropped | Program |
| --- | --- | --- |
| `fact1_countermodel` | fact 1: `w.r` points at `w.x` | `let t = w.r; let e = &mut *w;` and a read of `*t`. `fact1_old_rule_refuses`: the rule before the cut refused it |
| `fact1_write_countermodel` | fact 1 | the callee of `origin_parameter_self_reference`: `let t = w.r; w.x = 5;` and a read of `*t` |
| `fact2_countermodel` | fact 2: the body stored `&w.x` in `w.r`, which `check_external_write` refuses | a copy made after the write, read beside `let e = &mut *w` |
| `fact3_counterexample` | fact 3: the test without `crossed` | `let e = &mut w.r; let x = w.r.a;` (`origin_parameter_storage_reborrowed`). The full test refuses it by the crossed storage `w.r` alone |
| `link_countermodel` | the link invariant: a proven link to `e` on a reference that was not borrowed through `e` | a read of `w.x` through that reference beside `let e = &mut *w` |
| `retired_counterexample` | the retired branch of `conflicts_at` | `let k = &mut *w; let g = &mut k.x;`, `k` ends, and `w.r` is read through `w`. The full test refuses it by the footprint of `k` alone |
| `stale_link_countermodel` | `retire_parent` at the end of a holder: the link of `g` to the ended `k` stays live | `let k = &mut *w; let g = &mut k.x;`, `k` ends, `let e = &mut *w` takes its holder, and `*g` is written. The link now names `e`. With the link retired, as the kernel leaves it, the test refuses the write |

The positives show the theorems are not vacuous.

- `copy_reborrow_admitted` and `storage_write_admitted` are accesses the cut
  admits and the rule before it refused.
- `reborrow_admitted` is `let f = &mut e.x` written beside `e`: the link
  excuses it, and `reborrow_descends` is the theorem saying `f` descends from
  `e`.
- `sibling_excused` is a write through one of two references that outlive the
  `k` they were borrowed through. The link each keeps to the ended loan
  excuses it. A footprint that names no ended loan, as a copied shared
  reference leaves, excuses nothing.
- `loop_rule_prunes` is a link the loop rule drops, with the read it still
  refuses.
- `borrow_records` and `finish_records`: the holders the controls write by
  hand are the ones the modeled `Op::Borrow` and `remove_place` record.
  `reuse_recorded` is the program of `stale_link_countermodel` with the
  kernel's links as a state of `Recorded`, and `reuse_history` its history.

The runner also has Lean refute 18 weakened readings.

## What the model does not cover

- **Other ways a loan comes by links.** `Recorded` has `Op::Borrow` and the
  end of a holder. Joins (`join_parents`, `only` after a join,
  `vacuous_parents`), moves and copies of a reference (`carried_provenance`,
  `rebase_parents`), calls, `ViewRange` and `DisjointMut` are outside.
  `stepped_link_sound` takes any links on the holder it steps through, so a
  step through a one-source holder after a join is covered once the join is
  shown to keep the invariant.
- **A shared borrow through a shared holder.** The kernel copies the
  reference, and the new loan keeps the copied loan's footprint as a retired
  link with no instruction. That link names no loan: two borrows may share
  the name. The kernel never takes it as an excuse, but `LinkSound` as
  stated asks a descent of every proven link. To cover this borrow, the
  invariant must be asked only of links that can excuse, or the history
  must count such a footprint.
- **That a destination holds no loan.** `Recorded.borrow` asks it. `put`
  refuses a destination that may own a value, and a local ends through
  `forget`, which ends its loans. The runner binds those lines; the model
  does not derive the fact from them. `stale_link_countermodel` is what a
  loan recorded under a live link would cost.
- **One record, one ended loan.** `endedHistory` names an ended loan by its
  holder and its record. Two loans that ended with one record would share
  the name. On one path an instruction ends a holder's loan once; for loops
  the kernel's reason is the comment on `RetiredLoan`, and loops are outside.
- **What a descent licenses.** The theorems end at "the reference descends
  from that loan". That a descendant may use what its ancestor covers is the
  borrow discipline itself; nothing here relates it to the interpreter.
- **A retained loan in memory.** An ended loan that a live reference retains
  still covers its cells. That is the kernel's rule (`RetiredLoan`), and the
  model takes it as the meaning of a retired link. It does not derive the
  rule from memory.
- **Several sources.** One source per holder, so the links of an access have
  an empty `only` and `covers` is decided where `along` asks it of the
  loan's source.
- **The rest of `access`.** The candidate index, which only skips loans on
  other roots; the "uses reference storage frozen by" check and the view
  owner check, which concern local roots; `loan_active`; `loan_use`.
- **The walk.** `walk_origin` is modeled for one step through one holder with
  one exact source. Chains of local holders, a reference that
  `copies_reference` copies, the cycle guard and absent references are
  outside. The model has the source a copy
  takes (`copiedSource`) and not the choice to drop its links.
- **Other source forms.** Inexact call bounds, partitions, `Index` and
  `VariantField` projections, and `Root::Local` and `Root::Static`.
- **Interior mutability.** Cells and guards. The borrow word separates them
  at run time, not this rule.
- **A parameter lent shared.** For `w: &W` fact 1 need not hold: `w.r` may
  point into `*w`. The rule is then safe because no exclusive loan or write of
  that storage exists, which the model does not show. Every root of the model
  is storage the caller lent exclusively or moved in.
- **The caller's side of fact 1.** `Lent` is a hypothesis about the entry
  memory. The conformance cases `origin_parameter_self_reference` and
  `origin_parameter_caller_exclusive` pin the caller's refusals; nothing here
  derives `Lent` from them. `Lent` covers everything reached from the
  referent, and the pinned cases cover the referent itself.
- **Fact 2 beyond one reference.** `Body` has writes of a single reference
  into parameter storage. Aggregate values, a write that clears a leaf, calls
  and intrinsics are outside. A contract that lets a callee replace a stored
  reference would end fact 2 and with it this proof.
- **The untyped walk.** `resolve_origin` names no cut. That no loan takes its
  sources from it is read from the kernel, not proved.
- **Scoped effects, control flow and the engines.** `state.effects.check`,
  joins and loops, and any relation between the ghost memory and the
  interpreter or the native code.
