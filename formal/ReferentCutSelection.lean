import ReferentCutIndex

/-!
# The two sets enumerated by `remove_place`

For whole locals the holder bucket can contain just its own key. A child
is listed once even if it has several live links into the same local.
Retired links still contribute footprints to the root maps.
-/

namespace Vva.ReferentCut

def Loans.keys (t : Loans) (children : Bool) :=
  if children then t.descendants else t.forHolder

def Loan.selects (g : Loan) (children : Bool) (k r : Nat) : Bool :=
  if children then g.parents.any (fun p => p.live r) else decide (k = r)

def Selected (t : Loans) : Prop :=
  ∀ children r, (t.keys children r).Nodup ∧
    ∀ k, k ∈ t.keys children r ↔ ∃ g, t.values k = some g ∧ g.selects children k r = true

theorem bucket_distinct (add : Bool) (h key r : Nat) {m : RootMap}
    (ok : (bucket m r).Nodup) : (bucket (editBucket add h m key) r).Nodup := by
  by_cases hit : key = r
  · cases add with
    | true =>
      simp only [bucket, editBucket, hit, if_true, Option.getD_some]
      by_cases present : h ∈ (m r).getD []
      · rw [List.insert_of_mem present]
        exact ok
      · rw [List.insert_of_not_mem present]
        exact List.nodup_cons.mpr ⟨present, ok⟩
    | false =>
      have eq : bucket (editBucket false h m key) r =
          (bucket m r).filter (fun j => decide (j ≠ h)) := by
        simp only [bucket, editBucket, hit, if_true, Bool.false_eq_true, if_false]
        cases m r with
        | none => rfl
        | some xs =>
          simp only [removeIndex, Option.getD_some]
          cases xs.filter (fun j => decide (j ≠ h)) <;> rfl
      rw [eq]
      exact ok.sublist List.filter_sublist
  · simpa [editBucket, bucket, hit] using ok

theorem parents_distinct (add : Bool) (h r : Nat) (ps : List Parent) (m : RootMap)
    (ok : (bucket m r).Nodup) :
    (bucket (ps.foldl (editParent add h) m) r).Nodup := by
  induction ps generalizing m with
  | nil => exact ok
  | cons p ps ih =>
    apply ih
    unfold editParent
    split
    · exact bucket_distinct _ _ _ _ ok
    · exact ok

theorem keys_edit (t : Loans) (add : Bool) (h : Nat) (g : Loan)
    (children : Bool) (k r : Nat) :
    k ∈ (t.edit add h g).keys children r ↔
      if h = k ∧ g.selects children k r = true then add = true else k ∈ t.keys children r := by
  cases children with
  | false =>
    by_cases same : h = k
    · subst k
      simpa [Loans.keys, Loans.forHolder, Loans.edit, Loan.selects] using
        bucket_edit add h h r t.holders h
    · simpa [Loans.keys, Loans.forHolder, Loans.edit, Loan.selects, same] using
        bucket_edit add h k r t.holders h
  | true =>
    apply fold_membership (editParent add h) (fun p => p.live r) add h k r
    intro m p
    unfold editParent
    split
    · rename_i live
      simpa [Parent.live, live] using bucket_edit add h k r m p.holder
    · rename_i dead
      simp [Parent.live, dead]

theorem selected_empty : Selected Loans.empty := by
  intro children r
  cases children <;>
    simp [Loans.keys, Loans.forHolder, Loans.descendants, bucket, Loans.empty]

theorem Selected.distinct_edit {t : Loans} (ok : Selected t) (add : Bool) (h : Nat)
    (g : Loan) (children : Bool) (r : Nat) : ((t.edit add h g).keys children r).Nodup := by
  cases children with
  | false => exact bucket_distinct add h h r (m := t.holders) (ok false r).1
  | true => exact parents_distinct add h r g.parents t.parents (ok true r).1

theorem Selected.remove {t : Loans} (ok : Selected t) (h : Nat) : Selected (t.remove h) := by
  unfold Loans.remove
  cases old : t.values h with
  | none => exact ok
  | some g =>
    intro children r
    refine ⟨ok.distinct_edit _ _ _ _ _, fun k => ?_⟩
    rw [keys_edit, (ok children r).2]
    by_cases same : h = k
    · subst k
      simp [Loans.edit, old]
    · simp [Loans.edit, same]

