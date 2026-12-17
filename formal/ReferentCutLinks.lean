import ReferentCutSound

/-!
# The link invariant is kept

`ReferentCutSound` assumes `LinkSound` of the accessing holder. Here it is a
property of the loans the kernel records:

- `stepped_link_sound`, `copied_link_sound` (in `ReferentCutSound`): one
  step of the walk through a holder gathers no definite link that can excuse
  but to that holder's loan or to a loan its reference descends from, also
  where a shared borrow copies the reference in a shared holder;
- `borrow_linkSound`: the loan `Op::Borrow` records through a holder with
  one source has the invariant under the history the borrow leaves, and
  `borrow_frame`: no other holder loses it (`reborrow_linkSound` in
  `ReferentCutJoins` is the borrow through a holder with several);
- `outlive_linkSound`: a holder that outlives an ended loan keeps it, with
  the links `remove_place` leaves and the history that names the ended loan
  by its record;
- `recorded_kept`: every loan state reached by borrows and ends from the
  loans of the parameters has the invariant, no live link to a holder
  without a loan, and no descent from a live loan of such a holder;
- `recorded_access_untouched`, `recorded_write_unread`: the two access
  theorems for those states, with no link assumption.
-/

namespace Vva.ReferentCut

/-! ## A borrow -/

/-- The links of the loan a borrow records are among the links one step of
    the walk gathers, or among those of a copy where a shared borrow went
    through a shared holder: `prune_covered` only drops, and a shared borrow
    keeps them all or none. -/
theorem borrowLoan_links {holder : Nat} {source : SourceBound} {links : List Parent}
    {exclusive : Bool} {rest : Path} {dst : Nat} {mutable : Bool} {p : Parent}
    (inside : p ∈ (borrowLoan holder [source] links exclusive rest dst mutable).parents) :
    p ∈ steppedLinks holder source links ∨
      (mutable = false ∧ exclusive = false ∧ p ∈ copiedLinks holder [source] source links) := by
  cases mutable with
  | true =>
      have member : p ∈ (resolvePlace holder [source] links rest).parents :=
        (List.mem_filter.mp inside).1
      exact Or.inl member
  | false =>
      have member : p ∈ (resolveSharedBorrow holder [source] links exclusive rest).parents :=
        (List.mem_filter.mp inside).1
      rw [resolveSharedBorrow_single] at member
      by_cases read : (endName source rest).read = true
      · simp [read] at member
      · cases exclusive with
        | true => exact Or.inl (by simpa [read] using member)
        | false => exact Or.inr ⟨rfl, rfl, by simpa [read] using member⟩

/-- The source of the new loan: the name of the place, with its cut. -/
theorem borrow_source (h : Held) (wellCut : WellCut h.holder.source) (rest : Path)
    (dst : Nat) (mutable : Bool) (cell : Cell) :
    WellCut (h.borrow rest dst mutable cell).holder.source ∧
      (h.borrow rest dst mutable cell).holder.source.root = h.holder.source.root ∧
      (h.borrow rest dst mutable cell).holder.source.path = h.holder.source.path ++ rest :=
  have named := endName_wellCut wellCut rest
  ⟨named.1, named.2.1, named.2.2.1⟩

/-- The new holder points to the cell its source names. -/
theorem borrow_names {w : World} {m : Mem} (h : Held) (wellCut : WellCut h.holder.source)
    {rest : Path} (dst : Nat) (mutable : Bool) {cell : Cell}
    (named : den w m h.holder.source.root (h.holder.source.path ++ rest) = some cell) :
    Names w m (h.borrow rest dst mutable cell).holder := by
  obtain ⟨_, root, path⟩ := borrow_source h wellCut rest dst mutable cell
  show den w m (h.borrow rest dst mutable cell).holder.source.root
    (h.borrow rest dst mutable cell).holder.source.path = some cell
  rw [root, path]
  exact named

