import ReferentCutLinks

/-!
# The link invariant at a join

Two paths meet, and `merge` joins the loans a holder has on each. On either
path the reference in the holder points to one cell, named by a source of
that path's loan. The joined loan has every source of both, so the invariant
is `LoanSound`: stated for a loan with any number of sources and the cell
the reference points to.

- `joinParents_left`, `joinParents_right`: a joined link that is proven for
  the cell a path's reference points to names the loan of a link that path
  had, proven for that cell. A link proven on one path only stays proven for
  the sources of that path that overlap none of the other's
  (`exclusive_bounds`), and two bounds that stand for one cell of the
  storage overlap.
- `joinLoan_left_sound`, `joinLoan_right_sound`: the loan `merge` records
  has the invariant for the reference of either path, under that path's
  history and one thing more. `vacuous_parents` takes a link to a holder
  that holds no loan on a path as proven there. Such a holder holds no
  reference on that path: `joinedHistory`.
- `merge_left_sound`, `merge_right_sound`: the same for a holder whatever
  the other path holds for it.
- `joinLoan_sources`, `joinLoan_live`: the joined loan has the sources of
  both paths and no other, and its live links name holders that hold a loan
  on one of them.
- `joined_holder_left`, `joined_holder_right`: a holder with one source
  keeps `LinkSound` with the links of the joined loan. Where both paths
  leave it that source, the joined loan is its loan (`joinLoan_single_left`,
  `joinLoan_single_right`), and the access theorems of `ReferentCutSound`
  apply to it after the join.
- `backedge_sound`, `backedge_sources`: the loan of a loop entry that
  `validate_merge` finds equal to the loan a backedge brings has the
  invariant the backedge's loan has, and the same sources.
-/

namespace Vva.ReferentCut

/-! ## The invariant of a loan and of a holder -/

/-- For the loan of a holder that points into storage, `LoanSound` is
    `LinkSound`. -/
theorem loanSound_iff {w : World} {m : Mem} {anc : Ancestry} {h : Holder} (mutable : Bool)
    (owned : Owned h.source.path) :
    LoanSound w m anc (h.loan mutable) h.cell ↔ LinkSound w m anc h :=
  ⟨fun sound =>
      ⟨sound.self, fun p inside excuses _ permits => sound.proven p inside excuses permits⟩,
    fun links =>
      ⟨links.self, fun p inside excuses permits => links.proven p inside excuses owned permits⟩⟩

/-- A loan with fewer links keeps the invariant. -/
theorem loanSound_of_links {w : World} {m : Mem} {anc : Ancestry} {loan fewer : Loan}
    {cell : Cell} (holder : fewer.holder = loan.holder)
    (links : ∀ p ∈ fewer.parents, p ∈ loan.parents) (sound : LoanSound w m anc loan cell) :
    LoanSound w m anc fewer cell := by
  refine ⟨?_, ?_⟩
  · rw [holder]
    exact sound.self
  · intro p inside excuses permits
    rw [holder]
    exact sound.proven p (links p inside) excuses permits

/-- The history of a path into a join has what the path's history had. -/
theorem loanSound_joined {w : World} {m : Mem} {anc : Ancestry} {loan : Loan} {cell : Cell}
    (vacant : Nat → Prop) (sound : LoanSound w m anc loan cell) :
    LoanSound w m (joinedHistory anc vacant) loan cell :=
  ⟨Or.inl sound.self, fun p inside excuses permits =>
    Or.inl (sound.proven p inside excuses permits)⟩

/-! ## Bounds that stand for a cell of the storage -/

/-- A bound that stands for a cell of the storage is a prefix of the cell's
    one owned name. Facts 1 and 2 and the tree carry it. -/
theorem denotes_storage {w : World} {m : Mem} (unique : Unique w m) (lent : Lent w m)
    {s : SourceBound} {cell : Cell} (owned : Owned s.path)
    (names : den w m s.root s.path = some cell) {bound : SourceBound}
    (stands : Denotes w m bound cell) :
    bound.root = s.root ∧ ∃ t, s.path = bound.path ++ t := by
  obtain ⟨e, _, de⟩ := stands
  obtain ⟨root, path⟩ := storage_name_unique unique lent owned names de
  exact ⟨root.symm, e, path⟩

/-- A storage name stands for the cell it names. -/
theorem denotes_self {w : World} {m : Mem} {s : SourceBound} {cell : Cell}
    (names : den w m s.root s.path = some cell) : Denotes w m s cell :=
  ⟨[], fun _ => owned_nil, by rw [List.append_nil]; exact names⟩

/-- A link proven for a bound that stands for a cell of the storage is
    proven for that cell. -/
theorem covers_permits_cell {w : World} {m : Mem} (unique : Unique w m) (lent : Lent w m)
    {s : SourceBound} {cell : Cell} (owned : Owned s.path)
    (names : den w m s.root s.path = some cell) {p : Parent} {bound : SourceBound}
    (stands : Denotes w m bound cell) (proven : p.covers bound = true) :
    Permits w m p cell := by
  obtain ⟨root, t, path⟩ := denotes_storage unique lent owned names stands
  simp only [Parent.covers, Bool.and_eq_true, Bool.or_eq_true, List.isEmpty_iff,
    List.any_eq_true] at proven
  obtain ⟨definite, empty | ⟨outer, inside, covered⟩⟩ := proven
  · exact ⟨definite, Or.inl empty⟩
  · simp only [boundCovers, Bool.and_eq_true, decide_eq_true_eq] at covered
    obtain ⟨⟨outerRoot, pre⟩, _⟩ := covered
    obtain ⟨u, hu⟩ := isPrefix_iff.mp pre
    have whole : s.path = outer.path ++ (u ++ t) := by
      rw [← List.append_assoc, ← hu]
      exact path
    refine ⟨definite, Or.inr ⟨outer, inside, u ++ t, fun _ => ?_, ?_⟩⟩
    · apply owned_append_right (a := outer.path)
      rw [← whole]
      exact owned
    · rw [outerRoot, root, ← whole]
      exact names