theorem Selected.push {t : Loans} (ok : Selected t) (x : Loan) : Selected (t.push x) := by
  let g := pruneCovered x
  change Selected ((t.remove g.holder).edit true g.holder g)
  intro children r
  refine ⟨(ok.remove _).distinct_edit _ _ _ _ _, fun k => ?_⟩
  rw [keys_edit, (ok.remove _ children r).2]
  by_cases same : g.holder = k
  · subst k
    simp [Loans.edit, values_remove]
  · simp [Loans.edit, same]

theorem values_remove_at (t : Loans) (h k : Nat) :
    (t.remove h).values k = if h = k then none else t.values k := by
  by_cases same : h = k
  · subst k
    simp [values_remove]
  · unfold Loans.remove
    cases t.values h <;> simp [Loans.edit, same]

theorem values_push (t : Loans) (x : Loan) (k : Nat) :
    (t.push x).values k = if x.holder = k then some (pruneCovered x) else t.values k := by
  change (if x.holder = k then some (pruneCovered x) else (t.remove x.holder).values k) = _
  rw [values_remove_at]
  split <;> rfl

/-- The two unwraps fail explicitly if a snapshotted key has disappeared. -/
def Loans.takeLoan (t : Loans) (k : Nat) : Option (Loan × Loans) :=
  (t.values k).map (fun x => (x, t.remove k))

def rewriteChild (old : Loan) (i : Nat) (child : Loan) : Loan :=
  { child with parents :=
      if old.mutable || overlapsSources old.sources child.sources then
        retireParent child.parents old i
      else dropParent child.parents old.holder }

/-- Consume the fixed list of keys selected by the parent index. -/
def Loans.visitKeys (old : Loan) (i : Nat) (t : Loans) : List Nat → Option Loans
  | [] => some t
  | k :: ks => do
    let (child, rest) ← t.takeLoan k
    Loans.visitKeys old i (rest.push (rewriteChild old i child)) ks

/-- The child snapshot is made from the table returned by the first
    removal. The caller may enumerate each set in any order. -/
def Loans.endIndexed (t : Loans) (h i : Nat) (order : List Nat → List Nat := id) :
    Option Loans :=
  (order (t.forHolder h)).foldlM (fun u k => do
    if k = h then
      let (old, rest) ← u.takeLoan k
      Loans.visitKeys old i rest (order (rest.descendants k))
    else pure u) t

theorem visitKeys_success (old : Loan) (i : Nat) (ks : List Nat) (t : Loans)
    (roots : Indexed t) (ok : Selected t) (distinct : ks.Nodup)
    (ready : ∀ k ∈ ks, ∃ x, t.values k = some x ∧ x.holder = k ∧
      x.parents.any (fun p => p.live old.holder) = true) :
    ∃ u, Loans.visitKeys old i t ks = some u ∧ Indexed u ∧ Selected u ∧
      ∀ j, u.values j = if j ∈ ks then (t.values j).map (endChild old i) else t.values j := by
  induction ks generalizing t with
  | nil => exact ⟨t, rfl, roots, ok, fun j => by simp⟩
  | cons k ks ih =>
    obtain ⟨fresh, rest⟩ := List.nodup_cons.mp distinct
    obtain ⟨x, read, key, live⟩ := ready k (by simp)
    let v := (t.remove k).push (rewriteChild old i x)
    have edit (j : Nat) : v.values j =
        if k = j then some (endChild old i x) else t.values j := by
      unfold v
      rw [values_push, values_remove_at]
      simp only [rewriteChild, key, endChild, live, if_true]
      split <;> rfl
    have unread : ∀ j ∈ ks, ∃ y, v.values j = some y ∧ y.holder = j ∧
        y.parents.any (fun p => p.live old.holder) = true := by
      intro j member
      rw [edit, if_neg (show k ≠ j from fun eq => fresh (eq.symm ▸ member))]
      exact ready j (by simp [member])
    obtain ⟨u, done, indexed, selected, atKey⟩ :=
      ih v ((roots.remove k).push _) ((ok.remove k).push _) rest unread
    refine ⟨u, ?_, indexed, selected, fun j => ?_⟩
    · simp only [Loans.visitKeys, Loans.takeLoan, read, Option.map_some, Option.bind_some]
      exact done
    · rw [atKey, edit]
      by_cases same : k = j
      · subst j
        simp [fresh, read]
      · simp [same, Ne.symm same]