/-- A borrow keeps the link invariant. The loan the kernel records for a
    borrow through `h` has it under the history the borrow leaves: the new
    reference descends from its own loan and from what the reference in `h`
    descends from. This holds for an exclusive borrow, for a shared borrow
    through an exclusive holder, and for a shared borrow through a shared
    holder, which copies the reference in it. -/
theorem borrow_linkSound {w : World} {m : Mem} {anc : Ancestry} {h : Held}
    (links : LinkSound w m anc h.holder) (names : Names w m h.holder)
    (wellCut : WellCut h.holder.source) (rest : Path) (dst : Nat) (mutable : Bool)
    (cell : Cell) :
    LinkSound w m (borrowedHistory anc dst h.holder.id)
      (h.borrow rest dst mutable cell).holder := by
  refine ⟨?_, ?_⟩
  · show borrowedHistory anc dst h.holder.id dst dst none
    unfold borrowedHistory
    rw [if_pos rfl]
    exact Or.inl ⟨rfl, rfl⟩
  · intro p inside excuses owned permits
    rw [(borrow_source h wellCut rest dst mutable cell).2.2] at owned
    have descends : anc h.holder.id p.holder p.retired := by
      cases borrowLoan_links inside with
      | inl stepped =>
          exact stepped_link_sound links names (owned_append_left owned) stepped excuses
            permits.1
      | inr copied =>
          exact copied_link_sound links names (owned_append_left owned) copied.2.2 excuses
            permits.1
    show borrowedHistory anc dst h.holder.id dst p.holder p.retired
    unfold borrowedHistory
    rw [if_pos rfl]
    exact Or.inr descends

/-- A borrow into another holder changes nothing for this one. -/
theorem borrow_frame {w : World} {m : Mem} {anc : Ancestry} {g : Holder} {dst : Nat}
    (through : Nat) (apart : g.id ≠ dst) (links : LinkSound w m anc g) :
    LinkSound w m (borrowedHistory anc dst through) g := by
  refine ⟨?_, ?_⟩
  · show borrowedHistory anc dst through g.id g.id none
    unfold borrowedHistory
    rw [if_neg apart]
    exact links.self
  · intro p inside excuses owned permits
    show borrowedHistory anc dst through g.id p.holder p.retired
    unfold borrowedHistory
    rw [if_neg apart]
    exact links.proven p inside excuses owned permits

/-! ## The end of a holder -/

/-- What `remove_place` leaves of a link: it stays if it was no live link to
    the ended holder, and a live link to it is retired with the ended loan's
    record. None stays live for the ended holder. -/
