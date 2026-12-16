import ReferentCutGhost

/-!
# Soundness of the cut of a stored shared reference

Under the three facts, and with exclusive storage a tree:

- `cut_separation`: the overlap the cut removes is no overlap in memory;
- `admitted_access_untouched`: an access the kernel test admits touches no
  cell that a live exclusive loan covers;
- `admitted_write_unread`: a write the kernel test admits changes no cell
  that a live shared loan may read;
- `external_write_same`, `body_stable`: fact 2 follows from
  `check_external_write`.
-/

namespace Vva.ReferentCut

/-! ## Paths -/

theorem owned_nil : Owned [] := by
  intro h
  cases h

theorem owned_head {p : Proj} {rest : Path} (h : Owned (p :: rest)) :
    p ≠ Proj.deref true := by
  intro e
  apply h
  rw [e]
  exact List.Mem.head _

theorem owned_tail {p : Proj} {rest : Path} (h : Owned (p :: rest)) : Owned rest :=
  fun inside => h (List.Mem.tail _ inside)

theorem owned_cons {p : Proj} {rest : Path} (hp : p ≠ Proj.deref true)
    (hr : Owned rest) : Owned (p :: rest) := by
  intro h
  cases h with
  | head => exact hp rfl
  | tail _ inside => exact hr inside

theorem owned_append_left {a b : Path} (h : Owned (a ++ b)) : Owned a :=
  fun inside => h (List.mem_append.mpr (Or.inl inside))

theorem owned_append_right {a b : Path} (h : Owned (a ++ b)) : Owned b :=
  fun inside => h (List.mem_append.mpr (Or.inr inside))

theorem owned_append {a b : Path} (ha : Owned a) (hb : Owned b) : Owned (a ++ b) :=
  fun inside => (List.mem_append.mp inside).elim ha hb

theorem not_owned_shared (s t : Path) : ¬ Owned (s ++ Proj.deref true :: t) :=
  fun h => h (List.mem_append.mpr (Or.inr (List.Mem.head _)))

/-- A path stays in the storage, or has a first shared dereference. -/
theorem split_shared :
    ∀ p : Path, Owned p ∨ ∃ s t, p = s ++ Proj.deref true :: t ∧ Owned s
  | [] => Or.inl owned_nil
  | x :: rest =>
      if hx : x = Proj.deref true then
        Or.inr ⟨[], rest, by rw [hx]; rfl, owned_nil⟩
      else
        match split_shared rest with
        | Or.inl h => Or.inl (owned_cons hx h)
        | Or.inr ⟨s, t, e, hs⟩ =>
            Or.inr ⟨x :: s, t, by rw [e]; rfl, owned_cons hx hs⟩

/-- An owned prefix of a path ends before its first shared dereference. -/
theorem owned_prefix_of_split :
    ∀ (n : Path) {z s t : Path}, Owned n →
      n ++ z = s ++ Proj.deref true :: t → ∃ u, s = n ++ u
  | [], _, s, _, _, _ => ⟨s, rfl⟩
  | x :: n, z, [], t, hn, e => by
      have e' : x :: (n ++ z) = Proj.deref true :: t := e
      injection e' with hx _
      exact absurd hx (owned_head hn)
  | x :: n, z, y :: s, t, hn, e => by
      have e' : x :: (n ++ z) = y :: (s ++ Proj.deref true :: t) := e
      injection e' with hxy hrest
      obtain ⟨u, hu⟩ := owned_prefix_of_split n (owned_tail hn) hrest
      exact ⟨u, by rw [hu, hxy]; rfl⟩

theorem prefix_of_length_le :
    ∀ (a : Path) {z s y : Path}, a ++ z = s ++ y → a.length ≤ s.length →
      ∃ u, s = a ++ u
  | [], _, s, _, _, _ => ⟨s, rfl⟩
  | x :: a, z, [], y, _, hl => by
      exact absurd hl (Nat.not_succ_le_zero _)
  | x :: a, z, v :: s, y, e, hl => by
      have e' : x :: (a ++ z) = v :: (s ++ y) := e
      injection e' with hxv hrest
      obtain ⟨u, hu⟩ := prefix_of_length_le a hrest (Nat.le_of_succ_le_succ hl)
      exact ⟨u, by rw [hu, hxv]; rfl⟩