/-- Two bounds that stand for one cell of the storage overlap, as
    `overlaps_bound` reads them. -/
theorem denoting_overlaps {w : World} {m : Mem} (unique : Unique w m) (lent : Lent w m)
    {s : SourceBound} {cell : Cell} (owned : Owned s.path) (cut : WellCut s)
    (names : den w m s.root s.path = some cell) {bound : SourceBound}
    (boundCut : WellCut bound) (stands : Denotes w m bound cell) :
    overlapsBound bound [s] = true := by
  obtain ⟨root, t, path⟩ := denotes_storage unique lent owned names stands
  have boundOwned : Owned bound.path := by
    apply owned_append_left (b := t)
    rw [← path]
    exact owned
  have scut : s.cut = 0 := by rw [cut]; exact cutOf_owned owned
  have bcut : bound.cut = 0 := by rw [boundCut]; exact cutOf_owned boundOwned
  apply overlapsBound_storage bcut scut root
  apply pathOverlaps_of_append_eq bound.path s.path (b := t) (d := [])
  rw [List.append_nil]
  exact path.symm

/-- A bound that `exclusive_bounds` keeps overlaps none of the others. -/
theorem exclusive_apart {bound s : SourceBound} {bounds others : List SourceBound}
    (inside : bound ∈ exclusiveBounds bounds others) (held : s ∈ others)
    (hit : overlapsBound bound [s] = true) : False := by
  have apart := (List.mem_filter.mp inside).2
  rw [overlapsBound_mem held hit] at apart
  exact absurd apart (by decide)

/-! ## One joined link -/

theorem joinProven_loan (link : Parent) (left : Option Parent) (sources : List SourceBound)
    (right : Option Parent) (others : List SourceBound) :
    (joinProven link left sources right others).holder = link.holder ∧
      (joinProven link left sources right others).retired = link.retired := by
  unfold joinProven
  dsimp only
  split <;> exact ⟨rfl, rfl⟩

/-- What a joined link is proven for: every source, where both alternatives
    proved it for all of theirs, and otherwise the bounds `exclusive_bounds`
    keeps of what either proved. -/
theorem joinProven_permits {w : World} {m : Mem} {link : Parent} {left right : Option Parent}
    {sources others : List SourceBound} {cell : Cell}
    (permits : Permits w m (joinProven link left sources right others) cell) :
    ((splitProven left sources).2 = [] ∧ (splitProven right others).2 = []) ∨
      ∃ bound, Denotes w m bound cell ∧
        (bound ∈ exclusiveBounds (splitProven left sources).1 (splitProven right others).2 ∨
          bound ∈ exclusiveBounds (splitProven right others).1 (splitProven left sources).2) := by
  unfold joinProven at permits
  by_cases all :
      ((splitProven left sources).2.isEmpty && (splitProven right others).2.isEmpty) = true
  · simp only [Bool.and_eq_true, List.isEmpty_iff] at all
    exact Or.inl all
  · simp only [all] at permits
    obtain ⟨definite, empty | ⟨bound, inside, stands⟩⟩ := permits
    · have filled :
          (!(extendBounds
              (exclusiveBounds (splitProven left sources).1 (splitProven right others).2)
              (exclusiveBounds (splitProven right others).1
                (splitProven left sources).2)).isEmpty) = true := definite
      have none :
          extendBounds
              (exclusiveBounds (splitProven left sources).1 (splitProven right others).2)
              (exclusiveBounds (splitProven right others).1 (splitProven left sources).2) =
            [] := empty
      rw [none] at filled
      exact absurd filled (by decide)
    · have member :
          bound ∈
            exclusiveBounds (splitProven left sources).1 (splitProven right others).2 ++
              exclusiveBounds (splitProven right others).1 (splitProven left sources).2 :=
        inside
      exact Or.inr ⟨bound, stands, List.mem_append.mp member⟩

/-- A source of an alternative is proven by its link or is among the
    unproven. -/
theorem proven_or_unproven (parent : Option Parent) {sources : List SourceBound}
    {s : SourceBound} (held : s ∈ sources) :
    provenFor parent s = true ∨ s ∈ (splitProven parent sources).2 := by
  cases proven : provenFor parent s with
  | true => exact Or.inl rfl
  | false =>
      refine Or.inr (List.mem_filter.mpr ⟨held, ?_⟩)
      rw [proven]
      rfl

/-- The cell a path's reference points to, and a joined link proven for it:
    the path's own link is proven for a bound that stands for the cell. A
    bound the other path proved overlaps the source that names the cell, so
    `exclusive_bounds` kept it only where this path proved that source. -/
theorem alternative_proven {w : World} {m : Mem} (unique : Unique w m) (lent : Lent w m)
    {mine theirs : Option Parent} {sources others : List SourceBound}
    (cuts : ∀ t ∈ others, WellCut t) {s : SourceBound} {cell : Cell} (held : s ∈ sources)
    (owned : Owned s.path) (cut : WellCut s) (names : den w m s.root s.path = some cell)
    (sides :
      (splitProven mine sources).2 = [] ∨
        ∃ bound, Denotes w m bound cell ∧
          (bound ∈ exclusiveBounds (splitProven mine sources).1 (splitProven theirs others).2 ∨
            bound ∈ exclusiveBounds (splitProven theirs others).1 (splitProven mine sources).2)) :
    ∃ bound, Denotes w m bound cell ∧ provenFor mine bound = true := by
  cases proven_or_unproven mine held with
  | inl proven => exact ⟨s, denotes_self names, proven⟩
  | inr unproven =>
      cases sides with
      | inl none =>
          rw [none] at unproven
          cases unproven
      | inr some =>
          obtain ⟨bound, stands, side⟩ := some
          cases side with
          | inl own =>
              have member : bound ∈ (splitProven mine sources).1 := (List.mem_filter.mp own).1
              exact ⟨bound, stands, (List.mem_filter.mp member).2⟩
          | inr other =>
              have member : bound ∈ (splitProven theirs others).1 :=
                (List.mem_filter.mp other).1
              have boundCut : WellCut bound := cuts bound (List.mem_filter.mp member).1
              exact
                (exclusive_apart other unproven
                  (denoting_overlaps unique lent owned cut names boundCut stands)).elim

