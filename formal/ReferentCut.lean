/-!
# The cut of a stored shared reference: the kernel test, transcribed

The referent of a `&T` stored in parameter storage has a root of its own
(`docs/ir.md`, "A `&T` stored behind a parameter"). These definitions
transcribe the part of `src/check/kernel.vva` at a3d1f352 that decides it:
`is_prefix`, `path_overlaps` (`src/facts/scalar.vva`), `holds_reference`,
`overlaps_bound`, `bound_covers`, the links of a loan (`Parent` with `live`,
`same_loan`, `covers` and `along`), `unexcused`, `covered_retired`,
`prune_covered`, `conflicts_at`, `conflicts`, `crossed_conflicts`, `name_cut`,
one step of `walk_origin` through a holder and the end of its path as
`resolve_place` uses them, the conflict test of `access` against one loan, and
`check_external_write` for one reference.

How a loan comes by its links is transcribed too: `inherit_parent` with
`extend_bounds`, the loan `Op::Borrow` records through `Loans::push`, and what
`Loans::remove_place` leaves of the loans that outlive an ended one
(`retire_parent`, `drop_parent`, `overlaps_sources`).

The fragment: parameter roots, `Field` and `Deref` projections, exact sources,
no partitions, one source per holder. A dereference carries the kind of the
reference it reads; the kernel takes that kind from the type of the place
(`shared_reference`). A holder is a place of the function; the model names it
by a number. Nothing in this file is a trusted declaration.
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

/-- `bound_covers`. With no partitions its last two clauses hold. Storage
    that holds a stored shared reference does not cover the referent. -/
def boundCovers (outer inner : SourceBound) : Bool :=
  decide (outer.root = inner.root) && isPrefix outer.path inner.path &&
    !holdsReference outer inner

/-- `RetiredLoan`: what an ended loan retired with. A footprint that a shared
    borrow copied names no ended loan and has no instruction. -/
structure RetiredLoan where
  instruction : Option Nat
  sources : List SourceBound
  mutable : Bool
  deriving DecidableEq, Repr

/-- `Parent`: a link of a loan to the loan it was derived through. -/
structure Parent where
  holder : Nat
  retired : Option RetiredLoan
  definite : Bool
  only : List SourceBound
  deriving DecidableEq, Repr

/-- `Parent::live`. -/
def Parent.live (p : Parent) (holder : Nat) : Bool :=
  p.retired.isNone && decide (p.holder = holder)

/-- `Parent::same_loan`. -/
def Parent.sameLoan (p other : Parent) : Bool :=
  decide (p.holder = other.holder) && decide (p.retired = other.retired)

/-- `Parent::covers`: the link is proven for `source`. -/
def Parent.covers (p : Parent) (source : SourceBound) : Bool :=
  p.definite && (p.only.isEmpty || p.only.any (fun bound => boundCovers bound source))

/-- `Parent::along`: the link specialized to one source of its carrier. -/
def Parent.along (p : Parent) (source : SourceBound) : Parent :=
  { p with definite := p.covers source, only := [] }

/-- `extend_bounds`. The kernel also sorts the result and drops adjacent
    duplicates, so that equal sets of bounds are equal lists. The readers
    modeled here ask only which bounds are in it. -/
def extendBounds (bounds more : List SourceBound) : List SourceBound := bounds ++ more

/-- The body of `inherit_parent` for the link `joined` to the same loan: the
    merged link is proven where either was. -/
def mergeLink (joined parent : Parent) : Parent :=
  { joined with
    only :=
      if !joined.definite || (parent.definite && parent.only.isEmpty) then parent.only
      else if parent.definite && !joined.only.isEmpty then extendBounds joined.only parent.only
      else joined.only
    definite := joined.definite || parent.definite }

/-- `inherit_parent`: along one path any proven link grants access. The link
    joins the first link to the same loan, or is added. -/
def inheritParent : List Parent → Parent → List Parent
  | [], parent => [parent]
  | first :: rest, parent =>
      if first.sameLoan parent then mergeLink first parent :: rest
      else first :: inheritParent rest parent

/-- `unexcused`: the sources no proven live link to `holder` excuses. -/
def unexcused (parents : List Parent) (holder : Nat) (sources : List SourceBound) :
    List SourceBound :=
  sources.filter (fun source => !parents.any (fun p => p.live holder && p.covers source))

structure Loan where
  holder : Nat
  sources : List SourceBound
  mutable : Bool
  parents : List Parent
  deriving DecidableEq, Repr

/-- `covered_retired`: the footprint of a retired link lies inside the
    carrier's own sources, held at least as strongly. -/
def coveredRetired (loan : Loan) (parent : Parent) : Bool :=
  match parent.retired with
  | some old =>
      (loan.mutable || !old.mutable) &&
        old.sources.all (fun inner => loan.sources.any (fun outer => boundCovers outer inner))
  | none => false

/-- `prune_covered`, which `Loans::push` applies to every loan it records. -/
def pruneCovered (loan : Loan) : Loan :=
  { loan with parents := loan.parents.filter (fun parent => !coveredRetired loan parent) }

/-- What a loan retires with when it ends at `instruction`. -/
def Loan.record (loan : Loan) (instruction : Nat) : RetiredLoan :=
  { instruction := some instruction, sources := loan.sources, mutable := loan.mutable }

/-- `retire_parent`: every live link to the holder of the ended `loan` names
    from now on what that loan retired with. -/
def retireParent (parents : List Parent) (loan : Loan) (instruction : Nat) : List Parent :=
  parents.map (fun p =>
    if p.live loan.holder then { p with retired := some (loan.record instruction) } else p)

