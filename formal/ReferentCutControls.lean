import ReferentCutSound

/-!
# Controls for the cut of a stored shared reference

One parameter `w: &mut W` with `W { r: &T, x }` and `T { a }`. Each control
drops one fact of the soundness argument, keeps the others, and shows an
access the test admits that touches a cell an exclusive loan covers:

- fact 1: `w.r` points into the storage of `w` (`fact1_countermodel`);
- fact 2: the body stored `&w.x` in `w.r` (`fact2_countermodel`);
- fact 3: the test without `crossed` admits
  `let e = &mut w.r; let x = w.r.a;` (`fact3_counterexample`).

The positives show that the theorems of `ReferentCutSound` are not vacuous:
the test admits what the cut was made for, and the old test refused it.
-/

namespace Vva.ReferentCut

/-! ## The world -/

/-- Root `r` is storage in allocation `r + 1`; allocation 0 is outside. -/
def world : World := { base := fun root => { allocation := root + 1, fields := [] } }

/-- The cell of `w.r`. -/
def slotR : Cell := { allocation := 1, fields := [0] }

/-- The cell of `w.x`. -/
def cellX : Cell := { allocation := 1, fields := [1] }

/-- A `T` outside the storage of `w`. -/
def outside : Cell := { allocation := 0, fields := [] }

/-- The caller lent `w` while `w.r` pointed outside it. -/
def lentMem : Mem := fun c => if c = slotR then Val.ref outside true else Val.data

/-- `w.r` points at `w.x`. -/
def selfMem : Mem := fun c => if c = slotR then Val.ref cellX true else Val.data

/-- `*w`. -/
def storageAll : SourceBound := { root := 0, path := [], cut := 0 }

/-- `w.r`, the place of the stored reference. -/
def storageR : SourceBound := { root := 0, path := [Proj.field 0], cut := 0 }

/-- `w.x`. -/
def storageX : SourceBound := { root := 0, path := [Proj.field 1], cut := 0 }

/-- `*w.r`, the referent, with its cut. -/
def referentName : SourceBound :=
  { root := 0, path := [Proj.field 0, Proj.deref true], cut := 2 }

/-- The parameter `w`, and also `let e = &mut *w`. -/
def wholeW : Holder := { source := storageAll, cell := { allocation := 1, fields := [] } }

/-- `let e = &mut w.r`. -/
def exclusiveR : Holder := { source := storageR, cell := slotR }

/-- `let t = w.r` where `w.r` points outside. -/
def copyOutside : Holder := { source := referentName, cell := outside }

/-- `let t = w.r` where `w.r` points at `w.x`. -/
def copySelf : Holder := { source := referentName, cell := cellX }

/-- The written projections of `w.r.a`. -/
def readRA : Path := [Proj.field 0, Proj.deref true, Proj.field 0]

/-- The test of `access` without the crossed storages. -/
def refusesWithoutCrossed (loan : Loan) (resolved : Resolved) (write : Bool) : Bool :=
  conflicts loan resolved.sources write

/-- A name as the untyped walk spells it: no cut. This is the rule before
    the referent had a root of its own. -/
def forgetCut (s : SourceBound) : SourceBound := { s with cut := 0 }

/-! ## The facts in these memories -/

/-- With no exclusive reference in memory, an owned path is a field path. -/
theorem owned_fields {m : Mem} (none : ∀ c t, m c ≠ Val.ref t false) :
    ∀ (p : Path) (c d : Cell), Owned p → addr m c p = some d →
      ∃ ns : List Nat, p = ns.map Proj.field ∧
        d = { allocation := c.allocation, fields := c.fields ++ ns }
  | [], c, d, _, h => by
      have same : c = d := by
        injection h
      refine ⟨[], rfl, ?_⟩
      rw [← same, List.append_nil]
  | Proj.field index :: p, c, d, owned, h => by
      have next : addr m (c.ext index) p = some d := h
      obtain ⟨ns, hp, hd⟩ := owned_fields none p (c.ext index) d (owned_tail owned) next
      refine ⟨index :: ns, by rw [hp]; rfl, ?_⟩
      rw [hd]
      show ({ allocation := c.allocation, fields := (c.fields ++ [index]) ++ ns } : Cell) = _
      rw [List.append_assoc]
      rfl
  | Proj.deref true :: p, _, _, owned, _ => absurd rfl (owned_head owned)
  | Proj.deref false :: p, c, d, _, h => by
      have unfolded :
          (match m c with
            | Val.ref target kind => if kind = false then addr m target p else Option.none
            | Val.data => Option.none) = some d := h
      cases hm : m c with
      | data =>
          rw [hm] at unfolded
          cases unfolded
      | ref target kind =>
          cases kind with
          | false => exact absurd hm (none c target)
          | true =>
              rw [hm] at unfolded
              cases unfolded

