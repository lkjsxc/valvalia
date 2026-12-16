import ReferentCutLinks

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

The link controls drop what the links add:

- the link invariant: a proven link that is no descent (`link_countermodel`);
- the retired branch of `conflicts_at` (`retired_counterexample`);
- `retire_parent` at the end of a holder: a link left live names the next
  loan of that holder (`stale_link_countermodel`).

`borrow_records`, `finish_records` and `reuse_recorded` show that the holders
these controls write by hand are the ones the modeled kernel steps record.

`bound_covers` before a3d1f352 had no cut. The loop rule alone used that
text. `old_pruned_access_untouched` and `old_pruned_write_unread` show that
it kept every restriction this model can state; `old_text_uncovered` shows
that its reason was false in memory; `old_text_untyped_control` shows what
it would have dropped had an exclusive loan existed inside a referent.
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

/-- The cell `w` points to. -/
def cellW : Cell := { allocation := 1, fields := [] }

/-- The parameter `w`, holder 0. Its loan has no links. -/
def wholeW : Holder := { id := 0, source := storageAll, links := [], cell := cellW }

/-- A proven live link to `w`: what a borrow through `w` records. -/
def linkW : Parent := { holder := 0, retired := none, definite := true, only := [] }

/-- `let e = &mut *w`, holder 1. -/
def exclusiveAll : Holder := { id := 1, source := storageAll, links := [linkW], cell := cellW }

/-- `let e = &mut w.r`, holder 1. -/
def exclusiveR : Holder := { id := 1, source := storageR, links := [linkW], cell := slotR }

/-- `let t = w.r` where `w.r` points outside, holder 2. A copy has no links. -/
def copyOutside : Holder := { id := 2, source := referentName, links := [], cell := outside }

/-- `let t = w.r` where `w.r` points at `w.x`. -/
def copySelf : Holder := { id := 2, source := referentName, links := [], cell := cellX }

/-- The written projections of `w.r.a`. -/
def readRA : Path := [Proj.field 0, Proj.deref true, Proj.field 0]

/-- The test of `access` without the crossed storages. -/
def refusesWithoutCrossed (loan : Loan) (resolved : Resolved) (write : Bool) : Bool :=
  let pending := unexcused resolved.parents loan.holder resolved.sources
  !pending.isEmpty && conflicts loan resolved.parents pending write

/-- A name as the untyped walk spells it: no cut. This is the rule before
    the referent had a root of its own. -/
def forgetCut (s : SourceBound) : SourceBound := { s with cut := 0 }

/-- A holder whose loan was recorded under that rule. -/
def uncut (h : Holder) : Holder := { h with source := forgetCut h.source }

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
    refuses (exclusiveR.loan true) (wholeW.place readRA) false = true ∧
    refusesWithoutCrossed (exclusiveR.loan true) (wholeW.place readRA) false = false ∧
    Touches lentMem wholeW readRA slotR ∧ Covers lentMem exclusiveR slotR :=
  ⟨unique_of_no_exclusive lentMem_no_exclusive, lentMem_lent, stable_refl _ _,
    rfl, rfl, rfl, rfl, by decide, by decide, by decide,
    Or.inl ⟨[Proj.field 0], true, [Proj.field 0], rfl, rfl⟩,
    ⟨[], owned_nil, rfl⟩⟩

/-- The crossed storage the test checks is the place of the reference. -/
theorem fact3_crossed :
    wholeW.place readRA =
      { sources := [{ root := 0, path := readRA, cut := 2 }]
        parents := [linkW]
        crossed := [({ root := 0, path := readRA, cut := 2 }, storageR)] } := by
  decide

/-! ## Fact 1: the referent is not inside the storage -/

/-- `w.r` points at `w.x`; `let t = w.r; let e = &mut *w;` and a read of
    `*t`. Every hypothesis of `admitted_access_untouched` holds except fact 1,
    the test admits the read, and the read touches `w.x`, which `e` covers. -/