theorem joinProven_left {w : World} {m : Mem} (unique : Unique w m) (lent : Lent w m)
    {link : Parent} {left right : Option Parent} {sources others : List SourceBound}
    (cuts : ∀ t ∈ others, WellCut t) {s : SourceBound} {cell : Cell} (held : s ∈ sources)
    (owned : Owned s.path) (cut : WellCut s) (names : den w m s.root s.path = some cell)
    (permits : Permits w m (joinProven link left sources right others) cell) :
    ∃ bound, Denotes w m bound cell ∧ provenFor left bound = true := by
  apply alternative_proven unique lent (theirs := right) cuts held owned cut names
  cases joinProven_permits permits with
  | inl all => exact Or.inl all.1
  | inr some => exact Or.inr some

theorem joinProven_right {w : World} {m : Mem} (unique : Unique w m) (lent : Lent w m)
    {link : Parent} {left right : Option Parent} {sources others : List SourceBound}
    (cuts : ∀ t ∈ sources, WellCut t) {s : SourceBound} {cell : Cell} (held : s ∈ others)
    (owned : Owned s.path) (cut : WellCut s) (names : den w m s.root s.path = some cell)
    (permits : Permits w m (joinProven link left sources right others) cell) :
    ∃ bound, Denotes w m bound cell ∧ provenFor right bound = true := by
  apply alternative_proven unique lent (theirs := left) cuts held owned cut names
  cases joinProven_permits permits with
  | inl all => exact Or.inl all.2
  | inr some =>
      obtain ⟨bound, stands, side⟩ := some
      exact Or.inr ⟨bound, stands, side.symm⟩

theorem joinParent_loan (p : Parent) (right : Option Parent)
    (sources others : List SourceBound) :
    (joinParent p (some p) sources right others).holder = p.holder ∧
      (joinParent p (some p) sources right others).retired = p.retired := by
  cases right with
  | none => exact joinProven_loan p (some p) sources none others
  | some r =>
      have unfolded :
          joinParent p (some p) sources (some r) others =
            if p = r ∧ sources = others then p
            else joinProven p (some p) sources (some r) others := rfl
      rw [unfolded]
      by_cases same : p = r ∧ sources = others
      · rw [if_pos same]
        exact ⟨rfl, rfl⟩
      · rw [if_neg same]
        exact joinProven_loan p (some p) sources (some r) others

/-- A joined link proven for the cell the left path's reference points to:
    the left path's link is proven for that cell. -/
theorem joinParent_left {w : World} {m : Mem} (unique : Unique w m) (lent : Lent w m)
    {link l : Parent} {right : Option Parent} {sources others : List SourceBound}
    (cuts : ∀ t ∈ others, WellCut t) {s : SourceBound} {cell : Cell} (held : s ∈ sources)
    (owned : Owned s.path) (cut : WellCut s) (names : den w m s.root s.path = some cell)
    (permits : Permits w m (joinParent link (some l) sources right others) cell) :
    Permits w m l cell := by
  have core :
      Permits w m (joinProven link (some l) sources right others) cell → Permits w m l cell := by
    intro joined
    obtain ⟨bound, stands, proven⟩ :=
      joinProven_left unique lent cuts held owned cut names joined
    exact covers_permits_cell unique lent owned names stands proven
  cases right with
  | none => exact core permits
  | some r =>
      have unfolded :
          joinParent link (some l) sources (some r) others =
            if l = r ∧ sources = others then l
            else joinProven link (some l) sources (some r) others := rfl
      rw [unfolded] at permits
      by_cases same : l = r ∧ sources = others
      · rw [if_pos same] at permits
        exact permits
      · rw [if_neg same] at permits
        exact core permits

/-- A link the left path lacks is proven for no cell its reference points
    to. -/
theorem joinParent_left_none {w : World} {m : Mem} (unique : Unique w m) (lent : Lent w m)
    {link : Parent} {right : Option Parent} {sources others : List SourceBound}
    (cuts : ∀ t ∈ others, WellCut t) {s : SourceBound} {cell : Cell} (held : s ∈ sources)
    (owned : Owned s.path) (cut : WellCut s) (names : den w m s.root s.path = some cell)
    (permits : Permits w m (joinParent link none sources right others) cell) : False := by
  have unfolded :
      joinParent link none sources right others = joinProven link none sources right others := by
    cases right <;> rfl
  rw [unfolded] at permits
  obtain ⟨bound, _, proven⟩ := joinProven_left unique lent cuts held owned cut names permits
  cases proven

/-- A joined link proven for the cell the right path's reference points to:
    the right path's link is proven for that cell. -/
theorem joinParent_right {w : World} {m : Mem} (unique : Unique w m) (lent : Lent w m)
    {link r : Parent} {left : Option Parent} {sources others : List SourceBound}
    (cuts : ∀ t ∈ sources, WellCut t) {s : SourceBound} {cell : Cell} (held : s ∈ others)
    (owned : Owned s.path) (cut : WellCut s) (names : den w m s.root s.path = some cell)
    (permits : Permits w m (joinParent link left sources (some r) others) cell) :
    Permits w m r cell := by
  have core :
      Permits w m (joinProven link left sources (some r) others) cell → Permits w m r cell := by
    intro joined
    obtain ⟨bound, stands, proven⟩ :=
      joinProven_right unique lent cuts held owned cut names joined
    exact covers_permits_cell unique lent owned names stands proven
  cases left with
  | none => exact core permits
  | some l =>
      have unfolded :
          joinParent link (some l) sources (some r) others =
            if l = r ∧ sources = others then l
            else joinProven link (some l) sources (some r) others := rfl
      rw [unfolded] at permits
      by_cases same : l = r ∧ sources = others
      · rw [if_pos same, same.1] at permits
        exact permits
      · rw [if_neg same] at permits
        exact core permits

