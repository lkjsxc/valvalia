import HistoryJournal

/-!
One step runs to a cut under one lock. The two locks protect disjoint public
effects. Private or abandoned stages are unobservable before rename. Cuts
include death or a sync error before an effect, and the same effect becoming
durable without a reply. There is no bound on writers, steps or power cuts.
-/
namespace HistoryCrash

structure State where
  log : Journal
  objects : Objects
  checking : List Request
  staged : List Request

-- Record zero, the log name and the objects/ directory already exist.
-- The cache may be absent or point anywhere in the starting prefix.
-- An earlier failed object publication must still have its visible mark.
structure Initial (s : Spec) (u : State) : Prop where
  logNamed : u.log.dir.isSome
  installed : u.log.dir = u.log.name
  durable : u.log.disk = u.log.live
  valid : Valid s u.log.live
  cache : Journal.BoundaryOf s u.log.disk u.log.head
  saved : Journal.BoundaryOf s u.log.disk u.log.saved
  unmarked : u.log.marked = false → u.log.saved = u.log.head
  initialized : u.objects.initialized = true
  readable : u.objects.disk ⊆ u.objects.names
  synced : u.objects.names ⊆ u.objects.synced
  covered : ∀ k ∈ u.objects.names, k ∈ u.objects.disk ∨ u.objects.mark = some k
  dependencies : Objects.Protects s u.objects u.log.live
  idle : u.checking = [] ∧ u.staged = []

structure Invariant (s : Spec) (u : State) : Prop where
  log : u.log.Good s
  objects : u.objects.Good
  protectedLog : Objects.Protects s u.objects u.log.live
  ready : ∀ q ∈ u.staged, Objects.Ready s u.objects q

variable {s : Spec} {u v w : State} {q : Request} {a : Answer} {n : Nat} {t : Tip}

theorem Initial.invariant (i : Initial s u) : Invariant s u := by
  refine ⟨⟨?_, i.logNamed, i.valid, ?_, ?_, i.cache, i.saved, fun _ => i.installed,
    i.unmarked⟩, ⟨i.initialized, i.readable, i.synced, i.covered⟩, i.dependencies, ?_⟩
  · rw [← i.installed]
    exact i.logNamed
  · rw [i.durable]
    exact i.valid
  · rw [i.durable]
    exact List.prefix_rfl
  · simp [i.idle.2]

inductive Stop where
  | killed
  | syncFailed

abbrev Reply := Option (Request × Answer)

-- A completed write takes the same path as the last interruption cut.
def commit (s : Spec) (u : State) (q : Request) (cut : Journal.WriteCut) : State :=
  { u with log := u.log.write s q cut, staged := u.staged.erase q }

def finish (s : Spec) (u : State) (q : Request) : Answer :=
  .written (u.log.live.length + 1) (s.draft u.log.live q).tip

def Second (s : Spec) (policy : Policy) (u : State) (q : Request) : Prop :=
  policy = .noSecond ∨ s.settle u.log.live q = .eligible

inductive Step (s : Spec) (policy : Policy) : State → Reply → State → Prop where
  -- A stop retains visible state, removing any subset of private attempts.
  -- After a failed sync, even a successful bare resync can leave disk as is.
  | stop (u : State) (why : Stop) (checking staged : List Request)
      (c : checking ⊆ u.checking) (p : staged ⊆ u.staged) :
      Step s policy u none { u with checking, staged }
  | objects (u : State) (o : Objects) (change : Objects.Change policy u.objects o) :
      Step s policy u none { u with objects := o }
  | recover (u : State) (cut : Journal.RecoveryCut) :
      Step s policy u none { u with log := u.log.recover s policy cut }
  | power (u : State) (newName whole tail headMark : Bool) (head : Option Boundary)
      (image : Journal.HeadImage s u.log head) (keep : List Object) (mark : Option Object)
      (saved : u.objects.disk ⊆ keep) (visible : keep ⊆ u.objects.names) :
      Step s policy u none
        ⟨u.log.power newName whole tail headMark head, u.objects.power keep mark, [], []⟩
  -- Known, conflicting and stale answers can come from either settlement.
  | answer (u : State) (q : Request) (a : Answer) (opened : u.log.Open s)
      (result : s.settle u.log.live q = a) (done : a ≠ .eligible) :
      Step s policy u (some (q, a)) u
  | first (u : State) (q : Request) (opened : u.log.Open s)
      (ok : s.settle u.log.live q = .eligible) :
      Step s policy u none { u with checking := q :: u.checking }
  -- Plain actions have no birth obligations. A birth releases the object
  -- lock after validation, pending repair, and archive publication or reuse.
  -- Only visible inputs are tested here. Durability is a derived property.
  | stage (u : State) (q : Request) (first : q ∈ u.checking)
      (locked : s.needs q = [] ∨ u.objects.mark = none)
      (seen : s.needs q ⊆ u.objects.names) :
      Step s policy u none { u with checking := u.checking.erase q, staged := q :: u.staged }
  | interrupt (u : State) (q : Request) (staged : q ∈ u.staged)
      (opened : u.log.Open s) (again : Second s policy u q) (cut : Journal.WriteCut) :
      Step s policy u none (commit s u q cut)
  | write (u : State) (q : Request) (staged : q ∈ u.staged)
      (opened : u.log.Open s) (again : Second s policy u q) :
      Step s policy u (some (q, finish s u q)) (commit s u q (.head .clear))