theorem fact1_countermodel :
    Unique world selfMem ∧ ¬ Lent world selfMem ∧ Stable world selfMem selfMem ∧
    Names world selfMem exclusiveAll ∧ Names world selfMem copySelf ∧
    WellCut exclusiveAll.source ∧ WellCut copySelf.source ∧ Owned exclusiveAll.source.path ∧
    refuses (exclusiveAll.loan true) (copySelf.place []) false = false ∧
    Touches selfMem copySelf [] cellX ∧ Covers selfMem exclusiveAll cellX :=
  ⟨unique_of_no_exclusive selfMem_no_exclusive, selfMem_not_lent, stable_refl _ _,
    rfl, rfl, rfl, rfl, by decide, by decide,
    Or.inr ⟨[], rfl⟩,
    ⟨[Proj.field 1], by decide, rfl⟩⟩

/-- The callee of `origin_parameter_self_reference`: `let t = w.r; w.x = 5;`
    and a read of `*t`. The test admits the write beside `t`, and without
    fact 1 the write changes the cell `t` reads. -/
theorem fact1_write_countermodel :
    refuses (copySelf.loan false) (wholeW.place [Proj.field 1]) true = false ∧
    Owned (wholeW.source.path ++ [Proj.field 1]) ∧
    Writes selfMem wholeW [Proj.field 1] cellX ∧ Reads selfMem copySelf cellX :=
  ⟨by decide, by decide, ⟨[], owned_nil, rfl⟩, ⟨[], rfl⟩⟩

/-- The rule before the cut did not rest on fact 1 here: it refused the read. -/
theorem fact1_old_rule_refuses :
    refuses (exclusiveAll.loan true) ((uncut copySelf).place []) false = true := by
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
    Names world lentMem exclusiveAll ∧ Names world selfMem copySelf ∧
    ¬ Names world lentMem copySelf ∧
    WellCut exclusiveAll.source ∧ WellCut copySelf.source ∧ Owned exclusiveAll.source.path ∧
    refuses (exclusiveAll.loan true) (copySelf.place []) false = false ∧
    Touches selfMem copySelf [] cellX ∧ Covers selfMem exclusiveAll cellX :=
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
    refuses (exclusiveAll.loan true) (copyOutside.place [Proj.field 0]) false = false ∧
    refuses (exclusiveAll.loan true) ((uncut copyOutside).place [Proj.field 0]) false =
      true := by
  decide

/-- That read touches nothing `e` covers. -/
theorem copy_reborrow_untouched :
    ∀ d, Touches lentMem copyOutside [Proj.field 0] d → ¬ Covers lentMem exclusiveAll d :=
  unlinked_access_untouched (unique_of_no_exclusive lentMem_no_exclusive) lentMem_lent
    (stable_refl _ _) (g := exclusiveAll) (h := copyOutside) rfl rfl rfl rfl (by decide)
    rfl (by decide) copy_reborrow_admitted.1

/-- `let t = w.r;` and a write of `w.r` or of `w.x` while `t` lives: the cut
    admits both and the rule before the cut refused the first. -/
theorem storage_write_admitted :
    refuses (copyOutside.loan false) (wholeW.place [Proj.field 0]) true = false ∧
    refuses (copyOutside.loan false) (wholeW.place [Proj.field 1]) true = false ∧
    refuses ((uncut copyOutside).loan false) (wholeW.place [Proj.field 0]) true = true := by
  decide

/-- The write of `w.r` changes nothing `t` may read. -/
theorem storage_write_unread :
    ∀ d, Writes lentMem wholeW [Proj.field 0] d → ¬ Reads lentMem copyOutside d :=
  unlinked_write_unread (unique_of_no_exclusive lentMem_no_exclusive) lentMem_lent
    (stable_refl _ _) (g := copyOutside) (h := wholeW) rfl rfl rfl rfl (by decide)
    rfl (by decide) storage_write_admitted.1

/-- The removed overlap in memory: `*w` and `*w.r` share no cell. -/
theorem storage_and_referent_apart :
    holdsReference storageAll referentName = true ∧
    ∀ d, (∃ e, Owned e ∧ den world lentMem 0 e = some d) →
      ¬ (∃ e, den world lentMem 0 ([Proj.field 0, Proj.deref true] ++ e) = some d) :=
  ⟨by decide,
    cut_separation lentMem_lent (stable_refl _ _) (a := storageAll) (b := referentName)
      rfl (by decide)⟩

/-! ## Links: the excuse -/