/-- A link the right path lacks is proven for no cell its reference points
    to. -/
theorem joinParent_right_none {w : World} {m : Mem} (unique : Unique w m) (lent : Lent w m)
    {link : Parent} {left : Option Parent} {sources others : List SourceBound}
    (cuts : ∀ t ∈ sources, WellCut t) {s : SourceBound} {cell : Cell} (held : s ∈ others)
    (owned : Owned s.path) (cut : WellCut s) (names : den w m s.root s.path = some cell)
    (permits : Permits w m (joinParent link left sources none others) cell) : False := by
  have unfolded :
      joinParent link left sources none others = joinProven link left sources none others := by
    cases left <;> rfl
  rw [unfolded] at permits
  obtain ⟨bound, _, proven⟩ := joinProven_right unique lent cuts held owned cut names permits
  cases proven

/-! ## `join_parents` -/

/-- Every joined link names the loan of a link one of the paths had. -/
theorem joinParents_from {parents other : List Parent} {sources others : List SourceBound}
    {x : Parent} (inside : x ∈ joinParents parents sources other others) :
    ∃ q, (q ∈ parents ∨ q ∈ other) ∧ q.holder = x.holder ∧ q.retired = x.retired := by
  unfold joinParents at inside
  cases List.mem_append.mp inside with
  | inl first =>
      obtain ⟨p, hp, e⟩ := List.mem_map.mp first
      have loan := joinParent_loan p (other.find? (fun candidate => candidate.sameLoan p))
        sources others
      rw [e] at loan
      exact ⟨p, Or.inl hp, loan.1.symm, loan.2.symm⟩
  | inr second =>
      obtain ⟨p, hp, e⟩ := List.mem_map.mp second
      have loan := joinProven_loan p none sources (some p) others
      have unfolded :
          joinParent p none sources (some p) others =
            joinProven p none sources (some p) others := rfl
      rw [← unfolded, e] at loan
      exact ⟨p, Or.inr (List.mem_filter.mp hp).1, loan.1.symm, loan.2.symm⟩

/-- Across alternatives a link grants access only to sources that come from
    alternatives which proved it. A joined link that is proven for the cell
    the left path's reference points to names the loan of a link the left
    path had, proven for that cell. -/
theorem joinParents_left {w : World} {m : Mem} (unique : Unique w m) (lent : Lent w m)
    {parents other : List Parent} {sources others : List SourceBound}
    (cuts : ∀ t ∈ others, WellCut t) {s : SourceBound} {cell : Cell} (held : s ∈ sources)
    (owned : Owned s.path) (cut : WellCut s) (names : den w m s.root s.path = some cell)
    {x : Parent} (inside : x ∈ joinParents parents sources other others)
    (permits : Permits w m x cell) :
    ∃ q ∈ parents, q.holder = x.holder ∧ q.retired = x.retired ∧ Permits w m q cell := by
  unfold joinParents at inside
  cases List.mem_append.mp inside with
  | inl first =>
      obtain ⟨p, hp, e⟩ := List.mem_map.mp first
      have loan := joinParent_loan p (other.find? (fun candidate => candidate.sameLoan p))
        sources others
      rw [e] at loan
      rw [← e] at permits
      exact ⟨p, hp, loan.1.symm, loan.2.symm,
        joinParent_left unique lent cuts held owned cut names permits⟩
  | inr second =>
      obtain ⟨p, _, e⟩ := List.mem_map.mp second
      rw [← e] at permits
      exact (joinParent_left_none unique lent cuts held owned cut names permits).elim

/-- The same for the right path. -/
theorem joinParents_right {w : World} {m : Mem} (unique : Unique w m) (lent : Lent w m)
    {parents other : List Parent} {sources others : List SourceBound}
    (cuts : ∀ t ∈ sources, WellCut t) {s : SourceBound} {cell : Cell} (held : s ∈ others)
    (owned : Owned s.path) (cut : WellCut s) (names : den w m s.root s.path = some cell)
    {x : Parent} (inside : x ∈ joinParents parents sources other others)
    (permits : Permits w m x cell) :
    ∃ q ∈ other, q.holder = x.holder ∧ q.retired = x.retired ∧ Permits w m q cell := by
  unfold joinParents at inside
  cases List.mem_append.mp inside with
  | inl first =>
      obtain ⟨p, hp, e⟩ := List.mem_map.mp first
      have loan := joinParent_loan p (other.find? (fun candidate => candidate.sameLoan p))
        sources others
      rw [e] at loan
      rw [← e] at permits
      cases peer : other.find? (fun candidate => candidate.sameLoan p) with
      | none =>
          rw [peer] at permits
          exact (joinParent_right_none unique lent cuts held owned cut names permits).elim
      | some r =>
          rw [peer] at permits
          have same := List.find?_some peer
          simp only [Parent.sameLoan, Bool.and_eq_true, decide_eq_true_eq] at same
          exact ⟨r, List.mem_of_find?_eq_some peer, same.1.trans loan.1.symm,
            same.2.trans loan.2.symm,
            joinParent_right unique lent cuts held owned cut names permits⟩
  | inr second =>
      obtain ⟨p, hp, e⟩ := List.mem_map.mp second
      have loan := joinProven_loan p none sources (some p) others
      have unfolded :
          joinParent p none sources (some p) others =
            joinProven p none sources (some p) others := rfl
      rw [← unfolded, e] at loan
      rw [← e] at permits
      exact ⟨p, (List.mem_filter.mp hp).1, loan.1.symm, loan.2.symm,
        joinParent_right unique lent cuts held owned cut names permits⟩

/-! ## `vacuous_parents` -/

/-- A link after `vacuous_parents` was there, or is a live link of the other
    path to a holder with no active loan on this one, taken as proven. -/