theorem map_field_injective :
    ∀ (xs ys : List Nat), xs.map Proj.field = ys.map Proj.field → xs = ys
  | [], [], _ => rfl
  | [], _ :: _, h => by cases h
  | _ :: _, [], h => by cases h
  | x :: xs, y :: ys, h => by
      have h' : Proj.field x :: xs.map Proj.field = Proj.field y :: ys.map Proj.field := h
      injection h' with hxy hrest
      injection hxy with hx
      rw [hx, map_field_injective xs ys hrest]

/-- With no exclusive reference in memory the storage of `world` is a tree. -/
theorem unique_of_no_exclusive {m : Mem} (none : ∀ c t, m c ≠ Val.ref t false) :
    Unique world m := by
  intro r₁ r₂ p q c hp hq dp dq
  obtain ⟨ns₁, ep, ec₁⟩ := owned_fields none p _ c hp dp
  obtain ⟨ns₂, eq, ec₂⟩ := owned_fields none q _ c hq dq
  rw [ec₁] at ec₂
  injection ec₂ with halloc hfields
  have roots : r₁ = r₂ := Nat.succ.inj halloc
  have fields : ns₁ = ns₂ := by
    have h : ([] : List Nat) ++ ns₁ = [] ++ ns₂ := hfields
    exact h
  refine ⟨roots, ?_⟩
  rw [ep, eq, fields]

theorem lentMem_no_exclusive : ∀ c t, lentMem c ≠ Val.ref t false := by
  intro c t h
  unfold lentMem at h
  by_cases hc : c = slotR
  · rw [if_pos hc] at h
    injection h with _ kind
    cases kind
  · rw [if_neg hc] at h
    cases h

theorem selfMem_no_exclusive : ∀ c t, selfMem c ≠ Val.ref t false := by
  intro c t h
  unfold selfMem at h
  by_cases hc : c = slotR
  · rw [if_pos hc] at h
    injection h with _ kind
    cases kind
  · rw [if_neg hc] at h
    cases h

/-- From the outside allocation `lentMem` leads nowhere else. -/
theorem lentMem_outside :
    ∀ (t : Path) (c d : Cell), c.allocation = 0 → addr lentMem c t = some d →
      d.allocation = 0
  | [], c, d, hc, h => by
      have same : c = d := by
        injection h
      rw [← same]
      exact hc
  | Proj.field index :: t, c, d, hc, h => by
      have next : addr lentMem (c.ext index) t = some d := h
      exact lentMem_outside t (c.ext index) d hc next
  | Proj.deref shared :: t, c, d, hc, h => by
      have unfolded :
          (match lentMem c with
            | Val.ref target kind => if kind = shared then addr lentMem target t else Option.none
            | Val.data => Option.none) = some d := h
      have plain : lentMem c = Val.data := by
        unfold lentMem
        have other : c ≠ slotR := by
          intro e
          rw [e] at hc
          cases hc
        rw [if_neg other]
      rw [plain] at unfolded
      cases unfolded

/-- Fact 1 holds in `lentMem`. -/
theorem lentMem_lent : Lent world lentMem := by
  intro r₁ r₂ s t x c hs hx ds dx
  unfold den at ds dx
  rw [addr_append] at ds
  cases hstore : addr lentMem (world.base r₁) s with
  | none =>
      rw [hstore] at ds
      cases ds
  | some slot =>
      rw [hstore] at ds
      have read :
          (match lentMem slot with
            | Val.ref target kind =>
                if kind = true then addr lentMem target t else Option.none
            | Val.data => Option.none) = some c := ds
      have reached : c.allocation = 0 := by
        unfold lentMem at read
        by_cases hslot : slot = slotR
        · rw [if_pos hslot] at read
          exact lentMem_outside t outside c rfl read
        · rw [if_neg hslot] at read
          cases read
      obtain ⟨ns, _, ec⟩ := owned_fields lentMem_no_exclusive x _ c hx dx
      rw [ec] at reached
      cases reached

theorem stable_refl (w : World) (m : Mem) : Stable w m m := fun _ _ => rfl

/-- Fact 1 fails in `selfMem`: the referent `*w.r` is the cell of `w.x`. -/
theorem selfMem_not_lent : ¬ Lent world selfMem := by
  intro lent
  exact lent 0 0 [Proj.field 0] [] [Proj.field 1] cellX (by decide) (by decide) rfl rfl