/-- A proven live link to `e`. -/
def linkE : Parent := { holder := 1, retired := none, definite := true, only := [] }

/-- What `let k = &mut *w` retired with when it ended at instruction 7. -/
def endedK : RetiredLoan := { instruction := some 7, sources := [storageAll], mutable := true }

/-- The retired link a reference borrowed through `k` keeps. -/
def retiredK : Parent := { holder := 1, retired := some endedK, definite := true, only := [] }

/-- `let f = &mut e.x`, holder 3: borrowed through `e`, which was borrowed
    through `w`. -/
def reborrowX : Holder := { id := 3, source := storageX, links := [linkE, linkW], cell := cellX }

/-- Holder 4: a reference to `w.x` whose loan carries a proven link to `e`
    although it was not borrowed through `e`. -/
def stray : Holder := { id := 4, source := storageX, links := [linkE], cell := cellX }

/-- `let g = &mut k.x`, holder 5, after `k` ended. -/
def laterX : Holder := { id := 5, source := storageX, links := [retiredK, linkW], cell := cellX }

/-- `let g2 = &mut k.r`, holder 6, after `k` ended. -/
def laterR : Holder := { id := 6, source := storageR, links := [retiredK, linkW], cell := slotR }

/-- The history of these programs: every reference descends from its own
    loan, and from the loans it was borrowed through. -/
def history : Ancestry := fun child holder retired =>
  (child = holder ∧ retired = none) ∨
    (child, holder, retired) ∈
      [(1, 0, none), (3, 1, none), (3, 0, none), (5, 0, none), (5, 1, some endedK),
       (6, 0, none), (6, 1, some endedK)]

theorem reborrow_links : LinkSound world lentMem history reborrowX := by
  refine ⟨Or.inl ⟨rfl, rfl⟩, ?_⟩
  intro p inside _ _
  have listed : p ∈ [linkE, linkW] := inside
  cases listed with
  | head => exact Or.inr (by decide)
  | tail _ rest =>
      cases rest with
      | head => exact Or.inr (by decide)
      | tail _ none => cases none

theorem later_links : LinkSound world lentMem history laterX := by
  refine ⟨Or.inl ⟨rfl, rfl⟩, ?_⟩
  intro p inside _ _
  have listed : p ∈ [retiredK, linkW] := inside
  cases listed with
  | head => exact Or.inr (by decide)
  | tail _ rest =>
      cases rest with
      | head => exact Or.inr (by decide)
      | tail _ none => cases none

/-- `let e = &mut *w; let f = &mut e.x;` and a write of `*f`: the link to `e`
    excuses it, and without the link the test refuses it. -/
theorem reborrow_admitted :
    refuses (exclusiveAll.loan true) (reborrowX.place []) true = false ∧
    refuses (exclusiveAll.loan true) ({ reborrowX with links := [] }.place []) true =
      true := by
  decide

/-- That write touches `w.x`, which `e` covers, and the theorem says why it
    may: `f` descends from the loan of `e`. -/
theorem reborrow_descends :
    Touches lentMem reborrowX [] cellX ∧ Covers lentMem exclusiveAll cellX ∧
    history 3 1 none :=
  ⟨Or.inr ⟨[], rfl⟩, ⟨[Proj.field 1], by decide, rfl⟩,
    admitted_access_untouched (unique_of_no_exclusive lentMem_no_exclusive) lentMem_lent
      (stable_refl _ _) (g := exclusiveAll) (h := reborrowX) (loan := exclusiveAll.loan true)
      rfl rfl rfl rfl (by decide) (List.Mem.head _) rfl reborrow_links reborrow_admitted.1
      cellX (Or.inr ⟨[], rfl⟩) ⟨[Proj.field 1], by decide, rfl⟩⟩

theorem stray_no_descent : ¬ history 4 1 none := by
  unfold history
  decide

/-- The link invariant dropped. Every other hypothesis of
    `admitted_access_untouched` holds. The loan of holder 4 carries a proven
    link to `e` that is no descent, the test admits a read through it, and
    the read touches `w.x`, which `e` covers. -/