-- Every finite continuation, including the empty one and any lost replies.
inductive Run (s : Spec) (policy : Policy) : State → State → Prop where
  | nil (u : State) : Run s policy u u
  | cons {u v w : State} {out : Reply} (step : Step s policy u out v) (rest : Run s policy v w) :
      Run s policy u w

theorem Run.trans {policy : Policy} (a : Run s policy u v) (b : Run s policy v w) :
    Run s policy u w := by
  induction a with
  | nil => exact b
  | cons step _ ih => exact .cons step (ih b)

def snapshot (s : Spec) (o : Objects) (xs : Log) : State :=
  let head := some (s.point xs)
  ⟨⟨some 0, some 0, xs, xs, false, head, head, false⟩, o, [], []⟩

-- Every valid log with prepublished dependencies can actually be built
-- one record at a time from record zero under the ordinary rules.
theorem Valid.replay {xs : Log} (v : Valid s xs) {o : Objects} (good : o.Good)
    (clear : o.mark = none) (deps : Objects.Protects s o xs) :
    Initial s (snapshot s o []) ∧ Run s .protocol (snapshot s o []) (snapshot s o xs) := by
  refine ⟨⟨rfl, rfl, rfl, .root, Journal.boundary_here _ _, Journal.boundary_here _ _,
    fun _ => rfl, good.initialized, good.readable, good.bytes, good.covered,
    (fun _ mem => by cases mem), ⟨rfl, rfl⟩⟩, ?_⟩
  induction v with
  | root => exact .nil _
  | @snoc xs q _ ok ih =>
    let u := snapshot s o xs
    have seen : s.needs q ⊆ o.names := by
      have r := deps (s.draft xs q) (by simp)
      rw [draft_request s ok] at r
      exact fun k mem => good.readable (r k mem).2.1
    refine (ih (deps.restrict (List.prefix_append _ _))).trans
      (.cons (.first u q ⟨rfl, rfl, rfl⟩ ok)
        (.cons (.stage _ q List.mem_cons_self (.inr clear) seen)
          (.cons (.write _ q List.mem_cons_self ⟨rfl, rfl, rfl⟩ (.inr ok)) ?_)))
    simp only [commit, List.erase_cons_head]
    exact .nil _

theorem Invariant.commit (i : Invariant s u) (staged : q ∈ u.staged) (opened : u.log.Open s)
    (again : Second s .protocol u q) (cut : Journal.WriteCut) :
    Invariant s (HistoryCrash.commit s u q cut) ∧
    u.log.disk <+: (HistoryCrash.commit s u q cut).log.disk := by
  have ok := again.resolve_left (by decide)
  obtain ⟨log, more, part⟩ := i.log.write opened ok cut
  exact ⟨⟨log, i.objects, (i.protectedLog.append (i.ready q staged) ok).restrict part,
    fun r mem => i.ready r (List.erase_subset mem)⟩, more⟩

