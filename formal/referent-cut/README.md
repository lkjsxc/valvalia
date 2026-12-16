# The cut of a stored shared reference

```sh
LEAN=/absolute/path/to/lean-4.19.0/bin/lean sh formal/check-referent-cut.sh
```

Lean 4.19.0 only; no compiler is needed. The runner takes a few seconds.

The referent of a `&T` stored in parameter storage has a root of its own
([docs/ir.md](../../docs/ir.md), "A `&T` stored behind a parameter"). A loan
over the storage no longer covers the referent. The paragraph gives three
facts for that. This is a model of the rule and a proof from those facts.

## What is modeled

`ReferentCut.lean` transcribes the kernel test at a3d1f352: `is_prefix`,
`path_overlaps`, `holds_reference`, `overlaps_bound`, the first clause of
`conflicts_at`, `conflicts`, `crossed_conflicts`, `name_cut`, the end of one
path of `walk_origin` as `resolve_place` uses it, the conflict test of `access`
against one loan, and `check_external_write` for one reference. The runner
pins the text of those nine functions and the five lines that call them, so a
kernel change fails the runner until the model is transcribed again.

The fragment has parameter roots, `Field` and `Deref` projections, exact
sources and one source per holder. A dereference carries the kind of the
reference it reads; the kernel takes it from the type of the place.

`ReferentCutGhost.lean` is the independent side: logical cells, a memory that
says which cells hold a reference, and the cell a name denotes. The facts are
statements about that memory.

| Fact | In the model |
| --- | --- |
| 1. The caller lent the storage while the stored loan was live | `Lent`: no name through a stored shared reference denotes a cell of the storage |
| 2. A callee cannot make a stored reference point elsewhere | `Stable`: every name means what it meant at entry. `body_stable` derives it from `check_external_write` |
| 3. A path that reads the stored reference reads its storage | `Touches` counts the cell of every reference an access dereferences. The test checks it through `crossed` |

## What is proved

- **`cut_separation`.** The overlap the cut removes is no overlap in memory.
  If `holds_reference(a, b)`, no cell of the storage of `a` is reached from
  `b`. Facts 1 and 2 carry it.
- **`admitted_access_untouched`.** An access the test admits touches no cell
  that a live exclusive loan covers. The access is a read or a write of
  `holder.* ++ rest`. It touches the cell of every reference it dereferences,
  the cell it ends at and everything reached from there.
- **`admitted_write_unread`.** A write, a move or an exclusive borrow the test
  admits changes no cell that a live shared loan may read. This is the side
  that accepts `let t = w.r; w.r = t;`.
- **`external_write_same`, `body_stable`, `body_access_untouched`.** A
  reference write that `check_external_write` accepts writes back what the
  slot already holds, so fact 2 is a consequence of the kernel check, and the
  access theorem holds in every memory such a body reaches.
- **`resolvePlace_wellCut`.** The typed walk keeps the cut at the first shared
  dereference of a path, and a crossed storage is a storage name.
  `holdsReference_storage` shows that `holds_reference` then says what its
  comment says.

Every result depends on `propext` and `Quot.sound` at most.

## What the three facts do not carry

The proof needs three things the paragraph in `docs/ir.md` does not name.
None is a defect of the kernel rule.

- **`Unique`: exclusive storage is a tree.** Each cell of the storage has one
  name that crosses no shared dereference. Prefix overlap rested on this
  before the cut, and the cut does not change it. The three facts are about
  the removed overlap only. `cut_separation` does not use `Unique`; the two
  access theorems do, for names that both stay in the storage.
- **An exclusive loan and a write name storage.** Their path crosses no shared
  dereference. velvalia's typing refuses the rest; the model takes it as a
  hypothesis (`gOwned`, `target`).
- **`WellCut`: the cut is the first shared dereference.** The model proves it
  is kept by `resolve_place` and assumes it of the holder's source.

## Controls

`ReferentCutControls.lean` has one parameter `w: &mut W` with
`W { r: &T, x }`. Each control drops one fact, keeps the others, and shows an
access the test admits that touches a cell an exclusive loan covers.

| Theorem | Dropped | Program |
| --- | --- | --- |
| `fact1_countermodel` | fact 1: `w.r` points at `w.x` | `let t = w.r; let e = &mut *w;` and a read of `*t`. `fact1_old_rule_refuses`: the rule before the cut refused it |
| `fact1_write_countermodel` | fact 1 | the callee of `origin_parameter_self_reference`: `let t = w.r; w.x = 5;` and a read of `*t` |
| `fact2_countermodel` | fact 2: the body stored `&w.x` in `w.r`, which `check_external_write` refuses | a copy made after the write, read beside `let e = &mut *w` |
| `fact3_counterexample` | fact 3: the test without `crossed` | `let e = &mut w.r; let x = w.r.a;` (`origin_parameter_storage_reborrowed`). The full test refuses it by the crossed storage `w.r` alone |

The positives show the theorems are not vacuous. `copy_reborrow_admitted` and
`storage_write_admitted` are accesses the cut admits and the rule before it
refused; `copy_reborrow_untouched` and `storage_write_unread` apply the
theorems to them. The runner also has Lean refute five weakened readings.

## What the model does not cover

- **Links.** Loans have no parents here. `Parent::covers` and `bound_covers`
  with the cut, `unexcused`, the excuse clause of `crossed_conflicts`, the
  retired footprints in `conflicts_at` and `covered_retired`, and the "uses
  reference storage frozen by" check are outside the model.
- **The walk.** `walk_origin` is modeled for one holder with one exact source.
  Several sources, chains of local holders, `copies_reference`, the cycle
  guard and absent references are outside. The model has the source a copy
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
