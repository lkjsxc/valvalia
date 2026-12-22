import ReferentCutControls

/-!
A path here has already been typed. The type graph identifies each edge
inside one recursive component and marks each exit with its source type.
The labels of external referents denote entry targets, including after a
store. A class is one holder for the join of the loans of its members.
-/
namespace Vva.ReferentCut

inductive ClassStep where
  | internalEdge
  | knot (exitType : Nat)
  | field (index : Nat)
  | index (operand : Nat)
  | each
  deriving DecidableEq

def classStep : ClassStep → List ClassStep
  | .internalEdge => []
  | .index _ => [.each]
  | x => [x]

def classPath (path : List ClassStep) := path.flatMap classStep

theorem class_stable (p q : List ClassStep) :
    classPath (p ++ q) = classPath (p ++ classPath q) := by
  have stable : classPath (classPath q) = classPath q := by
    induction q with
    | nil => rfl
    | cons a q ih => cases a <;> simp [classPath, classStep] at ih ⊢ <;> exact ih
  simp only [classPath, List.flatMap_append] at stable ⊢
  rw [stable]

theorem class_recursive (p q : List ClassStep) :
    classPath (p ++ .internalEdge :: q) = classPath (p ++ q) := by
  simp [classPath, classStep]

/-- For a weak store both inputs see the same live holders. Hence no
    vacuous link from a missing holder can be used as an excuse. -/
theorem class_history (anc : Ancestry) (active : List Nat) :
    joinedHistory anc (fun k => k ∉ active ∧ k ∈ active) = anc := by
  funext child holder retired
  simp [joinedHistory]

structure ClassMember (w : World) (m : Mem) (anc : Ancestry) (h : Holder) : Prop where
  names : Names w m h
  sourced : h.Sourced
  links : LinkSound w m anc h

variable {w : World} {m : Mem} {anc : Ancestry} {h : Holder} {other : Loan}

/-- Apply once per old member, retaining each actual target. -/
theorem class_store_old (unique : Unique w m) (lent : Lent w m) (active : List Nat)
    (cuts : ∀ t ∈ other.sources, WellCut t)
    (live : ∀ p ∈ other.parents, p.retired = none → p.holder ∈ active)
    (ok : ClassMember w m anc h) :
    ClassMember w m anc (h.joined (joinLoan (h.loan false) other active active)) := by
  refine ⟨ok.names, joined_sourced_left false active active ok.sourced cuts, ?_⟩
  have links := joined_holder_left unique lent false (activeLeft := active) cuts live
    ok.names ok.sourced ok.links
  rwa [class_history] at links

theorem class_store_new (unique : Unique w m) (lent : Lent w m) (active : List Nat)
    (same : other.holder = h.id) (cuts : ∀ t ∈ other.sources, WellCut t)
    (live : ∀ p ∈ other.parents, p.retired = none → p.holder ∈ active)
    (ok : ClassMember w m anc h) :
    ClassMember w m anc (h.joined (joinLoan other (h.loan false) active active)) := by
  refine ⟨ok.names, joined_sourced_right false active active ok.sourced cuts, ?_⟩
  have links := joined_holder_right unique lent false (activeRight := active) same cuts live
    ok.names ok.sourced ok.links
  rwa [class_history] at links

/-- A read can select any represented member, independently of its index. -/
theorem class_read {members : List Holder} (ok : ∀ g ∈ members, ClassMember w m anc g)
    (selected : h ∈ members) :
    h.source ∈ (h.loan false).sources ∧ Names w m h ∧ LinkSound w m anc h := by
  have member := ok h selected
  exact ⟨member.sourced.held, member.names, member.links⟩

/-- Ending the whole owner removes its elements and records together. -/
theorem class_end {owner : Nat} {elements : Nat → List Holder} {records : Nat → Option Loan}
    (ok : ∀ i g, g ∈ elements i → records i = some (g.loan false)) :
    ∀ i g, g ∈ (if i = owner then [] else elements i) →
      (if i = owner then none else records i) = some (g.loan false) := by
  intro i g present
  split at present
  · contradiction
  · rename_i different
    rw [if_neg different]
    exact ok i g present

def classAllows (entry : SourceBound) (inputs : List SourceBound) (s : SourceBound) : Bool :=
  decide (s = entry) || inputs.any fun input =>
    decide (input.root = s.root) && decide (input.cut = s.cut) && isPrefix input.path s.path

/-- Check each external store at the write. A write can leave old references
    in the class. Static references need no parameter source in this model. -/
inductive ClassBody (entry : SourceBound) (inputs : List SourceBound) : List SourceBound → Prop
  | start : ClassBody entry inputs [entry]
  | write {old : List SourceBound} {s : SourceBound} :
      ClassBody entry inputs old → classAllows entry inputs s = true → ClassBody entry inputs (s :: old)
  | remove {old remaining : List SourceBound} :
      ClassBody entry inputs old → (∀ s ∈ remaining, s ∈ old) → ClassBody entry inputs remaining

theorem class_external {entry : SourceBound} {inputs values : List SourceBound}
    (body : ClassBody entry inputs values) :
    ∀ s ∈ values, s = entry ∨ ∃ input ∈ inputs, input.root = s.root ∧ input.cut = s.cut ∧
      ∃ rest, s.path = input.path ++ rest := by
  induction body with
  | start => simp
  | write old checked ih =>
    intro s member
    cases List.mem_cons.mp member with
    | inr earlier => exact ih s earlier
    | inl same =>
      subst s
      simp only [classAllows, Bool.or_eq_true, decide_eq_true_eq, List.any_eq_true,
        Bool.and_eq_true] at checked
      rcases checked with equal | ⟨input, inside, ⟨root, cut⟩, pre⟩
      · exact Or.inl equal
      · exact Or.inr ⟨input, inside, root, cut, isPrefix_iff.mp pre⟩
  | remove old subset ih => exact fun s member => ih s (subset s member)

theorem class_write_unread {now : Mem} {g : Holder} {rest : Path}
    (unique : Unique w m) (lent : Lent w m) (stable : Stable w m now)
    (stored : ClassMember w m anc g) (access : ClassMember w m anc h)
    (target : Owned (h.source.path ++ rest))
    (admitted : refuses (g.loan false) (h.place rest) true = false) :
    ∀ d, Writes now h rest d → Reads now g d → anc h.id g.id none :=
  admitted_write_unread unique lent stable stored.names access.names
    (stored.sourced.cuts _ stored.sourced.held) access.sourced target stored.sourced.held
    access.links admitted

theorem class_retained {now : Mem} {k : Holder} {q : Parent} {old : RetiredLoan}
    {rest : Path} {write : Bool} (unique : Unique w m) (lent : Lent w m) (stable : Stable w m now)
    (stored : ClassMember w m anc k) (access : ClassMember w m anc h)
    (owned : Owned k.source.path) (link : q ∈ other.parents) (retired : q.retired = some old)
    (held : k.source ∈ old.sources) (exclusive : old.mutable = true)
    (admitted : refuses other (h.place rest) write = false) :
    ∀ d, Touches now h rest d → Covers now k d →
      anc h.id other.holder none ∨ anc h.id q.holder q.retired :=
  retired_access_untouched unique lent stable stored.names access.names
    (stored.sourced.cuts _ stored.sourced.held) access.sourced owned link retired held
    exclusive access.links admitted

end Vva.ReferentCut