theorem Step.preserve {out : Reply} (step : Step s .protocol u out v) (i : Invariant s u) :
    Invariant s v ∧ u.log.disk <+: v.log.disk := by
  cases step with
  | stop why c p hc hp =>
    exact ⟨⟨i.log, i.objects, i.protectedLog, fun r mem => i.ready r (hp mem)⟩, List.prefix_rfl⟩
  | objects o change =>
    obtain ⟨good, more⟩ := change.sound i.objects
    exact ⟨⟨i.log, good, i.protectedLog.keep good more,
      fun r mem => (i.ready r mem).keep good more⟩, List.prefix_rfl⟩
  | recover cut =>
    obtain ⟨log, more, same⟩ := i.log.recover cut
    refine ⟨⟨log, i.objects, ?_, i.ready⟩, more⟩
    exact i.protectedLog.restrict (same ▸ List.prefix_rfl)
  | power newName whole tail headMark head image keep mark saved visible =>
    obtain ⟨log, more, sub⟩ := i.log.power image newName whole tail headMark
    have good := Objects.power_good i.objects keep mark
    exact ⟨⟨log, good, (i.protectedLog.restrict sub).keep good saved,
      fun _ mem => by cases mem⟩, more⟩
  | answer => exact ⟨i, List.prefix_rfl⟩
  | first => exact ⟨⟨i.log, i.objects, i.protectedLog, i.ready⟩, List.prefix_rfl⟩
  | stage q first locked seen =>
    refine ⟨⟨i.log, i.objects, i.protectedLog, ?_⟩, List.prefix_rfl⟩
    intro r mem
    rcases List.mem_cons.mp mem with rfl | old
    · rcases locked with empty | clear
      · exact fun k h => by simp [empty] at h
      · exact Objects.ready_after_lock i.objects clear seen
    · exact i.ready r old
  | interrupt q staged opened again cut => exact i.commit staged opened again cut
  | write q staged opened again => exact i.commit staged opened again _

theorem Run.preserve (run : Run s .protocol u v) (i : Invariant s u) :
    Invariant s v ∧ u.log.disk <+: v.log.disk := by
  induction run with
  | nil => exact ⟨i, List.prefix_rfl⟩
  | cons step _ ih =>
    obtain ⟨next, first⟩ := step.preserve i
    obtain ⟨last, rest⟩ := ih next
    exact ⟨last, first.trans rest⟩

variable {start last : State}

theorem head_boundary (initial : Initial s start) (run : Run s .protocol start last) :
    Journal.BoundaryOf s last.log.disk last.log.head ∧
    Journal.BoundaryOf s last.log.disk last.log.saved := by
  have g := (run.preserve initial.invariant).1.log
  exact ⟨g.visibleHead, g.savedHead⟩

-- This additional cache guarantee refers to the *current* boundary even
-- when a recorded reply identifies an earlier action.
theorem head_at_reply (initial : Initial s start) (run : Run s .protocol start u)
    (step : Step s .protocol u (some (q, a)) v) :
    v.log.disk = v.log.live ∧ v.log.saved = some (s.point v.log.live) := by
  have g := (run.preserve initial.invariant).1.log
  cases step with
  | answer _ _ opened result done =>
    exact ⟨g.match_durable opened.matchesLog, g.head_at_open opened⟩
  | write _ staged opened again =>
    have h := g.written opened q
    exact ⟨h.2.1.symm, h.2.2⟩

theorem action_unique (initial : Initial s start) (run : Run s .protocol start last) :
    (actions last.log.live).Nodup ∧ (actions last.log.disk).Nodup := by
  have g := (run.preserve initial.invariant).1.log
  exact ⟨g.valid.unique s, g.validDisk.unique s⟩

theorem adoption_safe (initial : Initial s start) (run : Run s .protocol start last) :
    Objects.Protects s last.objects last.log.live :=
  (run.preserve initial.invariant).1.protectedLog

def Acknowledges (a : Answer) (n : Nat) (t : Tip) : Prop :=
  a = .written n t ∨ a = .recorded n t

theorem Step.receipt (step : Step s .protocol u (some (q, a)) v) (i : Invariant s u)
    (ack : Acknowledges a n t) :
    v.log.live = v.log.disk ∧
    ∃ f, findAction v.log.live q.action = some f ∧ f.req = q ∧ f.index = n ∧ f.tip = t := by
  cases step with
  | answer _ _ opened result done =>
    refine ⟨(i.log.match_durable opened.matchesLog).symm, (recorded_iff s).mp ?_⟩
    rcases ack with written | recorded
    · have impossible := result.trans written
      unfold Spec.settle at impossible
      split at impossible <;> split at impossible <;> cases impossible
    · exact result.trans recorded
  | write _ staged opened again =>
    have ok := again.resolve_left (by decide)
    have h := i.log.written opened q
    refine ⟨h.2.1, s.draft u.log.live q, ?_, draft_request s ok, ?_⟩
    · rw [show (commit s u q (.head .clear)).log.live = _ from h.2.1.trans h.1]
      exact appended_lookup s ok
    · simpa [Acknowledges, finish, Spec.draft, Spec.record] using ack