theorem cutOf_owned : ∀ {p : Path}, Owned p → cutOf p = 0
  | [], _ => rfl
  | x :: rest, h => by
      have hx : x ≠ Proj.deref true := owned_head h
      have ih : cutOf rest = 0 := cutOf_owned (owned_tail h)
      simp [cutOf, hx, ih]

theorem cutOf_shared :
    ∀ (s : Path) {t : Path}, Owned s →
      cutOf (s ++ Proj.deref true :: t) = s.length + 1
  | [], _, _ => by simp [cutOf]
  | x :: s, t, h => by
      have hx : x ≠ Proj.deref true := owned_head h
      have ih : cutOf (s ++ Proj.deref true :: t) = s.length + 1 :=
        cutOf_shared s (owned_tail h)
      simp [cutOf, hx, ih]

/-! ## The kernel test on names -/

theorem isPrefix_iff {a b : Path} : isPrefix a b = true ↔ ∃ t, b = a ++ t := by
  constructor
  · intro h
    simp only [isPrefix, Bool.and_eq_true, decide_eq_true_eq] at h
    refine ⟨b.drop a.length, ?_⟩
    have split := (List.take_append_drop a.length b).symm
    rw [← h.2] at split
    exact split
  · intro h
    obtain ⟨t, e⟩ := h
    rw [e]
    simp [isPrefix]

theorem pathOverlaps_of_append_eq :
    ∀ (a c : Path) {b d : Path}, a ++ b = c ++ d → pathOverlaps a c = true
  | [], c, _, _, _ => by cases c <;> rfl
  | _ :: _, [], _, _, _ => rfl
  | x :: a, y :: c, b, d, e => by
      have e' : x :: (a ++ b) = y :: (c ++ d) := e
      injection e' with hxy hrest
      simp [pathOverlaps, hxy, pathOverlaps_of_append_eq a c hrest]

/-- Two storage names that are prefixes of one path overlap. -/
theorem overlapsBound_storage {a g : SourceBound} (ha : a.cut = 0) (hg : g.cut = 0)
    (root : a.root = g.root) (paths : pathOverlaps a.path g.path = true) :
    overlapsBound a [g] = true := by
  simp [overlapsBound, overlaps, holdsReference, ha, hg, root, paths]

/-- `holds_reference` says what its comment says: the storage name is a
    prefix of the storage of the first shared reference on the referent's
    path. -/
theorem holdsReference_storage {a b : SourceBound} (wb : WellCut b)
    (held : holdsReference a b = true) :
    ∃ s t u, b.path = s ++ Proj.deref true :: t ∧ Owned s ∧ s = a.path ++ u := by
  simp only [holdsReference, Bool.and_eq_true, decide_eq_true_eq] at held
  obtain ⟨short, pre⟩ := held
  obtain ⟨z, hz⟩ := isPrefix_iff.mp pre
  cases split_shared b.path with
  | inl owned =>
      rw [wb, cutOf_owned owned] at short
      exact absurd short (Nat.not_lt_zero _)
  | inr h =>
      obtain ⟨s, t, e, hs⟩ := h
      rw [wb, e, cutOf_shared s hs] at short
      have le : a.path.length ≤ s.length := Nat.le_of_lt_succ short
      obtain ⟨u, hu⟩ := prefix_of_length_le a.path (hz.symm.trans e) le
      exact ⟨s, t, u, e, hs, hu⟩

/-! ## `name_cut` -/

theorem scan_cut {source : SourceBound} (hcut : source.cut ≠ 0) :
    ∀ (todo : Path) (index : Nat) (read : Bool) (storage : Option SourceBound),
      (nameCutScan source index todo read storage).source = source ∧
        (nameCutScan source index todo read storage).storage = storage
  | [], _, _, _ => ⟨rfl, rfl⟩
  | p :: rest, index, read, storage => by
      by_cases hp : p = Proj.deref true
      · simp only [nameCutScan, hp, if_true, hcut, if_false]
        exact scan_cut hcut rest (index + 1) true storage
      · simp only [nameCutScan, hp, if_false]
        exact scan_cut hcut rest (index + 1) read storage