theorem link_countermodel :
    Unique world lentMem ∧ Lent world lentMem ∧ Stable world lentMem lentMem ∧
    Names world lentMem exclusiveAll ∧ Names world lentMem stray ∧
    WellCut exclusiveAll.source ∧ WellCut stray.source ∧ Owned exclusiveAll.source.path ∧
    history 4 4 none ∧ ¬ LinkSound world lentMem history stray ∧
    refuses (exclusiveAll.loan true) (stray.place []) false = false ∧
    Touches lentMem stray [] cellX ∧ Covers lentMem exclusiveAll cellX ∧
    ¬ history 4 1 none :=
  ⟨unique_of_no_exclusive lentMem_no_exclusive, lentMem_lent, stable_refl _ _,
    rfl, rfl, rfl, rfl, by decide, Or.inl ⟨rfl, rfl⟩,
    fun links =>
      stray_no_descent
        (links.proven linkE (List.Mem.head _) (by decide) ⟨rfl, Or.inl rfl⟩),
    by decide, Or.inr ⟨[], rfl⟩, ⟨[Proj.field 1], by decide, rfl⟩, stray_no_descent⟩

/-! ## Links: the retired footprint -/

/-- `conflicts_at` cut down to its first clause: the loan's own sources. -/
def ownClash (loan : Loan) (storage : SourceBound) (write : Bool) : Bool :=
  (write || loan.mutable) && overlapsBound storage loan.sources

/-- The test of `access` without the retired footprints. -/
def refusesOwnSources (loan : Loan) (resolved : Resolved) (write : Bool) : Bool :=
  let pending := unexcused resolved.parents loan.holder resolved.sources
  !pending.isEmpty &&
    (pending.any (fun source => ownClash loan source write) ||
      resolved.crossed.any (fun entry =>
        !resolved.parents.any (fun p => p.live loan.holder && p.covers entry.1) &&
          ownClash loan entry.2 write))

theorem whole_no_descent : ¬ history 0 5 none ∧ ¬ history 0 1 (some endedK) := by
  unfold history
  decide

/-- `let k = &mut *w; let g = &mut k.x;`, then `k` ends and `w.r` is read
    through `w`. The loan of `g` names `w.x` alone and retains the footprint
    of `k`. The read touches `w.r`, which `k` covered. The test refuses it by
    the retired footprint alone: without that branch it is admitted. -/
theorem retired_counterexample :
    Unique world lentMem ∧ Lent world lentMem ∧ Stable world lentMem lentMem ∧
    Names world lentMem exclusiveAll ∧ Names world lentMem wholeW ∧
    WellCut exclusiveAll.source ∧ WellCut wholeW.source ∧ Owned exclusiveAll.source.path ∧
    retiredK ∈ (laterX.loan true).parents ∧ exclusiveAll.source ∈ endedK.sources ∧
    LinkSound world lentMem history wholeW ∧
    refuses (laterX.loan true) (wholeW.place [Proj.field 0]) false = true ∧
    refusesOwnSources (laterX.loan true) (wholeW.place [Proj.field 0]) false = false ∧
    Touches lentMem wholeW [Proj.field 0] slotR ∧ Covers lentMem exclusiveAll slotR ∧
    ¬ history 0 5 none ∧ ¬ history 0 1 (some endedK) :=
  ⟨unique_of_no_exclusive lentMem_no_exclusive, lentMem_lent, stable_refl _ _,
    rfl, rfl, rfl, rfl, by decide, List.Mem.head _, List.Mem.head _,
    ⟨Or.inl ⟨rfl, rfl⟩, fun _ inside => by cases inside⟩,
    by decide, by decide, Or.inr ⟨[], rfl⟩, ⟨[Proj.field 0], by decide, rfl⟩,
    whole_no_descent.1, whole_no_descent.2⟩

/-- Two references borrowed through `k` and alive after it: a write through
    one beside the other is excused by the link each keeps to the ended
    loan. Without that link the test refuses it. A footprint that names no
    ended loan, as a copied shared reference leaves, excuses nothing. -/
theorem sibling_excused :
    refuses (laterR.loan true) (laterX.place []) true = false ∧
    refuses (laterR.loan true) ({ laterX with links := [linkW] }.place []) true = true ∧
    refuses
      ({ laterR with links :=
          [{ retiredK with retired := some { endedK with instruction := none } }] }.loan true)
      ({ laterX with links :=
          [{ retiredK with retired := some { endedK with instruction := none } }] }.place [])
      true = true := by
  decide