/-- `selfMem` is `lentMem` after the write `w.r = &w.x`. -/
theorem selfMem_written : selfMem = update lentMem slotR (Val.ref cellX true) := by
  funext c
  unfold selfMem update lentMem
  by_cases hc : c = slotR
  · rw [if_pos hc, if_pos hc]
  · rw [if_neg hc, if_neg hc, if_neg hc]

/-! ## Fact 3: the crossed storage -/

/-- `let e = &mut w.r; let x = w.r.a;` with every other fact in force. The
    read touches the cell of `w.r`, which `e` covers. The test refuses it by
    the crossed storage alone: without that clause it is admitted. -/
theorem fact3_counterexample :
    Unique world lentMem ∧ Lent world lentMem ∧ Stable world lentMem lentMem ∧
    Names world lentMem exclusiveR ∧ Names world lentMem wholeW ∧
    WellCut exclusiveR.source ∧ WellCut wholeW.source ∧ Owned exclusiveR.source.path ∧
    refuses { sources := [storageR], mutable := true }
      (resolvePlace storageAll readRA) false = true ∧
    refusesWithoutCrossed { sources := [storageR], mutable := true }
      (resolvePlace storageAll readRA) false = false ∧
    Touches lentMem wholeW readRA slotR ∧ Covers lentMem exclusiveR slotR :=
  ⟨unique_of_no_exclusive lentMem_no_exclusive, lentMem_lent, stable_refl _ _,
    rfl, rfl, rfl, rfl, by decide, by decide, by decide,
    Or.inl ⟨[Proj.field 0], true, [Proj.field 0], rfl, rfl⟩,
    ⟨[], owned_nil, rfl⟩⟩

/-- The crossed storage the test checks is the place of the reference. -/
theorem fact3_crossed :
    resolvePlace storageAll readRA =
      { sources := [{ root := 0, path := readRA, cut := 2 }]
        crossed := [({ root := 0, path := readRA, cut := 2 }, storageR)] } := by
  decide

/-! ## Fact 1: the referent is not inside the storage -/

/-- `w.r` points at `w.x`; `let t = w.r; let e = &mut *w;` and a read of
    `*t`. Every hypothesis of `admitted_access_untouched` holds except fact 1,
    the test admits the read, and the read touches `w.x`, which `e` covers. -/
theorem fact1_countermodel :
    Unique world selfMem ∧ ¬ Lent world selfMem ∧ Stable world selfMem selfMem ∧
    Names world selfMem wholeW ∧ Names world selfMem copySelf ∧
    WellCut wholeW.source ∧ WellCut copySelf.source ∧ Owned wholeW.source.path ∧
    refuses { sources := [storageAll], mutable := true }
      (resolvePlace referentName []) false = false ∧
    Touches selfMem copySelf [] cellX ∧ Covers selfMem wholeW cellX :=
  ⟨unique_of_no_exclusive selfMem_no_exclusive, selfMem_not_lent, stable_refl _ _,
    rfl, rfl, rfl, rfl, by decide, by decide,
    Or.inr ⟨[], rfl⟩,
    ⟨[Proj.field 1], by decide, rfl⟩⟩

/-- The callee of `origin_parameter_self_reference`: `let t = w.r; w.x = 5;`
    and a read of `*t`. The test admits the write beside `t`, and without
    fact 1 the write changes the cell `t` reads. -/
theorem fact1_write_countermodel :
    refuses { sources := [referentName], mutable := false }
      (resolvePlace storageAll [Proj.field 1]) true = false ∧
    Owned (wholeW.source.path ++ [Proj.field 1]) ∧
    Writes selfMem wholeW [Proj.field 1] cellX ∧ Reads selfMem copySelf cellX :=
  ⟨by decide, by decide, ⟨[], owned_nil, rfl⟩, ⟨[], rfl⟩⟩

/-- The rule before the cut did not rest on fact 1 here: it refused the read. -/
theorem fact1_old_rule_refuses :
    refuses { sources := [storageAll], mutable := true }
      (resolvePlace (forgetCut referentName) []) false = true := by
  decide

/-! ## Fact 2: a stored reference keeps its referent -/

/-- Facts 0 and 1 hold at entry. The body then stores `&w.x` in `w.r`, a
    write `check_external_write` refuses. After it the name `*w.r` no longer
    means its entry referent: a copy `let t = w.r` holds what the name means
    now, the test admits a read of `*t` beside `let e = &mut *w`, and the
    read touches `w.x`, which `e` covers. -/