theorem scan_owned (source : SourceBound) :
    ∀ (todo : Path) (index : Nat) (read : Bool) (storage : Option SourceBound),
      Owned todo →
      nameCutScan source index todo read storage =
        { source := source, read := read, storage := storage }
  | [], _, _, _, _ => rfl
  | p :: rest, index, read, storage, h => by
      have hp : p ≠ Proj.deref true := owned_head h
      simp only [nameCutScan, hp, if_false]
      exact scan_owned source rest (index + 1) read storage (owned_tail h)

theorem scan_shared {source : SourceBound} (hcut : source.cut = 0) :
    ∀ (s t : Path) (index : Nat) (read : Bool) (storage : Option SourceBound),
      Owned s →
      (nameCutScan source index (s ++ Proj.deref true :: t) read storage).source =
          { source with cut := index + s.length + 1 } ∧
        (nameCutScan source index (s ++ Proj.deref true :: t) read storage).storage =
          some { root := source.root, path := source.path.take (index + s.length),
                 cut := 0 }
  | [], t, index, read, storage, _ => by
      have step :
          nameCutScan source index ([] ++ Proj.deref true :: t) read storage =
            nameCutScan { source with cut := index + 1 } (index + 1) t true
              (some { root := source.root, path := source.path.take index, cut := 0 }) := by
        simp [nameCutScan, hcut]
      rw [step]
      have named : ({ source with cut := index + 1 } : SourceBound).cut ≠ 0 :=
        Nat.succ_ne_zero index
      exact scan_cut named t (index + 1) true _
  | p :: s, t, index, read, storage, h => by
      have hp : p ≠ Proj.deref true := owned_head h
      have step :
          nameCutScan source index ((p :: s) ++ Proj.deref true :: t) read storage =
            nameCutScan source (index + 1) (s ++ Proj.deref true :: t) read storage := by
        simp [nameCutScan, hp]
      rw [step]
      have ih := scan_shared hcut s t (index + 1) read storage (owned_tail h)
      have shift : index + 1 + s.length = index + (p :: s).length := by
        simp [Nat.add_comm, Nat.add_left_comm]
      rw [shift] at ih
      exact ih

theorem written_start (holder rest : Path) :
    (holder ++ rest).length - rest.length = holder.length := by
  simp

/-- A place that stays in the storage keeps its name and crosses nothing. -/
theorem resolve_owned {holder : SourceBound} {rest : Path} (hrest : Owned rest) :
    resolvePlace holder rest =
      { sources := [{ holder with path := holder.path ++ rest }], crossed := [] } := by
  simp [resolvePlace, nameCut, written_start, scan_owned _ _ _ _ _ hrest]

/-- A source that already has its cut keeps it and crosses nothing. -/
theorem resolve_cut {holder : SourceBound} (rest : Path) (hcut : holder.cut ≠ 0) :
    resolvePlace holder rest =
      { sources := [{ holder with path := holder.path ++ rest }], crossed := [] } := by
  have named : ({ holder with path := holder.path ++ rest } : SourceBound).cut ≠ 0 := hcut
  have scan := scan_cut named rest holder.path.length false none
  simp [resolvePlace, nameCut, written_start, scan.1, scan.2]

/-- A place in the storage that reads a stored shared reference: the cut is
    that dereference and the crossed storage is the place of the reference. -/
theorem resolve_shared {holder : SourceBound} {s t : Path} (hcut : holder.cut = 0)
    (hs : Owned s) :
    resolvePlace holder (s ++ Proj.deref true :: t) =
      { sources :=
          [{ root := holder.root, path := holder.path ++ (s ++ Proj.deref true :: t),
             cut := holder.path.length + s.length + 1 }]
        crossed :=
          [({ root := holder.root, path := holder.path ++ (s ++ Proj.deref true :: t),
              cut := holder.path.length + s.length + 1 },
            { root := holder.root, path := holder.path ++ s, cut := 0 })] } := by
  have named :
      ({ holder with path := holder.path ++ (s ++ Proj.deref true :: t) } : SourceBound).cut = 0 :=
    hcut
  have scan := scan_shared named s t holder.path.length false none hs
  have taken :
      (holder.path ++ (s ++ Proj.deref true :: t)).take (holder.path.length + s.length) =
        holder.path ++ s := by
    rw [← List.append_assoc, ← List.length_append]
    exact List.take_left
  simp only [taken] at scan
  simp [resolvePlace, nameCut, written_start, scan.1, scan.2]

