/-!
# The cut of a stored shared reference: the kernel test, transcribed

The referent of a `&T` stored in parameter storage has a root of its own
(`docs/ir.md`, "A `&T` stored behind a parameter"). These definitions
transcribe the part of `src/check/kernel.vva` at a3d1f352 that decides it:
`is_prefix`, `path_overlaps` (`src/facts/scalar.vva`), `holds_reference`,
`overlaps_bound`, the first clause of `conflicts_at`, `conflicts`,
`crossed_conflicts`, `name_cut`, the end of one path of `walk_origin` as
`resolve_place` uses it, the conflict test of `access` against one loan, and
`check_external_write` for one reference.

The fragment: parameter roots, `Field` and `Deref` projections, exact sources,
no partitions, one source per holder, no links. A dereference carries the kind
of the reference it reads; the kernel takes that kind from the type of the
place (`shared_reference`). Nothing in this file is a trusted declaration.
-/

namespace Vva.ReferentCut

inductive Proj where
  | field (index : Nat)
  | deref (shared : Bool)
  deriving DecidableEq, Repr

abbrev Path := List Proj

/-- `SourceBound` with `origin.root = Root::Parameter(root)`, `exact` and no
    partitions. -/
structure SourceBound where
  root : Nat
  path : Path
  cut : Nat
  deriving DecidableEq, Repr

/-- `is_prefix`: `a.len() <= b.len() && a == &b[..a.len()]`. -/
def isPrefix (a b : Path) : Bool :=
  decide (a.length ≤ b.length) && decide (a = b.take a.length)

/-- `path_overlaps`: the first difference decides; two different fields are
    disjoint, anything else overlaps. -/
def pathOverlaps : Path → Path → Bool
  | a :: as, b :: bs =>
      if a = b then pathOverlaps as bs
      else
        match a, b with
        | .field _, .field _ => false
        | _, _ => true
  | _, _ => true

/-- `Origin::overlaps`. -/
def overlaps (a b : SourceBound) : Bool :=
  decide (a.root = b.root) && pathOverlaps a.path b.path

/-- `holds_reference`: `storage` stops short of the cut of `referent`. -/
def holdsReference (storage referent : SourceBound) : Bool :=
  decide (storage.path.length < referent.cut) && isPrefix storage.path referent.path

/-- `overlaps_bound`. With no partitions `disjoint_partitions` is false. -/
def overlapsBound (a : SourceBound) (bs : List SourceBound) : Bool :=
  bs.any (fun b => overlaps a b && !holdsReference a b && !holdsReference b a)

structure Loan where
  sources : List SourceBound
  mutable : Bool
  deriving DecidableEq, Repr

/-- `conflicts_at` without the retired footprints of the loan's parents:
    the fragment has no links. `storage` is what the access touches. -/
def conflictsAt (loan : Loan) (storage : SourceBound) (write : Bool) : Bool :=
  (write || loan.mutable) && overlapsBound storage loan.sources

/-- `conflicts`. -/
def conflicts (loan : Loan) (sources : List SourceBound) (write : Bool) : Bool :=
  sources.any (fun source => conflictsAt loan source write)

/-- `crossed_conflicts`. No source has a live link to the loan here, so every
    crossed storage is checked. -/
def crossedConflicts (loan : Loan) (crossed : List (SourceBound × SourceBound))
    (write : Bool) : Bool :=
  crossed.any (fun entry => conflictsAt loan entry.2 write)

structure Named where
  source : SourceBound
  read : Bool
  storage : Option SourceBound
  deriving DecidableEq, Repr

/-- The loop of `name_cut` from `index` on. `todo` are the projections of the
    source from `index` to its end. -/
def nameCutScan : SourceBound → Nat → Path → Bool → Option SourceBound → Named
  | source, _, [], read, storage => { source := source, read := read, storage := storage }
  | source, index, p :: rest, read, storage =>
      if p = Proj.deref true then
        if source.cut = 0 then
          nameCutScan { source with cut := index + 1 } (index + 1) rest true
            (some { root := source.root, path := source.path.take index, cut := 0 })
        else nameCutScan source (index + 1) rest true storage
      else nameCutScan source (index + 1) rest read storage

/-- `name_cut`: among the `written` trailing projections, the first
    dereference of a `&T` is the cut, unless the source already has one. -/
def nameCut (source : SourceBound) (written : Nat) : Named :=
  nameCutScan source (source.path.length - written)
    (source.path.drop (source.path.length - written)) false none

structure Resolved where
  sources : List SourceBound
  crossed : List (SourceBound × SourceBound)
  deriving DecidableEq, Repr

/-- `resolve_place` for the place `holder.* ++ rest`, where the loan of
    `holder` has the one exact source `holder`: the walk appends `rest`, which
    are the written projections, and names the cut. -/
def resolvePlace (holder : SourceBound) (rest : Path) : Resolved :=
  let named := nameCut { holder with path := holder.path ++ rest } rest.length
  { sources := [named.source]
    crossed :=
      match named.storage with
      | some storage => [(named.source, storage)]
      | none => [] }

/-- The loan a copy of a stored `&T`, or a shared borrow form through it,
    records (`resolve_copied_reference`, `resolve_shared_borrow`): the same
    source and no links. -/
def copiedSource (holder : SourceBound) (rest : Path) : SourceBound :=
  (nameCut { holder with path := holder.path ++ rest } rest.length).source

/-- The conflict test of `access` against one loan. -/
def refuses (loan : Loan) (resolved : Resolved) (write : Bool) : Bool :=
  conflicts loan resolved.sources write || crossedConflicts loan resolved.crossed write

/-- `check_external_write` for one reference written to the slot `target`
    of parameter storage. `value` are the sources of the written reference
    and `shared` is the kind of the slot. -/
def checkExternalWrite (target : SourceBound) (shared : Bool)
    (value : List SourceBound) : Bool :=
  match value with
  | [source] =>
      decide (source.root = target.root) &&
        decide (source.path = target.path ++ [Proj.deref shared])
  | _ => false

end Vva.ReferentCut