/-- That write changes `w.x`, which `k` could read, and the theorem says why
    it may: the writer descends from the other holder or from `k`. -/
theorem sibling_descends :
    Writes lentMem laterX [] cellX ∧ Reads lentMem exclusiveAll cellX ∧
    (history 5 6 none ∨ history 5 1 (some endedK)) :=
  ⟨⟨[], owned_nil, rfl⟩, ⟨[Proj.field 1], rfl⟩,
    retired_write_unread (unique_of_no_exclusive lentMem_no_exclusive) lentMem_lent
      (stable_refl _ _) (k := exclusiveAll) (h := laterX) (loan := laterR.loan true)
      (q := retiredK) (old := endedK) rfl rfl rfl rfl (by decide) (List.Mem.head _) rfl
      (List.Mem.head _) later_links sibling_excused.1 cellX ⟨[], owned_nil, rfl⟩
      ⟨[Proj.field 1], rfl⟩⟩

/-! ## Links: how a loan comes by them -/

/-- The parameter `w`, lent exclusively. -/
def heldW : Held := { holder := wholeW, mutable := true }

/-- `let e = &mut *w`, holder 1. -/
def heldE : Held := { holder := exclusiveAll, mutable := true }

/-- `let g = &mut k.x`, holder 5, while `k` in holder 1 lives. -/
def earlierX : Holder := { id := 5, source := storageX, links := [linkE, linkW], cell := cellX }

/-- The holders written by hand above are what `Op::Borrow` records:
    `let e = &mut *w`, then `let f = &mut e.x` and `let g = &mut k.x`. -/
theorem borrow_records :
    heldW.borrow [] 1 true cellW = heldE ∧
    heldE.borrow [Proj.field 1] 3 true cellX = { holder := reborrowX, mutable := true } ∧
    heldE.borrow [Proj.field 1] 5 true cellX = { holder := earlierX, mutable := true } := by
  decide

/-- The end of `k` at instruction 7 leaves `g` as `laterX`: its link to `k`
    names the ended loan. A holder with no link to `k` is left as it was. -/
theorem finish_records :
    Held.outlive heldE.loan 7 { holder := earlierX, mutable := true } =
      { holder := laterX, mutable := true } ∧
    Held.outlive heldE.loan 7 heldW = heldW := by
  decide

/-- At entry: the parameter `w` alone. -/
def entryLedger : Ledger :=
  { held := [heldW], anc := fun child holder retired => child = holder ∧ retired = none }

/-- `let k = &mut *w; let g = &mut k.x;`, then `k` ends at instruction 7 and
    `let e = &mut *w` takes its holder. -/
def reuseLedger : Ledger :=
  (((entryLedger.borrow heldW [] 1 true cellW).borrow heldE [Proj.field 1] 5 true cellX).finish
    heldE 7).borrow heldW [] 1 true cellW

theorem entry_recorded : Recorded world lentMem entryLedger :=
  Recorded.entry [heldW] (by
    intro g hg
    simp only [List.mem_singleton] at hg
    rw [hg]
    exact ⟨rfl, rfl, rfl⟩)

/-- That program is a loan state of the model, and the kernel holds `e`,
    `g` with its retired link, and `w`. -/
theorem reuse_recorded :
    Recorded world lentMem reuseLedger ∧
    reuseLedger.held = [heldE, { holder := laterX, mutable := true }, heldW] := by
  have first :=
    Recorded.borrow heldW [] 1 true cellW entry_recorded (List.Mem.head _) (by decide)
      (fun h => nomatch h) rfl
  have second :=
    Recorded.borrow heldE [Proj.field 1] 5 true cellX first (by decide) (by decide)
      (fun h => nomatch h) rfl
  have third := Recorded.finish heldE 7 second (by decide)
  exact ⟨Recorded.borrow heldW [] 1 true cellW third (by decide) (by decide)
    (fun h => nomatch h) rfl, by decide⟩

/-- Its history: `g` descends from its own loan, from the ended loan of `k`
    and from `w`, and not from the loan `e` holds now. -/
