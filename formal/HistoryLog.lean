import Std

/-!
The root is fixed. The list contains records 1, 2, ... in file order.
An object is identified with its exact byte string under the unambiguous
digest assumption. The codec and the child-to-blob projection are parameters.
No property of a hash function is proved or used to recover bytes from a tip.
-/
namespace HistoryCrash

abbrev Bytes := List UInt8
abbrev Object := Bytes
abbrev Tip := Nat

inductive Event where
  | plain (data : Bytes)
  | birth (archive : Object)
  deriving DecidableEq

structure Request where
  action : Nat
  prev : Tip
  child : Object
  event : Event
  deriving DecidableEq

structure Spec where
  root : Bytes
  rootTip : Tip
  rootRef : Object
  encode : Nat → Request → Bytes × Tip
  blobs : Object → List Object

structure Frame where
  index : Nat
  req : Request
  bytes : Bytes
  tip : Tip
  deriving DecidableEq

abbrev Log := List Frame

structure Boundary where
  index : Nat
  stop : Nat
  tip : Tip
  deriving DecidableEq

variable (s : Spec)

def Spec.needs (q : Request) : List Object :=
  match q.event with
  | .plain _ => []
  | .birth archive => archive :: q.child :: s.blobs q.child

def Spec.bytes (xs : Log) : Bytes := s.root ++ xs.flatMap Frame.bytes

def Spec.point (xs : Log) : Boundary :=
  ⟨xs.length, (s.bytes xs).length, (xs.getLast?.map Frame.tip).getD s.rootTip⟩

def Spec.reference (xs : Log) : Object :=
  (xs.getLast?.map (fun f => f.req.child)).getD s.rootRef

def Spec.record (n : Nat) (q : Request) : Frame :=
  let encoded := s.encode n q
  ⟨n, q, encoded.1, encoded.2⟩

-- Store.append takes the link from the locked log, even if a caller failed
-- to compare its original expected tip again after releasing the lock.
def Spec.draft (xs : Log) (q : Request) : Frame :=
  s.record (xs.length + 1) { q with prev := (s.point xs).tip }

def findAction (xs : Log) (a : Nat) := xs.find? fun f => f.req.action == a

inductive Answer where
  | eligible
  | recorded (n : Nat) (tip : Tip)
  | written (n : Nat) (tip : Tip)
  | conflict
  | stale (n : Nat) (tip : Tip) (child : Object)
  deriving DecidableEq

def Spec.settle (xs : Log) (q : Request) : Answer :=
  match findAction xs q.action with
  | some f => if f.req = q then .recorded f.index f.tip else .conflict
  | none => if q.prev = (s.point xs).tip then .eligible
            else .stale xs.length (s.point xs).tip (s.reference xs)

theorem eligible_iff (xs : Log) (q : Request) :
    s.settle xs q = .eligible ↔ findAction xs q.action = none ∧ q.prev = (s.point xs).tip := by
  unfold Spec.settle
  cases findAction xs q.action <;> simp <;> split <;> simp_all

theorem draft_request {xs : Log} {q : Request} (h : s.settle xs q = .eligible) :
    (s.draft xs q).req = q := by
  simp [Spec.draft, Spec.record, ← ((eligible_iff s xs q).mp h).2]

theorem stale {xs : Log} {q : Request} (fresh : findAction xs q.action = none)
    (moved : q.prev ≠ (s.point xs).tip) :
    s.settle xs q = .stale xs.length (s.point xs).tip (s.reference xs) := by
  simp [Spec.settle, fresh, moved]

theorem find_extension {xs ys : Log} {a : Nat} {f : Frame}
    (found : findAction xs a = some f) (ext : xs <+: ys) :
    findAction ys a = some f := by
  obtain ⟨zs, rfl⟩ := ext
  unfold findAction at *
  rw [List.find?_append, found]
  rfl

theorem exact_retry {xs ys : Log} {f : Frame}
    (found : findAction xs f.req.action = some f) (ext : xs <+: ys) :
    s.settle ys f.req = .recorded f.index f.tip := by
  simp [Spec.settle, find_extension found ext]