theorem vacuousParents_from :
    ∀ (other parents : List Parent) {active : List Nat} {q : Parent},
      q ∈ vacuousParents parents other active →
      q ∈ parents ∨
        ∃ r ∈ other, r.retired = none ∧ r.holder ∉ active ∧
          q = { r with definite := true, only := [] }
  | [], _, _, _, inside => Or.inl inside
  | r :: other, parents, active, q, inside => by
      have step :
          q ∈ vacuousParents
            (if (r.retired.isNone && !decide (r.holder ∈ active) &&
                  !parents.any (fun p => p.sameLoan r)) = true then
                parents ++ [{ r with definite := true, only := [] }]
              else parents)
            other active := inside
      cases vacuousParents_from other _ step with
      | inr later =>
          obtain ⟨r', hr', dead, quiet, e⟩ := later
          exact Or.inr ⟨r', List.Mem.tail _ hr', dead, quiet, e⟩
      | inl now =>
          by_cases padded :
              (r.retired.isNone && !decide (r.holder ∈ active) &&
                !parents.any (fun p => p.sameLoan r)) = true
          · rw [if_pos padded] at now
            cases List.mem_append.mp now with
            | inl old => exact Or.inl old
            | inr new =>
                simp only [List.mem_singleton] at new
                simp only [Bool.and_eq_true, Bool.not_eq_true', decide_eq_false_iff_not,
                  Option.isNone_iff_eq_none] at padded
                exact Or.inr ⟨r, List.Mem.head _, padded.1.1, padded.1.2, new⟩
          · rw [if_neg padded] at now
            exact Or.inl now

/-! ## `normalize_sources` -/

theorem normalizeSources_sub :
    ∀ (sources : List SourceBound) {s : SourceBound}, s ∈ normalizeSources sources → s ∈ sources
  | [], _, inside => inside
  | first :: rest, s, inside => by
      have listed :
          s ∈ first ::
            (normalizeSources rest).filter
              (fun later => !(decide (later.root = first.root) && decide (later.path = first.path))) :=
        inside
      cases listed with
      | head => exact List.Mem.head _
      | tail _ later =>
          exact List.Mem.tail _ (normalizeSources_sub rest (List.mem_filter.mp later).1)