theorem reuse_history :
    reuseLedger.anc 5 5 none ∧ reuseLedger.anc 5 1 (some endedK) ∧ reuseLedger.anc 5 0 none ∧
    ¬ reuseLedger.anc 5 1 none :=
  ⟨Or.inl ⟨rfl, rfl⟩, Or.inr ⟨rfl, Or.inr (Or.inl ⟨rfl, rfl⟩)⟩,
    Or.inr (Or.inr ⟨rfl, rfl⟩), fun descends => descends⟩

/-- The end of a holder without `retire_parent`. `k` ended, `e` took its
    holder, and `g` kept its link to that holder live. The link now names
    the loan of `e`, which `g` was not borrowed through. Every other
    hypothesis of `admitted_write_unread` holds, the invariant fails, the
    test admits a write through `g`, and the write changes `w.x`, which `e`
    covers. With the link retired, as the kernel leaves it, the invariant
    holds by `recorded_kept` and the test refuses the write. -/
theorem stale_link_countermodel :
    Unique world lentMem ∧ Lent world lentMem ∧ Stable world lentMem lentMem ∧
    Names world lentMem exclusiveAll ∧ Names world lentMem earlierX ∧
    WellCut exclusiveAll.source ∧ WellCut earlierX.source ∧
    Owned (earlierX.source.path ++ []) ∧
    reuseLedger.anc 5 5 none ∧ ¬ LinkSound world lentMem reuseLedger.anc earlierX ∧
    refuses (exclusiveAll.loan true) (earlierX.place []) true = false ∧
    Writes lentMem earlierX [] cellX ∧ Covers lentMem exclusiveAll cellX ∧
    ¬ reuseLedger.anc 5 1 none ∧
    LinkSound world lentMem reuseLedger.anc laterX ∧
    refuses (exclusiveAll.loan true) (laterX.place []) true = true :=
  ⟨unique_of_no_exclusive lentMem_no_exclusive, lentMem_lent, stable_refl _ _,
    rfl, rfl, rfl, rfl, by decide, reuse_history.1,
    fun links =>
      reuse_history.2.2.2
        (links.proven linkE (List.Mem.head _) (by decide) ⟨rfl, Or.inl rfl⟩),
    by decide, ⟨[], owned_nil, rfl⟩, ⟨[Proj.field 1], by decide, rfl⟩, reuse_history.2.2.2,
    (recorded_kept reuse_recorded.1).sound { holder := laterX, mutable := true } (by decide),
    by decide⟩

/-! ## The loop rule and the text of `bound_covers` before a3d1f352 -/

/-- A loan over `*w` that retains an ended exclusive loan on `w.x`. -/
def loopCarrier : Loan :=
  { holder := 7, sources := [storageAll], mutable := true,
    parents :=
      [{ holder := 7,
         retired := some { instruction := some 9, sources := [storageX], mutable := true },
         definite := true, only := [] }] }

/-- The loop rule drops that link, and the loan's own source still refuses a
    read of `w.x`. -/
theorem loop_rule_prunes :
    (pruneCovered loopCarrier).parents = [] ∧
    refuses (pruneCovered loopCarrier) (wholeW.place [Proj.field 1]) false = true := by
  decide

/-- `bound_covers` before a3d1f352: a prefix covers, with no regard for the
    cut. Only `covered_retired` used this text; `Parent::covers` had the cut
    spelled out. -/
def boundCoversOld (outer inner : SourceBound) : Bool :=
  decide (outer.root = inner.root) && isPrefix outer.path inner.path

/-- `covered_retired` with that text. -/
def coveredRetiredOld (loan : Loan) (parent : Parent) : Bool :=
  match parent.retired with
  | some old =>
      (loan.mutable || !old.mutable) &&
        old.sources.all (fun inner => loan.sources.any (fun outer => boundCoversOld outer inner))
  | none => false

/-- `prune_covered` with that text. -/
def pruneCoveredOld (loan : Loan) : Loan :=
  { loan with parents := loan.parents.filter (fun parent => !coveredRetiredOld loan parent) }

/-- `Parent::covers` as it would read with that text. No kernel had it. -/
def Parent.coversOld (p : Parent) (source : SourceBound) : Bool :=
  p.definite && (p.only.isEmpty || p.only.any (fun bound => boundCoversOld bound source))