/-- The typed walk keeps the cut at the first shared dereference, and a
    crossed storage is a storage name. -/
theorem resolvePlace_wellCut {holder : SourceBound} (wellCut : WellCut holder)
    (rest : Path) :
    (∀ source ∈ (resolvePlace holder rest).sources,
        WellCut source ∧ source.root = holder.root ∧ source.path = holder.path ++ rest) ∧
      (∀ entry ∈ (resolvePlace holder rest).crossed,
        entry.2.cut = 0 ∧ Owned entry.2.path) := by
  cases split_shared holder.path with
  | inr h =>
      obtain ⟨s, t, e, hs⟩ := h
      have hcut : holder.cut ≠ 0 := by
        rw [wellCut, e, cutOf_shared s hs]
        exact Nat.succ_ne_zero _
      rw [resolve_cut rest hcut]
      refine ⟨?_, ?_⟩
      · intro source inside
        simp only [List.mem_singleton] at inside
        rw [inside]
        refine ⟨?_, rfl, rfl⟩
        show holder.cut = cutOf (holder.path ++ rest)
        rw [wellCut, e, List.append_assoc]
        show cutOf (s ++ Proj.deref true :: t) = cutOf (s ++ Proj.deref true :: (t ++ rest))
        rw [cutOf_shared s hs, cutOf_shared s hs]
      · intro entry inside
        cases inside
  | inl owned =>
      have hcut : holder.cut = 0 := by rw [wellCut]; exact cutOf_owned owned
      cases split_shared rest with
      | inl hrest =>
          rw [resolve_owned hrest]
          refine ⟨?_, ?_⟩
          · intro source inside
            simp only [List.mem_singleton] at inside
            rw [inside]
            refine ⟨?_, rfl, rfl⟩
            show holder.cut = cutOf (holder.path ++ rest)
            rw [hcut, cutOf_owned (owned_append owned hrest)]
          · intro entry inside
            cases inside
      | inr h =>
          obtain ⟨s, t, e, hs⟩ := h
          rw [e, resolve_shared hcut hs]
          refine ⟨?_, ?_⟩
          · intro source inside
            simp only [List.mem_singleton] at inside
            rw [inside]
            refine ⟨?_, rfl, rfl⟩
            show holder.path.length + s.length + 1 =
              cutOf (holder.path ++ (s ++ Proj.deref true :: t))
            rw [← List.append_assoc, cutOf_shared (holder.path ++ s) (owned_append owned hs),
              List.length_append]
          · intro entry inside
            simp only [List.mem_singleton] at inside
            rw [inside]
            exact ⟨rfl, owned_append owned hs⟩

/-! ## Memory -/

theorem addr_append (m : Mem) :
    ∀ (p q : Path) (c : Cell),
      addr m c (p ++ q) = (addr m c p).bind (fun d => addr m d q)
  | [], _, _ => rfl
  | Proj.field index :: p, q, c => by
      show addr m (c.ext index) (p ++ q) = (addr m (c.ext index) p).bind _
      exact addr_append m p q (c.ext index)
  | Proj.deref shared :: p, q, c => by
      show (match m c with
            | Val.ref target kind => if kind = shared then addr m target (p ++ q) else none
            | Val.data => none) =
          (match m c with
            | Val.ref target kind => if kind = shared then addr m target p else none
            | Val.data => none).bind _
      cases m c with
      | data => rfl
      | ref target kind =>
          by_cases hk : kind = shared
          · simp only [hk, if_true]
            exact addr_append m p q target
          · simp only [hk, if_false]
            rfl

