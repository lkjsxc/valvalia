import HistoryLog

namespace HistoryCrash

-- Each counterexample changes one guard or write in the same transition system.
inductive Policy where
  | protocol
  | truncateLive
  | noObjectMark
  | noObjectSync
  | noSecond
  deriving DecidableEq

/-- Every visible object has immutable content. names contains the readable
names, disk the durable directory entries. synced tracks exact file contents,
including synced private stages which need not have a durable name. -/
structure Objects where
  initialized : Bool
  names : List Object
  disk : List Object
  synced : List Object
  mark : Option Object

namespace Objects

variable {o p : Objects}

def Durable (o : Objects) (k : Object) : Prop :=
  o.initialized = true ∧ k ∈ o.disk ∧ k ∈ o.synced

structure Good (o : Objects) : Prop where
  initialized : o.initialized = true
  readable : o.disk ⊆ o.names
  bytes : o.names ⊆ o.synced
  covered : ∀ k ∈ o.names, k ∈ o.disk ∨ o.mark = some k

-- These are cuts of a *single* critical section, including a fresh restage
-- and replacement of a pending name. Death or sync failure before rename
-- can leave a mark, after rename it can leave a clean, unpersisted entry.
-- No later bare directory sync is relied on to persist such an entry.
inductive Cut where
  | marked
  | renamed
  | synced
  | cleared

def publish (o : Objects) (policy : Policy) (k : Object) (cut : Cut) : Objects :=
  let staged := { o with synced := k :: o.synced,
                         mark := if policy = .noObjectMark then none else some k }
  let renamed := { staged with names := k :: o.names }
  let persisted := if policy = .noObjectSync then renamed
                   else { renamed with disk := renamed.names }
  match cut with
  | .marked => staged
  | .renamed => renamed
  | .synced => persisted
  | .cleared => { persisted with mark := none }

inductive Change (policy : Policy) : Objects → Objects → Prop where
  | put (o : Objects) (k : Object) (cut : Cut)
      (locked : o.mark = none ∨ o.mark = some k) :
      Change policy o (o.publish policy k cut)
  | discard (o : Objects) (absent : ∀ k ∈ o.names, o.mark ≠ some k) :
      Change policy o { o with mark := none }

theorem Change.sound (ok : Good o) (step : Change .protocol o p) :
    Good p ∧ o.disk ⊆ p.disk := by
  cases step with
  | discard absent =>
    exact ⟨⟨ok.initialized, ok.readable, ok.bytes,
      fun k mem => .inl ((ok.covered k mem).resolve_right (absent k mem))⟩, fun _ h => h⟩
  | put k cut locked =>
    have covered : ∀ x ∈ o.names, x ∈ o.disk ∨ some k = some x := by
      intro x mem
      rcases ok.covered x mem with h | h
      · exact .inl h
      · rcases locked with eq | eq
        · cases eq.symm.trans h
        · exact .inr (eq.symm.trans h)
    have plus : o.disk ⊆ k :: o.names := fun _ h => .tail _ (ok.readable h)
    have bytes : k :: o.names ⊆ k :: o.synced := List.cons_subset_cons _ ok.bytes
    cases cut with
    | marked =>
      exact ⟨⟨ok.initialized, ok.readable, fun _ h => .tail _ (ok.bytes h), covered⟩,
        fun _ h => h⟩
    | renamed =>
      refine ⟨⟨ok.initialized, plus, bytes, ?_⟩, fun _ h => h⟩
      intro x mem
      rcases List.mem_cons.mp mem with rfl | old
      · exact .inr rfl
      · exact covered x old
    | synced | cleared =>
      exact ⟨⟨ok.initialized, fun _ h => h, bytes, fun _ h => .inl h⟩, plus⟩

-- After power loss the surviving entries are durable. A torn or stale mark
-- may denote any object (including an absent one), or none at all.
def power (o : Objects) (keep : List Object) (mark : Option Object) : Objects :=
  ⟨o.initialized, keep, keep, keep, mark⟩

theorem power_good (ok : Good o) (keep : List Object) (mark : Option Object) :
    Good (o.power keep mark) :=
  ⟨ok.initialized, fun _ h => h, fun _ h => h, fun _ h => .inl h⟩

def Ready (s : Spec) (o : Objects) (q : Request) : Prop :=
  ∀ k ∈ s.needs q, o.Durable k

def Protects (s : Spec) (o : Objects) (xs : Log) : Prop :=
  ∀ f ∈ xs, Ready s o f.req

variable {s : Spec} {q : Request} {xs : Log}

theorem ready_after_lock (ok : Good o) (clear : o.mark = none)
    (visible : s.needs q ⊆ o.names) : Ready s o q := by
  intro k mem
  have seen := visible mem
  refine ⟨ok.initialized, ?_, ok.bytes seen⟩
  rcases ok.covered k seen with h | h
  · exact h
  · cases clear.symm.trans h

theorem Ready.keep (r : Ready s o q) (ok : Good p) (more : o.disk ⊆ p.disk) :
    Ready s p q := by
  intro k mem
  have name := more (r k mem).2.1
  exact ⟨ok.initialized, name, ok.bytes (ok.readable name)⟩

theorem Protects.keep (r : Protects s o xs) (ok : Good p) (more : o.disk ⊆ p.disk) :
    Protects s p xs := fun f mem => (r f mem).keep ok more

theorem Protects.restrict {ys : Log} (r : Protects s o ys) (h : xs <+: ys) :
    Protects s o xs := fun f mem => r f (h.subset mem)

theorem Protects.append (r : Protects s o xs) (ready : Ready s o q)
    (eligible : s.settle xs q = .eligible) :
    Protects s o (xs ++ [s.draft xs q]) := by
  intro f mem
  rcases List.mem_append.mp mem with old | last
  · exact r f old
  · obtain rfl := List.mem_singleton.mp last
    rw [draft_request s eligible]
    exact ready

end Objects
end HistoryCrash