/-- The promised prefix comes from the replying writer's visible log.
The surviving directory binding may be a replacement inode. There is no
cache hypothesis on the final state. -/
structure Survives (s : Spec) (promised : Log) (q : Request) (n : Nat) (t : Tip)
    (last : State) : Prop where
  length : promised.length = n
  identity : ∃ pre f, promised = pre ++ [f] ∧ f.req = q ∧ f.index = n ∧ f.tip = t
  named : last.log.dir.isSome
  frames : promised <+: last.log.disk
  bytes : s.bytes promised <+: s.bytes last.log.disk
  dependencies : Objects.Protects s last.objects promised

theorem Survives.exact_prefix {promised : Log} (h : Survives s promised q n t last) :
    last.log.disk.take n = promised ∧ (s.point promised).tip = t := by
  refine ⟨?_, ?_⟩
  · rw [← h.length]
    exact (List.prefix_iff_eq_take.mp h.frames).symm
  · obtain ⟨pre, f, eq, _, _, tip⟩ := h.identity
    simp [Spec.point, eq, tip]

-- This applies to every earlier birth even when the reply is for a plain
-- action, or a retry is issued after the current tip has moved.
theorem Survives.birth_durable {promised : Log} (h : Survives s promised q n t last)
    {f : Frame} (mem : f ∈ promised) {archive : Object} (birth : f.req.event = .birth archive) :
    last.objects.Durable archive ∧ last.objects.Durable f.req.child ∧
      ∀ blob ∈ s.blobs f.req.child, last.objects.Durable blob := by
  have deps := h.dependencies f mem
  simpa [Objects.Ready, Spec.needs, birth] using deps

theorem acknowledgement_survival (initial : Initial s start) (before : Run s .protocol start u)
    (reply : Step s .protocol u (some (q, a)) v) (ack : Acknowledges a n t)
    (after : Run s .protocol v last) :
    Survives s (v.log.live.take n) q n t last := by
  have i := (before.preserve initial.invariant).1
  have atReply := (reply.preserve i).1
  obtain ⟨eq, f, found, req, idx, tip⟩ := reply.receipt i ack
  obtain ⟨pre, sub, pos, _⟩ := atReply.log.valid.locate s (List.mem_of_find?_eq_some found)
  have len : (pre ++ [f]).length = n := by simp [← pos, idx]
  have cut : v.log.live.take n = pre ++ [f] := by
    rw [← len]
    exact (List.prefix_iff_eq_take.mp sub).symm
  obtain ⟨endInv, more⟩ := after.preserve atReply
  rw [eq] at sub
  have keep := sub.trans more
  rw [cut]
  exact ⟨len, ⟨pre, f, rfl, req, idx, tip⟩, endInv.log.durableName, keep, bytes_prefix s keep,
    endInv.protectedLog.restrict (keep.trans endInv.log.sub)⟩

theorem retry_after (initial : Initial s start) (before : Run s .protocol start u)
    (reply : Step s .protocol u (some (q, a)) v) (ack : Acknowledges a n t)
    (after : Run s .protocol v last) :
    s.settle last.log.live q = .recorded n t ∧
    ∀ other, other.action = q.action → other ≠ q → s.settle last.log.live other = .conflict := by
  have i := (before.preserve initial.invariant).1
  obtain ⟨eq, f, found, rfl, rfl, rfl⟩ := reply.receipt i ack
  obtain ⟨endInv, more⟩ := after.preserve (reply.preserve i).1
  rw [← eq] at more
  have sub := more.trans endInv.log.sub
  refine ⟨exact_retry s found sub, ?_⟩
  intro other same different
  exact action_conflict s (same.symm ▸ found) sub (Ne.symm different)

-- Even after a final interruption there is a successful recovery followed
-- by the exact response, provided the next attempt runs without faults.
theorem recorded_on_reopen (initial : Initial s start) (before : Run s .protocol start u)
    (reply : Step s .protocol u (some (q, a)) v) (ack : Acknowledges a n t)
    (after : Run s .protocol v last) :
    ∃ reopened, Step s .protocol last none reopened ∧
      Step s .protocol reopened (some (q, .recorded n t)) reopened := by
  have g := (after.preserve (reply.preserve (before.preserve initial.invariant).1).1).1.log
  have same := (g.recover (.head .clear)).2.2
  refine ⟨_, .recover last (.head .clear), .answer _ _ _ (Journal.recovered_open s _) ?_ (by simp)⟩
  exact (congrArg (fun xs => s.settle xs q) same).trans (retry_after initial before reply ack after).1

end HistoryCrash