theorem Selected.holder {t : Loans} (ok : Selected t) (h : Nat)
    {ks : List Nat} (order : (t.forHolder h).Perm ks) :
    ks = if (t.values h).isSome then [h] else [] := by
  have mem (k : Nat) : k ∈ ks ↔ (t.values h).isSome = true ∧ k = h := by
    rw [← order.mem_iff]
    change k ∈ t.keys false h ↔ _
    rw [(ok false h).2]
    by_cases same : k = h
    · subst k
      cases t.values h <;> simp [Loan.selects]
    · simp [Loan.selects, same]
  cases ks with
  | nil =>
    have miss := mem h
    cases read : t.values h <;> simp_all
  | cons x xs =>
    obtain ⟨hit, rfl⟩ := (mem x).mp (by simp)
    have fresh := (List.nodup_cons.mp (order.nodup (ok false x).1)).1
    cases xs with
    | nil => simp [hit]
    | cons y ys =>
      have same := ((mem y).mp (by simp)).2
      exact (fresh (by simp [same])).elim

theorem Selected.end_success {t : Loans} (ok : Selected t) (roots : Indexed t)
    (keyed : ∀ k x, t.values k = some x → x.holder = k)
    (h i : Nat) (order : List Nat → List Nat) (perm : ∀ xs : List Nat, xs.Perm (order xs)) :
    ∃ u, t.endIndexed h i order = some u ∧ Indexed u ∧ Selected u ∧
      ∀ j, u.values j = match t.values h with
        | none => t.values j
        | some old => ((t.remove h).values j).map (endChild old i) := by
  unfold Loans.endIndexed
  rw [ok.holder h (perm _)]
  cases read : t.values h with
  | none => exact ⟨t, rfl, roots, ok, fun _ => rfl⟩
  | some old =>
    have key := keyed h old read
    let v := t.remove h
    let ks := order (v.descendants h)
    have snap := (ok.remove h) true h
    have mem (k : Nat) : k ∈ ks ↔
        ∃ x, v.values k = some x ∧ x.parents.any (fun p => p.live h) = true :=
      (perm (v.descendants h)).mem_iff.symm.trans (snap.2 k)
    have ready : ∀ k ∈ ks, ∃ x, v.values k = some x ∧ x.holder = k ∧
        x.parents.any (fun p => p.live old.holder) = true := by
      intro k member
      obtain ⟨x, found, live⟩ := (mem k).mp member
      refine ⟨x, found, keyed k x ?_, key.symm ▸ live⟩
      rw [show v = t.remove h from rfl, values_remove_at] at found
      split at found
      · cases found
      · exact found
    obtain ⟨u, done, indexed, selected, atKey⟩ :=
      visitKeys_success old i ks v (roots.remove h) (ok.remove h)
        ((perm _).nodup snap.1) ready
    refine ⟨u, ?_, indexed, selected, fun j => ?_⟩
    · simp only [Option.isSome_some, if_true, List.foldlM_cons, Loans.takeLoan, read,
        Option.map_some, Option.bind_some, List.foldlM_nil]
      change (Loans.visitKeys old i v ks).bind some = some u
      rw [done]
      rfl
    · rw [atKey]
      split
      · rfl
      · rename_i miss
        change v.values j = (v.values j).map _
        cases found : v.values j with
        | none => rfl
        | some x =>
          have dead : ¬ x.parents.any (fun p => p.live old.holder) = true := by
            rw [key]
            exact fun live => miss ((mem j).mpr ⟨x, found, live⟩)
          simp [endChild, dead]

end Vva.ReferentCut