theorem endChild_links {old : Loan} {instruction : Nat} {child : Loan} {p : Parent}
    (inside : p ∈ (endChild old instruction child).parents) :
    (p ∈ child.parents ∧ p.live old.holder = false) ∨
      ∃ q ∈ child.parents, q.live old.holder = true ∧
        p = { q with retired := some (old.record instruction) } := by
  unfold endChild at inside
  by_cases linked : child.parents.any (fun p => p.live old.holder) = true
  · rw [if_pos linked] at inside
    have member :
        p ∈ (if (old.mutable || overlapsSources old.sources child.sources) = true then
              retireParent child.parents old instruction
            else dropParent child.parents old.holder) :=
      (List.mem_filter.mp inside).1
    by_cases retire : (old.mutable || overlapsSources old.sources child.sources) = true
    · rw [if_pos retire] at member
      obtain ⟨q, hq, e⟩ := List.mem_map.mp member
      by_cases live : q.live old.holder = true
      · rw [if_pos live] at e
        exact Or.inr ⟨q, hq, live, e.symm⟩
      · rw [if_neg live] at e
        rw [← e]
        exact Or.inl ⟨hq, Bool.eq_false_iff.mpr live⟩
    · rw [if_neg retire] at member
      obtain ⟨hp, dead⟩ := List.mem_filter.mp member
      simp only [Bool.not_eq_true'] at dead
      exact Or.inl ⟨hp, dead⟩
  · rw [if_neg linked] at inside
    refine Or.inl ⟨inside, ?_⟩
    cases live : p.live old.holder with
    | false => rfl
    | true => exact absurd (List.any_eq_true.mpr ⟨p, inside, live⟩) linked

theorem ended_of_other {anc : Ancestry} {ended : Nat} {old : RetiredLoan} {child : Nat}
    {p : Parent} (other : p.live ended = false) (descends : anc child p.holder p.retired) :
    endedHistory anc ended old child p.holder p.retired := by
  unfold endedHistory
  by_cases same : p.holder = ended
  · rw [if_pos same]
    cases retired : p.retired with
    | none =>
        have live : p.live ended = true := by
          simp [Parent.live, retired, same]
        rw [live] at other
        cases other
    | some record =>
        rw [retired, same] at descends
        exact Or.inl descends
  · rw [if_neg same]
    exact descends

theorem ended_of_live {anc : Ancestry} {ended : Nat} {old : RetiredLoan} {child : Nat}
    {p : Parent} (live : p.live ended = true) (descends : anc child p.holder p.retired) :
    endedHistory anc ended old child p.holder (some old) := by
  simp only [Parent.live, Bool.and_eq_true, decide_eq_true_eq,
    Option.isNone_iff_eq_none] at live
  rw [live.1, live.2] at descends
  rw [live.2]
  unfold endedHistory
  rw [if_pos rfl]
  exact Or.inr ⟨rfl, descends⟩

/-- The end of a holder keeps the link invariant of every other holder. Its
    links to the ended loan are retired or dropped, and the history names
    the ended loan by the same record. -/
theorem outlive_linkSound {w : World} {m : Mem} {anc : Ancestry} {g : Held} {old : Loan}
    (instruction : Nat) (apart : g.holder.id ≠ old.holder)
    (links : LinkSound w m anc g.holder) :
    LinkSound w m (endedHistory anc old.holder (old.record instruction))
      (g.outlive old instruction).holder := by
  refine ⟨?_, ?_⟩
  · show endedHistory anc old.holder (old.record instruction) g.holder.id g.holder.id none
    unfold endedHistory
    rw [if_neg apart]
    exact links.self
  · intro p inside excuses owned permits
    have member : p ∈ (endChild old instruction g.loan).parents := inside
    cases endChild_links member with
    | inl kept => exact ended_of_other kept.2 (links.proven p kept.1 excuses owned permits)
    | inr retired =>
        obtain ⟨q, hq, live, e⟩ := retired
        rw [e] at permits
        have permitted : Permits w m q g.holder.cell := permits
        have alive : q.excuses = true := by
          simp only [Parent.live, Bool.and_eq_true, Option.isNone_iff_eq_none] at live
          unfold Parent.excuses
          rw [live.1]
        rw [e]
        show endedHistory anc old.holder (old.record instruction) g.holder.id q.holder
          (some (old.record instruction))
        exact ended_of_live live (links.proven q hq alive owned permitted)

/-! ## The loan states the kernel reaches -/

/-- What every reached loan state has. -/
structure Kept (w : World) (m : Mem) (l : Ledger) : Prop where
  /-- Each holder points to the cell its source names, and the cut of the
      source is the first shared dereference. -/
  named : ∀ g ∈ l.held, Names w m g.holder ∧ WellCut g.holder.source
  /-- No step is a join: each loan has the one source its reference came
      by. -/
  single : ∀ g ∈ l.held, g.holder.sources = [g.holder.source]
  /-- The link invariant. -/
  sound : ∀ g ∈ l.held, LinkSound w m l.anc g.holder
  /-- A live link names a holder that holds a loan. -/
  live : ∀ g ∈ l.held, ∀ p ∈ g.holder.links, p.retired = none →
    ∃ k ∈ l.held, k.holder.id = p.holder
  /-- A held reference descends from a live loan only of a holder that holds
      one: no reference is taken to descend from a loan its holder will
      record later. -/
  current : ∀ g ∈ l.held, ∀ k, l.anc g.holder.id k none → ∃ x ∈ l.held, x.holder.id = k

theorem kept_entry {w : World} {m : Mem} {held : List Held}
    (unlinked : ∀ g ∈ held, g.holder.links = [] ∧ Names w m g.holder ∧ WellCut g.holder.source ∧
      g.holder.sources = [g.holder.source]) :
    Kept w m { held := held, anc := fun child holder retired => child = holder ∧ retired = none } := by
  refine ⟨?_, ?_, ?_, ?_, ?_⟩
  · intro g hg
    exact ⟨(unlinked g hg).2.1, (unlinked g hg).2.2.1⟩
  · intro g hg
    exact (unlinked g hg).2.2.2
  · intro g hg
    refine ⟨⟨rfl, rfl⟩, ?_⟩
    intro p inside
    rw [(unlinked g hg).1] at inside
    cases inside
  · intro g hg p inside
    rw [(unlinked g hg).1] at inside
    cases inside
  · intro g hg k descends
    exact ⟨g, hg, descends.1⟩

theorem kept_borrow {w : World} {m : Mem} {l : Ledger} (kept : Kept w m l) {h : Held}
    (hHeld : h ∈ l.held) {rest : Path} {dst : Nat} (mutable : Bool) {cell : Cell}
    (fresh : ∀ g ∈ l.held, g.holder.id ≠ dst)
    (named : den w m h.holder.source.root (h.holder.source.path ++ rest) = some cell) :
    Kept w m (l.borrow h rest dst mutable cell) := by
  obtain ⟨hNames, hCut⟩ := kept.named h hHeld
  refine ⟨?_, ?_, ?_, ?_, ?_⟩
  · intro g hg
    have listed : g ∈ h.borrow rest dst mutable cell :: l.held := hg
    cases listed with
    | head =>
        exact ⟨borrow_names h hCut dst mutable named,
          (borrow_source h hCut rest dst mutable cell).1⟩
    | tail _ later => exact kept.named g later
  · intro g hg
    have listed : g ∈ h.borrow rest dst mutable cell :: l.held := hg
    cases listed with
    | head => rfl
    | tail _ later => exact kept.single g later
  · intro g hg
    have listed : g ∈ h.borrow rest dst mutable cell :: l.held := hg
    cases listed with
    | head => exact borrow_linkSound (kept.sound h hHeld) hNames hCut rest dst mutable cell
    | tail _ later => exact borrow_frame h.holder.id (fresh g later) (kept.sound g later)
  · intro g hg p inside live
    have listed : g ∈ h.borrow rest dst mutable cell :: l.held := hg
    cases listed with
    | head =>
        have from_ :
            (p.holder = h.holder.id ∧ p.retired = none) ∨
              ∃ q ∈ h.holder.links, q.holder = p.holder ∧ q.retired = p.retired := by
          cases borrowLoan_links inside with
          | inl stepped =>
              cases (stepped_from stepped).2 with
              | inl own => exact Or.inl own
              | inr inherited =>
                  obtain ⟨q, hq, holder, retired, _⟩ := inherited
                  exact Or.inr ⟨q, hq, holder, retired⟩
          | inr copied =>
              cases (copied_from copied.2.2).2 with
              | inl own =>
                  rw [own.2] at live
                  cases live
              | inr inherited =>
                  obtain ⟨q, hq, holder, retired, _⟩ := inherited
                  exact Or.inr ⟨q, hq, holder, retired⟩
        cases from_ with
        | inl own => exact ⟨h, List.Mem.tail _ hHeld, own.1.symm⟩
        | inr inherited =>
            obtain ⟨q, hq, holder, retired⟩ := inherited
            obtain ⟨k, hk, e⟩ := kept.live h hHeld q hq (retired.trans live)
            exact ⟨k, List.Mem.tail _ hk, e.trans holder⟩
    | tail _ later =>
        obtain ⟨k, hk, e⟩ := kept.live g later p inside live
        exact ⟨k, List.Mem.tail _ hk, e⟩
  · intro g hg k descends
    have listed : g ∈ h.borrow rest dst mutable cell :: l.held := hg
    cases listed with
    | head =>
        have unfolded : borrowedHistory l.anc dst h.holder.id dst k none := descends
        unfold borrowedHistory at unfolded
        rw [if_pos rfl] at unfolded
        cases unfolded with
        | inl own => exact ⟨h.borrow rest dst mutable cell, List.Mem.head _, own.1.symm⟩
        | inr through =>
            obtain ⟨x, hx, e⟩ := kept.current h hHeld k through
            exact ⟨x, List.Mem.tail _ hx, e⟩
    | tail _ later =>
        have unfolded : borrowedHistory l.anc dst h.holder.id g.holder.id k none := descends
        unfold borrowedHistory at unfolded
        rw [if_neg (fresh g later)] at unfolded
        obtain ⟨x, hx, e⟩ := kept.current g later k unfolded
        exact ⟨x, List.Mem.tail _ hx, e⟩

theorem finish_held {l : Ledger} {k : Held} {instruction : Nat} {x : Held}
    (inside : x ∈ (l.finish k instruction).held) :
    ∃ g ∈ l.held, g.holder.id ≠ k.holder.id ∧ x = g.outlive k.loan instruction := by
  have listed :
      x ∈ (l.held.filter (fun g => decide (g.holder.id ≠ k.holder.id))).map
        (Held.outlive k.loan instruction) := inside
  obtain ⟨g, hg, e⟩ := List.mem_map.mp listed
  obtain ⟨held, apart⟩ := List.mem_filter.mp hg
  exact ⟨g, held, of_decide_eq_true apart, e.symm⟩

theorem finish_keeps {l : Ledger} {k : Held} (instruction : Nat) {g : Held}
    (held : g ∈ l.held) (apart : g.holder.id ≠ k.holder.id) :
    g.outlive k.loan instruction ∈ (l.finish k instruction).held := by
  show g.outlive k.loan instruction ∈
    (l.held.filter (fun g => decide (g.holder.id ≠ k.holder.id))).map
      (Held.outlive k.loan instruction)
  exact List.mem_map.mpr ⟨g, List.mem_filter.mpr ⟨held, decide_eq_true apart⟩, rfl⟩

theorem kept_finish {w : World} {m : Mem} {l : Ledger} (kept : Kept w m l) (k : Held)
    (instruction : Nat) : Kept w m (l.finish k instruction) := by
  refine ⟨?_, ?_, ?_, ?_, ?_⟩
  · intro x hx
    obtain ⟨g, hg, _, e⟩ := finish_held hx
    rw [e]
    exact kept.named g hg
  · intro x hx
    obtain ⟨g, hg, _, e⟩ := finish_held hx
    rw [e]
    exact kept.single g hg
  · intro x hx
    obtain ⟨g, hg, apart, e⟩ := finish_held hx
    rw [e]
    exact outlive_linkSound (old := k.loan) instruction apart (kept.sound g hg)
  · intro x hx p inside live
    obtain ⟨g, hg, _, e⟩ := finish_held hx
    rw [e] at inside
    have member : p ∈ (endChild k.loan instruction g.loan).parents := inside
    cases endChild_links member with
    | inl stays =>
        obtain ⟨y, hy, named⟩ := kept.live g hg p stays.1 live
        have apart : y.holder.id ≠ k.holder.id := by
          intro same
          have alive : p.live k.loan.holder = true := by
            show (p.retired.isNone && decide (p.holder = k.holder.id)) = true
            rw [live, ← named, same]
            simp
          rw [alive] at stays
          cases stays.2
        exact ⟨y.outlive k.loan instruction, finish_keeps instruction hy apart, named⟩
    | inr retired =>
        obtain ⟨q, _, _, e'⟩ := retired
        rw [e'] at live
        cases live
  · intro x hx y descends
    obtain ⟨g, hg, _, e⟩ := finish_held hx
    rw [e] at descends
    have unfolded :
        endedHistory l.anc k.holder.id (k.loan.record instruction) g.holder.id y none :=
      descends
    unfold endedHistory at unfolded
    by_cases same : y = k.holder.id
    · rw [if_pos same] at unfolded
      cases unfolded
    · rw [if_neg same] at unfolded
      obtain ⟨z, hz, named⟩ := kept.current g hg y unfolded
      have apart : z.holder.id ≠ k.holder.id := by
        rw [named]
        exact same
      exact ⟨z.outlive k.loan instruction, finish_keeps instruction hz apart, named⟩

/-- The kernel keeps the link invariant. Every loan state reached from the
    loans of the parameters by borrows through a held reference, exclusive
    or shared, and ends of a held reference has it for every holder. -/
theorem recorded_kept {w : World} {m : Mem} {l : Ledger} (recorded : Recorded w m l) :
    Kept w m l := by
  induction recorded with
  | entry held unlinked => exact kept_entry unlinked
  | borrow h rest dst mutable cell _ hHeld fresh named ih =>
      exact kept_borrow ih hHeld mutable fresh named
  | finish k instruction _ _ ih => exact kept_finish ih k instruction

/-- `admitted_access_untouched` for the loans the kernel records, with no
    link assumption: an access the test admits through a held reference
    touches no cell that a held exclusive loan covers, unless the accessing
    reference descends from that loan. -/
theorem recorded_access_untouched {w : World} {entry now : Mem} {l : Ledger}
    (unique : Unique w entry) (lent : Lent w entry) (stable : Stable w entry now)
    (recorded : Recorded w entry l) {g h : Held} {rest : Path} {write : Bool}
    (gHeld : g ∈ l.held) (hHeld : h ∈ l.held)
    (gOwned : Owned g.holder.source.path) (exclusive : g.mutable = true)
    (admitted : refuses g.loan (h.holder.place rest) write = false) :
    ∀ d, Touches now h.holder rest d → Covers now g.holder d →
      l.anc h.holder.id g.holder.id none :=
  have kept := recorded_kept recorded
  admitted_access_untouched (loan := g.loan) unique lent stable (kept.named g gHeld).1
    (kept.named h hHeld).1 (kept.named g gHeld).2
    (sourced_single (kept.single h hHeld) (kept.named h hHeld).2) gOwned
    (sourced_single (kept.single g gHeld) (kept.named g gHeld).2).held exclusive
    (kept.sound h hHeld) admitted

/-- `admitted_write_unread` for the loans the kernel records. -/
theorem recorded_write_unread {w : World} {entry now : Mem} {l : Ledger}
    (unique : Unique w entry) (lent : Lent w entry) (stable : Stable w entry now)
    (recorded : Recorded w entry l) {g h : Held} {rest : Path}
    (gHeld : g ∈ l.held) (hHeld : h ∈ l.held)
    (target : Owned (h.holder.source.path ++ rest))
    (admitted : refuses g.loan (h.holder.place rest) true = false) :
    ∀ d, Writes now h.holder rest d → Reads now g.holder d →
      l.anc h.holder.id g.holder.id none :=
  have kept := recorded_kept recorded
  admitted_write_unread (loan := g.loan) unique lent stable (kept.named g gHeld).1
    (kept.named h hHeld).1 (kept.named g gHeld).2
    (sourced_single (kept.single h hHeld) (kept.named h hHeld).2) target
    (sourced_single (kept.single g gHeld) (kept.named g gHeld).2).held
    (kept.sound h hHeld) admitted

end Vva.ReferentCut