/-- The two texts agree wherever the inner bound names storage. -/
theorem old_text_agrees_on_storage {outer inner : SourceBound} (storage : inner.cut = 0) :
    boundCoversOld outer inner = boundCovers outer inner := by
  simp [boundCoversOld, boundCovers, holdsReference, storage]

theorem old_covers_agrees_on_storage (p : Parent) {source : SourceBound}
    (storage : source.cut = 0) : p.coversOld source = p.covers source := by
  simp only [Parent.coversOld, Parent.covers, old_text_agrees_on_storage storage]

theorem storage_not_outside : ¬ Denotes world lentMem storageAll outside := by
  intro ⟨e, he, de⟩
  obtain ⟨ns, _, ec⟩ := owned_fields lentMem_no_exclusive e _ outside (he rfl) de
  injection ec with alloc _
  cases alloc

/-- The reason the old text gave is false in memory: it says `*w` covers
    `*w.r`, and the referent is no cell of the storage. The text with the cut
    says it does not. -/
theorem old_text_uncovered :
    boundCoversOld storageAll referentName = true ∧
    boundCovers storageAll referentName = false ∧
    Denotes world lentMem referentName outside ∧
    ¬ Denotes world lentMem storageAll outside :=
  ⟨by decide, by decide, ⟨[], fun _ => owned_nil, rfl⟩, storage_not_outside⟩

/-- A link proven for `*w` alone. -/
def storageOnly : Parent := { holder := 1, retired := none, definite := true, only := [storageAll] }

/-- The excuse rule needs the cut too: with the old text a link proven for
    `*w` alone would count as proven for `*w.r`, a cell none of its bounds
    stands for. `covers_permits` fails for that reading. -/
theorem old_covers_unpermitted :
    storageOnly.coversOld referentName = true ∧ storageOnly.covers referentName = false ∧
    Denotes world lentMem referentName outside ∧
    ¬ Permits world lentMem storageOnly outside :=
  ⟨by decide, by decide, ⟨[], fun _ => owned_nil, rfl⟩,
    fun permits => by
      cases permits.2 with
      | inl empty => cases empty
      | inr bound =>
          obtain ⟨bound, inside, stands⟩ := bound
          have listed : bound ∈ [storageAll] := inside
          cases listed with
          | head => exact storage_not_outside stands
          | tail _ none => cases none⟩

/-- A loan over `*w` that retains an ended shared loan on `*w.r`. -/
def referentCarrier : Loan :=
  { holder := 7, sources := [storageAll], mutable := true,
    parents :=
      [{ holder := 2,
         retired := some { instruction := some 9, sources := [referentName], mutable := false },
         definite := true, only := [] }] }

/-- The old text dropped that link; the text with the cut keeps it. -/
theorem old_text_prunes_referent :
    (pruneCoveredOld referentCarrier).parents = [] ∧
    (pruneCovered referentCarrier).parents = referentCarrier.parents := by
  decide