/-- Every origin keeps one source. -/
theorem normalizeSources_keeps :
    ∀ (sources : List SourceBound) {s : SourceBound}, s ∈ sources →
      ∃ t ∈ normalizeSources sources, t.root = s.root ∧ t.path = s.path
  | [], _, inside => by cases inside
  | first :: rest, s, inside => by
      have unfolded :
          normalizeSources (first :: rest) =
            first ::
              (normalizeSources rest).filter
                (fun later =>
                  !(decide (later.root = first.root) && decide (later.path = first.path))) := rfl
      rw [unfolded]
      cases inside with
      | head => exact ⟨first, List.Mem.head _, rfl, rfl⟩
      | tail _ later =>
          obtain ⟨t, ht, root, path⟩ := normalizeSources_keeps rest later
          by_cases same : t.root = first.root ∧ t.path = first.path
          · exact ⟨first, List.Mem.head _, same.1.symm.trans root, same.2.symm.trans path⟩
          · refine ⟨t, List.Mem.tail _ (List.mem_filter.mpr ⟨ht, ?_⟩), root, path⟩
            simp only [Bool.not_eq_true', Bool.and_eq_false_iff, decide_eq_false_iff_not]
            by_cases sameRoot : t.root = first.root
            · exact Or.inr (fun samePath => same ⟨sameRoot, samePath⟩)
            · exact Or.inl sameRoot

/-- No source is kept twice. -/
theorem normalizeSources_distinct : ∀ sources : List SourceBound, (normalizeSources sources).Nodup
  | [] => List.nodup_nil
  | first :: rest => by
      have unfolded :
          normalizeSources (first :: rest) =
            first ::
              (normalizeSources rest).filter
                (fun later =>
                  !(decide (later.root = first.root) && decide (later.path = first.path))) := rfl
      rw [unfolded]
      refine List.nodup_cons.mpr ⟨?_, List.Pairwise.filter _ (normalizeSources_distinct rest)⟩
      intro again
      have kept := (List.mem_filter.mp again).2
      simp at kept

/-- Two sources with one origin and the cut of their path are one source. -/
theorem wellCut_eq {a b : SourceBound} (wa : WellCut a) (wb : WellCut b) (root : a.root = b.root)
    (path : a.path = b.path) : a = b := by
  cases a with
  | mk aRoot aPath aCut =>
      cases b with
      | mk bRoot bPath bCut =>
          have cuts : aCut = bCut := by
            have ea : aCut = cutOf aPath := wa
            have eb : bCut = cutOf bPath := wb
            have same : aPath = bPath := path
            rw [ea, eb, same]
          have roots : aRoot = bRoot := root
          have paths : aPath = bPath := path
          rw [cuts, roots, paths]

/-! ## The loan `merge` records -/

theorem joinLoan_links {left right : Loan} {activeLeft activeRight : List Nat} {x : Parent}
    (inside : x ∈ (joinLoan left right activeLeft activeRight).parents) :
    x ∈
      joinParents (vacuousParents left.parents right.parents activeLeft) left.sources
        (vacuousParents right.parents left.parents activeRight) right.sources :=
  (List.mem_filter.mp inside).1

/-- The joined loan has the sources of both paths, and no other. -/
theorem joinLoan_sources {left right : Loan} {activeLeft activeRight : List Nat}
    (cutsLeft : ∀ t ∈ left.sources, WellCut t) (cutsRight : ∀ t ∈ right.sources, WellCut t)
    {s : SourceBound} :
    s ∈ (joinLoan left right activeLeft activeRight).sources ↔
      s ∈ left.sources ∨ s ∈ right.sources := by
  have cuts : ∀ t ∈ left.sources ++ right.sources, WellCut t := by
    intro t member
    cases List.mem_append.mp member with
    | inl l => exact cutsLeft t l
    | inr r => exact cutsRight t r
  have unfolded :
      (joinLoan left right activeLeft activeRight).sources =
        normalizeSources (left.sources ++ right.sources) := rfl
  rw [unfolded]
  constructor
  · intro inside
    exact List.mem_append.mp (normalizeSources_sub _ inside)
  · intro either
    have member : s ∈ left.sources ++ right.sources := List.mem_append.mpr either
    obtain ⟨t, ht, root, path⟩ := normalizeSources_keeps _ member
    have same : t = s :=
      wellCut_eq (cuts t (normalizeSources_sub _ ht)) (cuts s member) root path
    rw [← same]
    exact ht

/-- The sources of the joined loan are distinct. -/
theorem joinLoan_distinct (left right : Loan) (activeLeft activeRight : List Nat) :
    (joinLoan left right activeLeft activeRight).sources.Nodup :=
  normalizeSources_distinct _

/-- A live link of the joined loan names a holder that holds a loan on one
    of the paths, and so holds one after the join. -/
theorem joinLoan_live {left right : Loan} {activeLeft activeRight : List Nat}
    (liveLeft : ∀ p ∈ left.parents, p.retired = none → p.holder ∈ activeLeft)
    (liveRight : ∀ p ∈ right.parents, p.retired = none → p.holder ∈ activeRight)
    {x : Parent} (inside : x ∈ (joinLoan left right activeLeft activeRight).parents)
    (live : x.retired = none) : x.holder ∈ activeLeft ∨ x.holder ∈ activeRight := by
  obtain ⟨q, member, holder, retired⟩ := joinParents_from (joinLoan_links inside)
  rw [← holder]
  have alive : q.retired = none := retired.trans live
  cases member with
  | inl mine =>
      cases vacuousParents_from _ _ mine with
      | inl own => exact Or.inl (liveLeft q own alive)
      | inr padded =>
          obtain ⟨r, hr, dead, _, e⟩ := padded
          rw [e]
          exact Or.inr (liveRight r hr dead)
  | inr theirs =>
      cases vacuousParents_from _ _ theirs with
      | inl own => exact Or.inr (liveRight q own alive)
      | inr padded =>
          obtain ⟨r, hr, dead, _, e⟩ := padded
          rw [e]
          exact Or.inl (liveLeft r hr dead)

/-- A join keeps the link invariant, on the path whose state `merge` keeps.
    The reference in the holder points to a cell of the storage that a
    source of this path's loan names. The joined loan has the invariant for
    that cell under the history of this path, where a holder that holds no
    loan here and one on the other path has none to descend from. -/
theorem joinLoan_left_sound {w : World} {m : Mem} (unique : Unique w m) (lent : Lent w m)
    {anc : Ancestry} {left right : Loan} {activeLeft activeRight : List Nat}
    (cuts : ∀ t ∈ right.sources, WellCut t)
    (liveRight : ∀ p ∈ right.parents, p.retired = none → p.holder ∈ activeRight)
    {s : SourceBound} {cell : Cell} (held : s ∈ left.sources) (owned : Owned s.path)
    (cut : WellCut s) (names : den w m s.root s.path = some cell)
    (sound : LoanSound w m anc left cell) :
    LoanSound w m (joinedHistory anc (fun k => k ∉ activeLeft ∧ k ∈ activeRight))
      (joinLoan left right activeLeft activeRight) cell := by
  refine ⟨Or.inl sound.self, ?_⟩
  intro x inside excuses permits
  obtain ⟨q, hq, holder, retired, permitted⟩ :=
    joinParents_left unique lent cuts held owned cut names (joinLoan_links inside) permits
  show anc left.holder x.holder x.retired ∨
    (x.retired = none ∧ x.holder ∉ activeLeft ∧ x.holder ∈ activeRight)
  cases vacuousParents_from _ _ hq with
  | inl mine =>
      have same : q.excuses = true := by
        unfold Parent.excuses
        rw [retired]
        exact excuses
      have descends := sound.proven q mine same permitted
      rw [holder, retired] at descends
      exact Or.inl descends
  | inr padded =>
      obtain ⟨r, hr, dead, quiet, e⟩ := padded
      rw [e] at holder retired
      exact Or.inr ⟨retired.symm.trans dead, holder ▸ quiet, holder ▸ liveRight r hr dead⟩

/-- A join keeps the link invariant on the other path too. -/
theorem joinLoan_right_sound {w : World} {m : Mem} (unique : Unique w m) (lent : Lent w m)
    {anc : Ancestry} {left right : Loan} {activeLeft activeRight : List Nat}
    (same : right.holder = left.holder) (cuts : ∀ t ∈ left.sources, WellCut t)
    (liveLeft : ∀ p ∈ left.parents, p.retired = none → p.holder ∈ activeLeft)
    {s : SourceBound} {cell : Cell} (held : s ∈ right.sources) (owned : Owned s.path)
    (cut : WellCut s) (names : den w m s.root s.path = some cell)
    (sound : LoanSound w m anc right cell) :
    LoanSound w m (joinedHistory anc (fun k => k ∉ activeRight ∧ k ∈ activeLeft))
      (joinLoan left right activeLeft activeRight) cell := by
  refine ⟨Or.inl (same ▸ sound.self), ?_⟩
  intro x inside excuses permits
  obtain ⟨q, hq, holder, retired, permitted⟩ :=
    joinParents_right unique lent cuts held owned cut names (joinLoan_links inside) permits
  show anc left.holder x.holder x.retired ∨
    (x.retired = none ∧ x.holder ∉ activeRight ∧ x.holder ∈ activeLeft)
  cases vacuousParents_from _ _ hq with
  | inl mine =>
      have excused : q.excuses = true := by
        unfold Parent.excuses
        rw [retired]
        exact excuses
      have descends := sound.proven q mine excused permitted
      rw [holder, retired, same] at descends
      exact Or.inl descends
  | inr padded =>
      obtain ⟨r, hr, dead, quiet, e⟩ := padded
      rw [e] at holder retired
      exact Or.inr ⟨retired.symm.trans dead, holder ▸ quiet, holder ▸ liveLeft r hr dead⟩

/-- What `merge` leaves a holder of the kept state has the invariant, whether
    or not the other path holds a loan for it. -/
theorem merge_left_sound {w : World} {m : Mem} (unique : Unique w m) (lent : Lent w m)
    {anc : Ancestry} {left : Loan} {right : Option Loan} {activeLeft activeRight : List Nat}
    (cuts : ∀ r, right = some r → ∀ t ∈ r.sources, WellCut t)
    (liveRight : ∀ r, right = some r → ∀ p ∈ r.parents, p.retired = none →
      p.holder ∈ activeRight)
    {s : SourceBound} {cell : Cell} (held : s ∈ left.sources) (owned : Owned s.path)
    (cut : WellCut s) (names : den w m s.root s.path = some cell)
    (sound : LoanSound w m anc left cell) :
    ∃ merged, mergeLoan (some left) right activeLeft activeRight = some merged ∧
      merged.holder = left.holder ∧
      LoanSound w m (joinedHistory anc (fun k => k ∉ activeLeft ∧ k ∈ activeRight)) merged
        cell := by
  cases right with
  | none => exact ⟨left, rfl, rfl, loanSound_joined _ sound⟩
  | some r =>
      exact ⟨joinLoan left r activeLeft activeRight, rfl, rfl,
        joinLoan_left_sound unique lent (cuts r rfl) (liveRight r rfl) held owned cut names
          sound⟩

/-- What `merge` leaves a holder of the other state has the invariant, whether
    or not the kept state holds a loan for it. -/
theorem merge_right_sound {w : World} {m : Mem} (unique : Unique w m) (lent : Lent w m)
    {anc : Ancestry} {left : Option Loan} {right : Loan} {activeLeft activeRight : List Nat}
    (same : ∀ l, left = some l → right.holder = l.holder)
    (cuts : ∀ l, left = some l → ∀ t ∈ l.sources, WellCut t)
    (liveLeft : ∀ l, left = some l → ∀ p ∈ l.parents, p.retired = none →
      p.holder ∈ activeLeft)
    {s : SourceBound} {cell : Cell} (held : s ∈ right.sources) (owned : Owned s.path)
    (cut : WellCut s) (names : den w m s.root s.path = some cell)
    (sound : LoanSound w m anc right cell) :
    ∃ merged, mergeLoan left (some right) activeLeft activeRight = some merged ∧
      merged.holder = right.holder ∧
      LoanSound w m (joinedHistory anc (fun k => k ∉ activeRight ∧ k ∈ activeLeft)) merged
        cell := by
  cases left with
  | none =>
      refine ⟨_, rfl, rfl, loanSound_joined _ (loanSound_of_links (loan := right) rfl ?_ sound)⟩
      intro p inside
      exact (List.mem_filter.mp inside).1
  | some l =>
      exact ⟨joinLoan l right activeLeft activeRight, rfl, (same l rfl).symm,
        joinLoan_right_sound unique lent (same l rfl) (cuts l rfl) (liveLeft l rfl) held owned
          cut names sound⟩

/-! ## A holder with one source after a join -/

theorem normalizeSources_pair (s : SourceBound) : normalizeSources [s, s] = [s] := by
  simp [normalizeSources]

/-- Where both paths leave a holder one and the same source, the joined loan
    is again the loan of a holder with that source: the holder of the kept
    state, with the joined links. -/
theorem joinLoan_single_left (h : Holder) (mutable : Bool) {right : Loan}
    (activeLeft activeRight : List Nat) (single : right.sources = [h.source]) :
    joinLoan (h.loan mutable) right activeLeft activeRight =
      Holder.loan
        { h with links := (joinLoan (h.loan mutable) right activeLeft activeRight).parents }
        mutable := by
  have sources : normalizeSources ([h.source] ++ right.sources) = [h.source] := by
    rw [single]
    exact normalizeSources_pair h.source
  show
    ({ holder := h.id
       sources := normalizeSources ([h.source] ++ right.sources)
       mutable := mutable
       parents := (joinLoan (h.loan mutable) right activeLeft activeRight).parents } : Loan) =
      { holder := h.id
        sources := [h.source]
        mutable := mutable
        parents := (joinLoan (h.loan mutable) right activeLeft activeRight).parents }
  rw [sources]

/-- The same for the holder of the other state. -/
theorem joinLoan_single_right (h : Holder) (mutable : Bool) {left : Loan}
    (activeLeft activeRight : List Nat) (holder : left.holder = h.id)
    (kind : left.mutable = mutable) (single : left.sources = [h.source]) :
    joinLoan left (h.loan mutable) activeLeft activeRight =
      Holder.loan
        { h with links := (joinLoan left (h.loan mutable) activeLeft activeRight).parents }
        mutable := by
  have sources : normalizeSources (left.sources ++ [h.source]) = [h.source] := by
    rw [single]
    exact normalizeSources_pair h.source
  show
    ({ holder := left.holder
       sources := normalizeSources (left.sources ++ [h.source])
       mutable := left.mutable
       parents := (joinLoan left (h.loan mutable) activeLeft activeRight).parents } : Loan) =
      { holder := h.id
        sources := [h.source]
        mutable := mutable
        parents := (joinLoan left (h.loan mutable) activeLeft activeRight).parents }
  rw [sources, holder, kind]

/-- A holder of the kept state keeps `LinkSound` with the links the join
    leaves its loan. The access theorems ask no more of the accessing
    holder, so they apply after a join. -/
theorem joined_holder_left {w : World} {m : Mem} (unique : Unique w m) (lent : Lent w m)
    {anc : Ancestry} {h : Holder} (mutable : Bool) {right : Loan}
    {activeLeft activeRight : List Nat} (cuts : ∀ t ∈ right.sources, WellCut t)
    (liveRight : ∀ p ∈ right.parents, p.retired = none → p.holder ∈ activeRight)
    (names : Names w m h) (cut : WellCut h.source) (links : LinkSound w m anc h) :
    LinkSound w m (joinedHistory anc (fun k => k ∉ activeLeft ∧ k ∈ activeRight))
      { h with links := (joinLoan (h.loan mutable) right activeLeft activeRight).parents } := by
  refine ⟨Or.inl links.self, ?_⟩
  intro p inside excuses owned permits
  have sound :=
    joinLoan_left_sound (left := h.loan mutable) (right := right) (activeLeft := activeLeft)
      (activeRight := activeRight) unique lent cuts liveRight (List.Mem.head _) owned cut names
      ((loanSound_iff (h := h) mutable owned).mpr links)
  exact sound.proven p inside excuses permits

/-- A holder of the other state keeps it too. -/
theorem joined_holder_right {w : World} {m : Mem} (unique : Unique w m) (lent : Lent w m)
    {anc : Ancestry} {h : Holder} (mutable : Bool) {left : Loan}
    {activeLeft activeRight : List Nat} (holder : left.holder = h.id)
    (cuts : ∀ t ∈ left.sources, WellCut t)
    (liveLeft : ∀ p ∈ left.parents, p.retired = none → p.holder ∈ activeLeft)
    (names : Names w m h) (cut : WellCut h.source) (links : LinkSound w m anc h) :
    LinkSound w m (joinedHistory anc (fun k => k ∉ activeRight ∧ k ∈ activeLeft))
      { h with links := (joinLoan left (h.loan mutable) activeLeft activeRight).parents } := by
  refine ⟨Or.inl links.self, ?_⟩
  intro p inside excuses owned permits
  have sound :=
    joinLoan_right_sound (left := left) (right := h.loan mutable) (activeLeft := activeLeft)
      (activeRight := activeRight) unique lent holder.symm cuts liveLeft (List.Mem.head _) owned
      cut names ((loanSound_iff (h := h) mutable owned).mpr links)
  have descends := sound.proven p inside excuses permits
  have holders : (joinLoan left (h.loan mutable) activeLeft activeRight).holder = h.id := holder
  rw [holders] at descends
  exact descends

/-! ## A backedge -/

/-- A list with no element twice, inside a list no longer than it, has all
    of that list. -/
theorem covers_of_distinct {α : Type} :
    ∀ (a b : List α), a.Nodup → (∀ x ∈ a, x ∈ b) → a.length = b.length → ∀ y ∈ b, y ∈ a
  | [], b, _, _, length, y, inside => by
      have empty : b = [] := List.eq_nil_of_length_eq_zero length.symm
      rw [empty] at inside
      cases inside
  | x :: a, b, distinct, sub, length, y, inside => by
      obtain ⟨fresh, rest⟩ := List.nodup_cons.mp distinct
      obtain ⟨before, after, split⟩ := List.append_of_mem (sub x (List.Mem.head _))
      have smaller : ∀ z ∈ a, z ∈ before ++ after := by
        intro z hz
        have member : z ∈ before ++ x :: after := split ▸ sub z (List.Mem.tail _ hz)
        cases List.mem_append.mp member with
        | inl l => exact List.mem_append.mpr (Or.inl l)
        | inr r =>
            cases r with
            | head => exact absurd hz fresh
            | tail _ later => exact List.mem_append.mpr (Or.inr later)
      have shorter : a.length = (before ++ after).length := by
        have total : (x :: a).length = (before ++ x :: after).length := split ▸ length
        simp only [List.length_cons, List.length_append] at total
        rw [List.length_append]
        omega
      have member : y ∈ before ++ x :: after := split ▸ inside
      cases List.mem_append.mp member with
      | inl l =>
          exact List.Mem.tail _
            (covers_of_distinct a _ rest smaller shorter y (List.mem_append.mpr (Or.inl l)))
      | inr r =>
          cases r with
          | head => exact List.Mem.head _
          | tail _ later =>
              exact List.Mem.tail _
                (covers_of_distinct a _ rest smaller shorter y (List.mem_append.mpr (Or.inr later)))

theorem sameSet_sub {α : Type} [DecidableEq α] {a b : List α} (same : sameSet a b = true) :
    a.length = b.length ∧ ∀ x ∈ a, x ∈ b := by
  simp only [sameSet, Bool.and_eq_true, decide_eq_true_eq, List.all_eq_true] at same
  exact same

/-- A backedge keeps the link invariant. `validate_merge` accepts a backedge
    only where the loan of the loop entry equals the loan the backedge
    brings: every link of the entry loan is a link of that loan, so the
    entry loan has the invariant for the reference the backedge brings. The
    next iteration starts from the entry loan. -/
theorem backedge_sound {w : World} {m : Mem} {anc : Ancestry} {entry back : Loan} {cell : Cell}
    (same : entry.same back = true) (sound : LoanSound w m anc back cell) :
    LoanSound w m anc entry cell := by
  simp only [Loan.same, Bool.and_eq_true, decide_eq_true_eq] at same
  obtain ⟨⟨⟨holder, _⟩, _⟩, parents⟩ := same
  exact loanSound_of_links holder (sameSet_sub parents).2 sound

/-- The entry loan has the sources the backedge's loan has, where its own
    are distinct, as `normalize_sources` leaves them. -/
theorem backedge_sources {entry back : Loan} (same : entry.same back = true)
    (distinct : entry.sources.Nodup) {s : SourceBound} :
    s ∈ back.sources ↔ s ∈ entry.sources := by
  simp only [Loan.same, Bool.and_eq_true, decide_eq_true_eq] at same
  obtain ⟨⟨⟨_, sources⟩, _⟩, _⟩ := same
  obtain ⟨length, sub⟩ := sameSet_sub sources
  exact ⟨covers_of_distinct _ _ distinct sub length s, sub s⟩

end Vva.ReferentCut