theorem fact2_countermodel :
    Unique world lentMem ∧ Lent world lentMem ∧
    selfMem = update lentMem slotR (Val.ref cellX true) ∧
    checkExternalWrite storageR true [storageX] = false ∧
    ¬ Stable world lentMem selfMem ∧
    Names world lentMem wholeW ∧ Names world selfMem copySelf ∧
    ¬ Names world lentMem copySelf ∧
    WellCut wholeW.source ∧ WellCut copySelf.source ∧ Owned wholeW.source.path ∧
    refuses { sources := [storageAll], mutable := true }
      (resolvePlace referentName []) false = false ∧
    Touches selfMem copySelf [] cellX ∧ Covers selfMem wholeW cellX :=
  ⟨unique_of_no_exclusive lentMem_no_exclusive, lentMem_lent, selfMem_written,
    by decide,
    fun stable => by
      have moved := stable 0 [Proj.field 0, Proj.deref true]
      have now : den world selfMem 0 [Proj.field 0, Proj.deref true] = some cellX := rfl
      have entry : den world lentMem 0 [Proj.field 0, Proj.deref true] = some outside := rfl
      rw [now, entry] at moved
      revert moved
      decide,
    rfl, rfl,
    fun names => by
      have entry : den world lentMem 0 [Proj.field 0, Proj.deref true] = some outside := rfl
      have held : den world lentMem 0 [Proj.field 0, Proj.deref true] = some cellX := names
      rw [entry] at held
      revert held
      decide,
    rfl, rfl, by decide, by decide,
    Or.inr ⟨[], rfl⟩,
    ⟨[Proj.field 1], by decide, rfl⟩⟩

/-- The write `check_external_write` accepts is the one that changes
    nothing: `let t = w.r; w.r = t;`. -/
theorem write_back_accepted :
    checkExternalWrite storageR true [copyOutside.source] = true ∧
    update lentMem slotR (Val.ref copyOutside.cell true) = lentMem :=
  ⟨by decide,
    external_write_same (w := world) (entry := lentMem) (stable_refl _ _)
      (target := storageR) (slot := slotR) rfl rfl (by decide)⟩

/-! ## Positives -/

/-- The name the kernel gives a copy of `w.r` is the referent with its cut. -/
theorem copy_named : copiedSource storageAll [Proj.field 0, Proj.deref true] = referentName := by
  decide

/-- `let t = w.r; let e = &mut *w;` and a read of `t.a`: the cut admits it
    and the rule before the cut refused it. -/
theorem copy_reborrow_admitted :
    refuses { sources := [storageAll], mutable := true }
      (resolvePlace referentName [Proj.field 0]) false = false ∧
    refuses { sources := [storageAll], mutable := true }
      (resolvePlace (forgetCut referentName) [Proj.field 0]) false = true := by
  decide

/-- That read touches nothing `e` covers. -/
theorem copy_reborrow_untouched :
    ∀ d, Touches lentMem copyOutside [Proj.field 0] d → ¬ Covers lentMem wholeW d :=
  admitted_access_untouched (unique_of_no_exclusive lentMem_no_exclusive) lentMem_lent
    (stable_refl _ _) (g := wholeW) (h := copyOutside) rfl rfl rfl rfl (by decide)
    copy_reborrow_admitted.1

/-- `let t = w.r;` and a write of `w.r` or of `w.x` while `t` lives: the cut
    admits both and the rule before the cut refused the first. -/
theorem storage_write_admitted :
    refuses { sources := [referentName], mutable := false }
      (resolvePlace storageAll [Proj.field 0]) true = false ∧
    refuses { sources := [referentName], mutable := false }
      (resolvePlace storageAll [Proj.field 1]) true = false ∧
    refuses { sources := [forgetCut referentName], mutable := false }
      (resolvePlace storageAll [Proj.field 0]) true = true := by
  decide

/-- The write of `w.r` changes nothing `t` may read. -/
theorem storage_write_unread :
    ∀ d, Writes lentMem wholeW [Proj.field 0] d → ¬ Reads lentMem copyOutside d :=
  admitted_write_unread (unique_of_no_exclusive lentMem_no_exclusive) lentMem_lent
    (stable_refl _ _) (g := copyOutside) (h := wholeW) rfl rfl rfl rfl (by decide)
    storage_write_admitted.1

/-- The removed overlap in memory: `*w` and `*w.r` share no cell. -/
theorem storage_and_referent_apart :
    holdsReference storageAll referentName = true ∧
    ∀ d, (∃ e, Owned e ∧ den world lentMem 0 e = some d) →
      ¬ (∃ e, den world lentMem 0 ([Proj.field 0, Proj.deref true] ++ e) = some d) :=
  ⟨by decide,
    cut_separation lentMem_lent (stable_refl _ _) (a := storageAll) (b := referentName)
      rfl (by decide)⟩

end Vva.ReferentCut