theorem coveredRetiredOld_prefix {loan : Loan} {q : Parent} {old : RetiredLoan}
    (retired : q.retired = some old) (pruned : coveredRetiredOld loan q = true) :
    (old.mutable = true → loan.mutable = true) ∧
      ∀ inner ∈ old.sources, ∃ outer ∈ loan.sources,
        outer.root = inner.root ∧ isPrefix outer.path inner.path = true := by
  simp only [coveredRetiredOld, retired, Bool.and_eq_true, Bool.or_eq_true, List.all_eq_true,
    List.any_eq_true, Bool.not_eq_true', boundCoversOld, decide_eq_true_eq] at pruned
  obtain ⟨strong, inside⟩ := pruned
  refine ⟨?_, ?_⟩
  · intro exclusive
    cases strong with
    | inl h => exact h
    | inr h =>
        rw [exclusive] at h
        cases h
  · intro inner member
    obtain ⟨outer, held, root, pre⟩ := inside inner member
    exact ⟨outer, held, root, pre⟩

/-- The old text dropped no restriction this model can state. After it has
    pruned a retired link, an access the test admits still touches no cell
    that the ended exclusive loan covered, unless the accessing reference
    descends from the carrier. The ended loan names storage, as every
    exclusive loan does, and there the two texts agree. -/
theorem old_pruned_access_untouched {w : World} {entry now : Mem} {anc : Ancestry}
    (unique : Unique w entry) (lent : Lent w entry) (stable : Stable w entry now)
    {k h : Holder} {loan : Loan} {q : Parent} {old : RetiredLoan} {rest : Path}
    {write : Bool}
    (kNames : Names w entry k) (hNames : Names w entry h)
    (hCut : WellCut h.source) (kOwned : Owned k.source.path)
    (cuts : ∀ s ∈ loan.sources, WellCut s)
    (retired : q.retired = some old) (pruned : coveredRetiredOld loan q = true)
    (held : k.source ∈ old.sources) (exclusive : old.mutable = true)
    (links : LinkSound w entry anc h)
    (admitted : refuses (pruneCoveredOld loan) (h.place rest) write = false) :
    ∀ d, Touches now h rest d → Covers now k d → anc h.id loan.holder none := by
  obtain ⟨strong, inside⟩ := coveredRetiredOld_prefix retired pruned
  obtain ⟨outer, member, root, pre⟩ := inside k.source held
  exact covered_access_untouched (loan := pruneCoveredOld loan) unique lent stable kNames
    hNames hCut kOwned member (cuts outer member) root pre (strong exclusive) links admitted

/-- The same for writes, with no hypothesis on the ended loan: a cell that a
    write changes is a cell of the storage, so the name of the ended loan
    that reaches it names storage. A footprint inside a referent, the only
    kind the two texts treat differently, is out of reach of every write. -/
theorem old_pruned_write_unread {w : World} {entry now : Mem} {anc : Ancestry}
    (unique : Unique w entry) (lent : Lent w entry) (stable : Stable w entry now)
    {k h : Holder} {loan : Loan} {q : Parent} {old : RetiredLoan} {rest : Path}
    (kNames : Names w entry k) (hNames : Names w entry h)
    (hCut : WellCut h.source) (target : Owned (h.source.path ++ rest))
    (cuts : ∀ s ∈ loan.sources, WellCut s)
    (retired : q.retired = some old) (pruned : coveredRetiredOld loan q = true)
    (held : k.source ∈ old.sources)
    (links : LinkSound w entry anc h)
    (admitted : refuses (pruneCoveredOld loan) (h.place rest) true = false) :
    ∀ d, Writes now h rest d → Reads now k d → anc h.id loan.holder none := by
  obtain ⟨_, inside⟩ := coveredRetiredOld_prefix retired pruned
  obtain ⟨outer, member, root, pre⟩ := inside k.source held
  exact covered_write_unread (loan := pruneCoveredOld loan) unique lent stable kNames hNames
    hCut target member (cuts outer member) root pre links admitted

/-- A second copy of `w.r`, holder 8. -/
def otherCopy : Holder := { id := 8, source := referentName, links := [], cell := outside }

/-- A loan over `*w` that retains an ended exclusive loan on `*w.r`. No
    program has one: an exclusive borrow cannot pass a `&T`. -/
def untypedCarrier : Loan :=
  { holder := 7, sources := [storageAll], mutable := true,
    parents :=
      [{ holder := 2,
         retired := some { instruction := some 9, sources := [referentName], mutable := true },
         definite := true, only := [] }] }

/-- What the old text would have dropped. Take away the hypothesis that an
    exclusive loan names storage: an ended exclusive loan on `*w.r`, retained
    by a loan over `*w`. The old text prunes its link, and the test then
    admits a read of `*w.r` through another copy, a cell the ended loan
    covered. The text with the cut keeps the link and the test refuses. -/
theorem old_text_untyped_control :
    ¬ Owned copyOutside.source.path ∧
    (pruneCoveredOld untypedCarrier).parents = [] ∧
    (pruneCovered untypedCarrier).parents = untypedCarrier.parents ∧
    refuses (pruneCoveredOld untypedCarrier) (otherCopy.place []) false = false ∧
    refuses (pruneCovered untypedCarrier) (otherCopy.place []) false = true ∧
    Touches lentMem otherCopy [] outside ∧ Covers lentMem copyOutside outside :=
  ⟨by decide, by decide, by decide, by decide, by decide,
    Or.inr ⟨[], rfl⟩, ⟨[], owned_nil, rfl⟩⟩

end Vva.ReferentCut