/-- `drop_parent`. -/
def dropParent (parents : List Parent) (holder : Nat) : List Parent :=
  parents.filter (fun p => !p.live holder)

/-- `overlaps_sources`. -/
def overlapsSources (a b : List SourceBound) : Bool :=
  a.any (fun source => overlapsBound source b)

/-- What `Loans::remove_place` leaves of the loan `child` when the loan `old`
    ends at `instruction`. It visits the loans with a live link into the
    ended local. Where the ended loan was exclusive or its sources overlap
    the child's, the child's live links to it are retired; otherwise they are
    dropped. `Loans::push` prunes what it records again. -/
def endChild (old : Loan) (instruction : Nat) (child : Loan) : Loan :=
  if child.parents.any (fun p => p.live old.holder) then
    pruneCovered
      { child with
        parents :=
          if old.mutable || overlapsSources old.sources child.sources then
            retireParent child.parents old instruction
          else dropParent child.parents old.holder }
  else child

/-- `conflicts_at`. `parents` are the links of the access, `storage` is what
    the access touches for `source`: the source itself, or the storage of a
    reference it was read through. A retired footprint of the loan restricts
    like the loan's own sources, unless the access carries a proven link to
    the same ended loan. -/
def conflictsAt (loan : Loan) (parents : List Parent) (source storage : SourceBound)
    (write : Bool) : Bool :=
  ((write || loan.mutable) && overlapsBound storage loan.sources) ||
    loan.parents.any (fun parent =>
      match parent.retired with
      | some old =>
          (write || old.mutable) && overlapsBound storage old.sources &&
            !(old.instruction.isSome &&
              parents.any (fun p => p.sameLoan parent && p.covers source))
      | none => false)

/-- `conflicts`. -/
def conflicts (loan : Loan) (parents : List Parent) (sources : List SourceBound)
    (write : Bool) : Bool :=
  sources.any (fun source => conflictsAt loan parents source source write)

/-- `crossed_conflicts`: the storage of a stored reference the access read,
    for the sources that no proven live link to the loan excuses. -/
def crossedConflicts (loan : Loan) (parents : List Parent)
    (crossed : List (SourceBound × SourceBound)) (write : Bool) : Bool :=
  crossed.any (fun entry =>
    !parents.any (fun p => p.live loan.holder && p.covers entry.1) &&
      conflictsAt loan parents entry.1 entry.2 write)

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
  parents : List Parent
  crossed : List (SourceBound × SourceBound)
  deriving DecidableEq, Repr

/-- The links `walk_origin` gathers when it steps through `holder`, whose
    loan has the one source `source` and the links `links`: a proven live
    link to the holder, and each link of its loan along that source, joined
    by `inherit_parent`. -/
def steppedLinks (holder : Nat) (source : SourceBound) (links : List Parent) : List Parent :=
  (links.map (fun p => p.along source)).foldl inheritParent
    (inheritParent [] { holder := holder, retired := none, definite := true, only := [] })

/-- `resolve_place` for the place `holder.* ++ rest`, where the loan of
    `holder` has the one exact source `source` and the links `links`: the
    walk steps through the holder, appends `rest`, which are the written
    projections, and names the cut. -/
def resolvePlace (holder : Nat) (source : SourceBound) (links : List Parent)
    (rest : Path) : Resolved :=
  let named := nameCut { source with path := source.path ++ rest } rest.length
  { sources := [named.source]
    parents := steppedLinks holder source links
    crossed :=
      match named.storage with
      | some storage => [(named.source, storage)]
      | none => [] }

/-- The loan a copy of a stored `&T`, or a shared borrow form through it,
    records (`resolve_copied_reference`, `resolve_shared_borrow`): the same
    source and no links. -/
def copiedSource (holder : SourceBound) (rest : Path) : SourceBound :=
  (nameCut { holder with path := holder.path ++ rest } rest.length).source

/-- `resolve_shared_borrow` for the place `holder.* ++ rest` where the loan of
    `holder` is exclusive. The step copies no reference (`copies_reference`
    is false for an exclusive loan) and gathers the links `resolve_place`
    gathers. A path that then reads a shared reference stored in parameter
    storage is that reference: it keeps no links and crosses nothing. -/
def resolveSharedBorrow (holder : Nat) (source : SourceBound) (links : List Parent)
    (rest : Path) : Resolved :=
  let named := nameCut { source with path := source.path ++ rest } rest.length
  { sources := [named.source]
    parents := if named.read then [] else steppedLinks holder source links
    crossed :=
      if named.read then []
      else
        match named.storage with
        | some storage => [(named.source, storage)]
        | none => [] }

/-- `Op::Borrow` of the place `holder.* ++ rest` into `dst`: the loan that
    `Loans::push` records. An exclusive borrow takes its sources and links
    from `resolve_place`, a shared one from `resolve_shared_borrow`. -/
def borrowLoan (holder : Nat) (source : SourceBound) (links : List Parent) (rest : Path)
    (dst : Nat) (mutable : Bool) : Loan :=
  let resolved :=
    if mutable then resolvePlace holder source links rest
    else resolveSharedBorrow holder source links rest
  pruneCovered
    { holder := dst, sources := resolved.sources, mutable := mutable, parents := resolved.parents }

/-- The conflict test of `access` against one loan: nothing is checked when
    a proven live link to the loan's holder excuses every source. -/
def refuses (loan : Loan) (resolved : Resolved) (write : Bool) : Bool :=
  let pending := unexcused resolved.parents loan.holder resolved.sources
  !pending.isEmpty &&
    (conflicts loan resolved.parents pending write ||
      crossedConflicts loan resolved.parents resolved.crossed write)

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