/-- Fact 2 at work: what a holder reaches now has the name it had at entry. -/
theorem holder_name {w : World} {entry now : Mem} {h : Holder}
    (stable : Stable w entry now) (names : Names w entry h) (x : Path) :
    addr now h.cell x = den w entry h.source.root (h.source.path ++ x) := by
  have held : addr now (w.base h.source.root) h.source.path = some h.cell := by
    have same := stable h.source.root h.source.path
    unfold den at same
    rw [same]
    exact names
  have through : den w now h.source.root (h.source.path ++ x) = addr now h.cell x := by
    unfold den
    rw [addr_append, held]
    rfl
  rw [← through]
  exact stable _ _

/-- Facts 0 and 1: a cell of the storage has its one owned name and no
    other name at all. -/
theorem storage_name_unique {w : World} {m : Mem} (unique : Unique w m)
    (lent : Lent w m) {r₁ r₂ : Nat} {x y : Path} {d : Cell} (hx : Owned x)
    (dx : den w m r₁ x = some d) (dy : den w m r₂ y = some d) :
    r₁ = r₂ ∧ x = y := by
  cases split_shared y with
  | inl hy => exact unique r₁ r₂ x y d hx hy dx dy
  | inr h =>
      obtain ⟨s, t, e, hs⟩ := h
      rw [e] at dy
      exact absurd dx (lent r₂ r₁ s t x d hs hx dy)

/-! ## The removed overlap -/

/-- The overlap the cut removes is no overlap in memory: a storage name that
    `holds_reference` separates from a referent name shares no cell with it,
    whatever is reached from the referent. Facts 1 and 2 carry it. -/