theorem action_conflict {xs ys : Log} {q : Request} {f : Frame}
    (found : findAction xs q.action = some f) (ext : xs <+: ys) (other : f.req ≠ q) :
    s.settle ys q = .conflict := by
  simp [Spec.settle, find_extension found ext, other]

theorem recorded_iff {xs : Log} {q : Request} {n : Nat} {t : Tip} :
    s.settle xs q = .recorded n t ↔
    ∃ f, findAction xs q.action = some f ∧ f.req = q ∧ f.index = n ∧ f.tip = t := by
  unfold Spec.settle
  cases findAction xs q.action <;> simp <;> split <;> simp_all

-- Canonical, linked, action-checked prefixes. There is no bound on the
-- number of applications of snoc, or on the length of the initial prefix.
inductive Valid : Log → Prop where
  | root : Valid []
  | snoc {xs : Log} {q : Request} (prior : Valid xs) (ok : s.settle xs q = .eligible) :
      Valid (xs ++ [s.draft xs q])

def actions (xs : Log) := xs.map fun f => f.req.action

theorem Valid.unique {xs : Log} (v : Valid s xs) : (actions xs).Nodup := by
  induction v with
  | root => exact List.nodup_nil
  | @snoc xs q _ ok ih =>
    unfold actions List.Nodup at *
    rw [List.map_append, List.map_singleton, draft_request s ok]
    refine List.pairwise_append.mpr ⟨ih, by simp, ?_⟩
    intro a ha b hb
    obtain ⟨f, mem, rfl⟩ := List.mem_map.mp ha
    obtain rfl := List.mem_singleton.mp hb
    exact fun e => List.find?_eq_none.mp ((eligible_iff s xs q).mp ok).1 f mem
      (beq_iff_eq.mpr e)

theorem Valid.locate {xs : Log} (v : Valid s xs) {f : Frame} (mem : f ∈ xs) :
    ∃ before, before ++ [f] <+: xs ∧ f.index = before.length + 1 ∧
      f = s.draft before f.req := by
  induction v with
  | root => cases mem
  | @snoc xs q _ ok ih =>
    rcases List.mem_append.mp mem with old | last
    · obtain ⟨pre, p, idx, eq⟩ := ih old
      exact ⟨pre, p.trans (List.prefix_append _ _), idx, eq⟩
    · obtain rfl := List.mem_singleton.mp last
      exact ⟨xs, List.prefix_rfl, rfl, by rw [draft_request s ok]⟩

theorem appended_lookup {xs : Log} {q : Request} (ok : s.settle xs q = .eligible) :
    findAction (xs ++ [s.draft xs q]) q.action = some (s.draft xs q) := by
  have absent := ((eligible_iff s xs q).mp ok).1
  unfold findAction at *
  simp [List.find?_append, absent, draft_request s ok]

-- Re-encode complete records in order into a fresh .log-next, starting
-- from the root at byte zero. The unframed suffix is never an input.
def Spec.copy (xs : Log) : Log := xs.map fun f => s.record f.index f.req

theorem recovery_copy {xs : Log} (v : Valid s xs) : s.copy xs = xs := by
  induction v with
  | root => rfl
  | @snoc xs q _ _ ih =>
    unfold Spec.copy at *
    rw [List.map_append, ih]
    rfl

theorem bytes_prefix {xs ys : Log} (p : xs <+: ys) : s.bytes xs <+: s.bytes ys := by
  obtain ⟨zs, rfl⟩ := p
  exact ⟨zs.flatMap Frame.bytes, by simp [Spec.bytes]⟩

theorem recovery_copy_prefix {xs ys : Log} (v : Valid s ys) (p : xs <+: ys) :
    xs <+: s.copy ys ∧ s.bytes xs <+: s.bytes (s.copy ys) := by
  rw [recovery_copy s v]
  exact ⟨p, bytes_prefix s p⟩

end HistoryCrash