theorem cut_separation {w : World} {entry now : Mem} (lent : Lent w entry)
    (stable : Stable w entry now) {a b : SourceBound} (wb : WellCut b)
    (held : holdsReference a b = true) :
    ∀ d, (∃ e, Owned e ∧ den w now a.root (a.path ++ e) = some d) →
      ¬ (∃ e, den w now b.root (b.path ++ e) = some d) := by
  intro d storage referent
  obtain ⟨s, t, u, eb, hs, es⟩ := holdsReference_storage wb held
  obtain ⟨e, he, da⟩ := storage
  obtain ⟨e', db⟩ := referent
  rw [stable] at da db
  have ownedA : Owned a.path := by
    apply owned_append_left (b := u)
    rw [← es]
    exact hs
  rw [eb, List.append_assoc] at db
  exact lent b.root a.root s (t ++ e') (a.path ++ e) d hs (owned_append ownedA he) db da

/-! ## The access test -/

/-- The kernel refuses when a cell of a loan's storage is named through the
    accessed place: by the source if the place stays in the storage, by the
    crossed storage if it reads a stored shared reference. -/
theorem refuses_storage_overlap {holder g : SourceBound} {rest a e' : Path}
    {mutable write : Bool} (wellCut : WellCut holder) (gcut : g.cut = 0)
    (root : holder.root = g.root) (owned : Owned (holder.path ++ a))
    (same : holder.path ++ a = g.path ++ e')
    (along : (∃ z, rest = a ++ z) ∨ (∃ e, a = rest ++ e))
    (active : (write || mutable) = true) :
    refuses { sources := [g], mutable := mutable } (resolvePlace holder rest) write = true := by
  have ownedHolder : Owned holder.path := owned_append_left owned
  have ownedA : Owned a := owned_append_right owned
  have hcut : holder.cut = 0 := by rw [wellCut]; exact cutOf_owned ownedHolder
  cases split_shared rest with
  | inl hrest =>
      rw [resolve_owned hrest]
      have paths : pathOverlaps (holder.path ++ rest) g.path = true := by
        cases along with
        | inl h =>
            obtain ⟨z, hz⟩ := h
            apply pathOverlaps_of_append_eq (holder.path ++ rest) g.path (b := []) (d := e' ++ z)
            rw [hz, List.append_nil, ← List.append_assoc, same, List.append_assoc]
        | inr h =>
            obtain ⟨e, he⟩ := h
            apply pathOverlaps_of_append_eq (holder.path ++ rest) g.path (b := e) (d := e')
            rw [List.append_assoc, ← he, same]
      have hit := overlapsBound_storage
        (a := { holder with path := holder.path ++ rest }) (g := g) hcut gcut root paths
      simp [refuses, conflicts, conflictsAt, active, hit]
  | inr h =>
      obtain ⟨s, t, hrest, hs⟩ := h
      have before : ∃ u, s = a ++ u := by
        cases along with
        | inl h =>
            obtain ⟨z, hz⟩ := h
            exact owned_prefix_of_split a ownedA (hz.symm.trans hrest)
        | inr h =>
            obtain ⟨e, he⟩ := h
            apply absurd ownedA
            rw [he, hrest, List.append_assoc]
            exact not_owned_shared s (t ++ e)
      obtain ⟨u, hu⟩ := before
      rw [hrest, resolve_shared hcut hs]
      have paths : pathOverlaps (holder.path ++ s) g.path = true := by
        apply pathOverlaps_of_append_eq (holder.path ++ s) g.path (b := []) (d := e' ++ u)
        rw [hu, List.append_nil, ← List.append_assoc, same, List.append_assoc]
      have hit := overlapsBound_storage
        (a := { root := holder.root, path := holder.path ++ s, cut := 0 }) (g := g)
        rfl gcut root paths
      simp [refuses, crossedConflicts, conflictsAt, active, hit]

/-- An access the kernel test admits touches no cell that a live exclusive
    loan covers. `g` holds the exclusive loan, whose source names storage;
    the access is to `h.* ++ rest`, a read or a write. -/
theorem admitted_access_untouched {w : World} {entry now : Mem}
    (unique : Unique w entry) (lent : Lent w entry) (stable : Stable w entry now)
    {g h : Holder} {rest : Path} {write : Bool}
    (gNames : Names w entry g) (hNames : Names w entry h)
    (gCut : WellCut g.source) (hCut : WellCut h.source)
    (gOwned : Owned g.source.path)
    (admitted :
      refuses { sources := [g.source], mutable := true }
        (resolvePlace h.source rest) write = false) :
    ∀ d, Touches now h rest d → ¬ Covers now g d := by
  intro d touched covered
  obtain ⟨e', he', dg⟩ := covered
  rw [holder_name stable gNames] at dg
  have gName : Owned (g.source.path ++ e') := owned_append gOwned he'
  have gcut : g.source.cut = 0 := by rw [gCut]; exact cutOf_owned gOwned
  have key : ∀ a, den w entry h.source.root (h.source.path ++ a) = some d →
      ((∃ z, rest = a ++ z) ∨ (∃ e, a = rest ++ e)) → False := by
    intro a da along
    obtain ⟨root, same⟩ := storage_name_unique unique lent gName dg da
    have hName : Owned (h.source.path ++ a) := by rw [← same]; exact gName
    have refused := refuses_storage_overlap (mutable := true) (write := write)
      hCut gcut root.symm hName same.symm along (by simp)
    rw [refused] at admitted
    cases admitted
  cases touched with
  | inl t =>
      obtain ⟨a, kind, b, hrest, da⟩ := t
      rw [holder_name stable hNames] at da
      exact key a da (Or.inl ⟨_, hrest⟩)
  | inr t =>
      obtain ⟨e, da⟩ := t
      rw [holder_name stable hNames] at da
      exact key (rest ++ e) da (Or.inr ⟨e, rfl⟩)

/-- A write, a move or an exclusive borrow the kernel test admits changes no
    cell that a live shared loan may read. The written place names storage. -/
theorem admitted_write_unread {w : World} {entry now : Mem}
    (unique : Unique w entry) (lent : Lent w entry) (stable : Stable w entry now)
    {g h : Holder} {rest : Path}
    (gNames : Names w entry g) (hNames : Names w entry h)
    (gCut : WellCut g.source) (hCut : WellCut h.source)
    (target : Owned (h.source.path ++ rest))
    (admitted :
      refuses { sources := [g.source], mutable := false }
        (resolvePlace h.source rest) true = false) :
    ∀ d, Writes now h rest d → ¬ Reads now g d := by
  intro d written read
  obtain ⟨e, he, dh⟩ := written
  obtain ⟨e', dg⟩ := read
  rw [holder_name stable hNames] at dh
  rw [holder_name stable gNames] at dg
  have hName : Owned (h.source.path ++ (rest ++ e)) := by
    rw [← List.append_assoc]
    exact owned_append target he
  obtain ⟨root, same⟩ := storage_name_unique unique lent hName dh dg
  have gOwned : Owned g.source.path := by
    apply owned_append_left (b := e')
    rw [← same]
    exact hName
  have gcut : g.source.cut = 0 := by rw [gCut]; exact cutOf_owned gOwned
  have refused := refuses_storage_overlap (mutable := false) (write := true)
    hCut gcut root hName same (Or.inr ⟨e, rfl⟩) (by simp)
  rw [refused] at admitted
  cases admitted

/-! ## Fact 2 from `check_external_write` -/

/-- A reference write that `check_external_write` accepts writes back what
    the slot already holds. -/
theorem external_write_same {w : World} {entry now : Mem}
    (stable : Stable w entry now) {target : SourceBound} {slot : Cell}
    {shared : Bool} {value : Holder}
    (named : den w now target.root target.path = some slot)
    (names : Names w entry value)
    (accepted : checkExternalWrite target shared [value.source] = true) :
    update now slot (Val.ref value.cell shared) = now := by
  simp only [checkExternalWrite, Bool.and_eq_true, decide_eq_true_eq] at accepted
  obtain ⟨hroot, hpath⟩ := accepted
  have referent :
      den w now target.root (target.path ++ [Proj.deref shared]) = some value.cell := by
    rw [stable, ← hroot, ← hpath]
    exact names
  unfold den at referent named
  rw [addr_append, named] at referent
  have read : addr now slot [Proj.deref shared] = some value.cell := referent
  have holds : now slot = Val.ref value.cell shared := by
    have unfolded :
        (match now slot with
          | Val.ref target kind => if kind = shared then addr now target [] else none
          | Val.data => none) = some value.cell := read
    cases hm : now slot with
    | data =>
        rw [hm] at unfolded
        cases unfolded
    | ref cell kind =>
        rw [hm] at unfolded
        by_cases hk : kind = shared
        · simp only [hk, if_true] at unfolded
          have same : cell = value.cell := by
            injection unfolded
          rw [hk, same]
        · simp only [hk, if_false] at unfolded
          cases unfolded
  funext d
  unfold update
  by_cases hd : d = slot
  · rw [if_pos hd, hd, holds]
  · rw [if_neg hd]

/-- Fact 2: a body whose reference writes into parameter storage pass
    `check_external_write` leaves every name with its entry meaning. -/
theorem body_stable {w : World} {entry now : Mem} (body : Body w entry now) :
    Stable w entry now := by
  induction body with
  | start =>
      intro _ _
      rfl
  | write target slot shared value _ named names accepted ih =>
      rw [external_write_same ih named names accepted]
      exact ih

/-- A reference read now from a named place is the one its name meant at
    entry: a copy made anywhere in the body satisfies `Names` at entry. -/
theorem names_at_entry {w : World} {entry now : Mem} (stable : Stable w entry now)
    {h : Holder} (names : Names w now h) : Names w entry h := by
  unfold Names at names
  rw [stable] at names
  exact names

/-- `admitted_access_untouched` with fact 2 discharged by the kernel: in a
    body whose reference writes pass `check_external_write`, an access the
    test admits touches no cell that a live exclusive loan covers. -/
theorem body_access_untouched {w : World} {entry now : Mem}
    (unique : Unique w entry) (lent : Lent w entry) (body : Body w entry now)
    {g h : Holder} {rest : Path} {write : Bool}
    (gNames : Names w entry g) (hNames : Names w entry h)
    (gCut : WellCut g.source) (hCut : WellCut h.source)
    (gOwned : Owned g.source.path)
    (admitted :
      refuses { sources := [g.source], mutable := true }
        (resolvePlace h.source rest) write = false) :
    ∀ d, Touches now h rest d → ¬ Covers now g d :=
  admitted_access_untouched unique lent (body_stable body) gNames hNames gCut hCut
    gOwned admitted

end Vva.ReferentCut
