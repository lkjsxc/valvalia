import HistoryObjects

namespace HistoryCrash

/-- The visible and durable bindings of log can name different inodes.
live and disk are their complete frames. torn abstracts unframed bytes
beyond live. A private, synced replacement is always installed whole. -/
structure Journal where
  name : Option Nat
  dir : Option Nat
  live : Log
  disk : Log
  torn : Bool
  head : Option Boundary
  saved : Option Boundary
  marked : Bool

namespace Journal

variable {s : Spec} {j : Journal} {xs ys : Log} {b : Option Boundary}

def BoundaryOf (s : Spec) (xs : Log) (b : Option Boundary) : Prop :=
  ∀ pt, b = some pt → ∃ pre, pre <+: xs ∧ s.point pre = pt

theorem BoundaryOf.extend (atDisk : BoundaryOf s xs b) (p : xs <+: ys) :
    BoundaryOf s ys b := by
  intro pt eq
  obtain ⟨pre, sub, point⟩ := atDisk pt eq
  exact ⟨pre, sub.trans p, point⟩

theorem boundary_here (s : Spec) (xs : Log) : BoundaryOf s xs (some (s.point xs)) :=
  fun _ eq => ⟨xs, List.prefix_rfl, Option.some.inj eq⟩

structure Good (s : Spec) (j : Journal) : Prop where
  named : j.name.isSome
  durableName : j.dir.isSome
  valid : Valid s j.live
  validDisk : Valid s j.disk
  sub : j.disk <+: j.live
  visibleHead : BoundaryOf s j.disk j.head
  savedHead : BoundaryOf s j.disk j.saved
  installed : j.head = some (s.point j.live) → j.dir = j.name
  unmarked : j.marked = false → j.saved = j.head

-- A writer tests only visible state. In particular it cannot inspect disk.
structure Open (s : Spec) (j : Journal) : Prop where
  matchesLog : j.head = some (s.point j.live)
  clear : j.marked = false
  trimmed : j.torn = false

theorem Good.match_durable (g : Good s j) (matchHead : j.head = some (s.point j.live)) :
    j.disk = j.live := by
  obtain ⟨pre, sub, eq⟩ := g.visibleHead _ matchHead
  have full := (sub.trans g.sub).eq_of_length (congrArg Boundary.index eq)
  rw [full] at sub
  exact g.sub.eq_of_length (Nat.le_antisymm g.sub.length_le sub.length_le)

theorem Good.head_at_open (g : Good s j) (opened : Open s j) :
    j.saved = some (s.point j.live) := (g.unmarked opened.clear).trans opened.matchesLog

-- Private-stage writes (including short writes), failed stage syncs and death
-- before marking have the same public image. After rename, a failed root
-- sync can leave the visible name clean and the durable one unchanged.
inductive HeadCut where
  | stage
  | mark
  | rename
  | sync
  | clear

def publish (j : Journal) (s : Spec) (cut : HeadCut) : Journal :=
  let marked := { j with marked := true }
  let renamed := { marked with head := some (s.point j.live) }
  let saved := { renamed with saved := renamed.head }
  match cut with
  | .stage => j
  | .mark => marked
  | .rename => renamed
  | .sync => saved
  | .clear => { saved with marked := false }

theorem publish_live (cut : HeadCut) : (j.publish s cut).live = j.live := by
  cases cut <;> rfl

theorem publish_disk (cut : HeadCut) : (j.publish s cut).disk = j.disk := by
  cases cut <;> rfl

theorem Good.publish (g : Good s j) (bytes : j.disk = j.live) (name : j.dir = j.name)
    (cut : HeadCut) : Good s (j.publish s cut) := by
  have head : BoundaryOf s j.disk (some (s.point j.live)) := by
    rw [bytes]
    exact boundary_here _ _
  cases cut with
  | stage => exact g
  | mark => exact { g with unmarked := by simp [Journal.publish] }
  | rename =>
    exact ⟨g.named, g.durableName, g.valid, g.validDisk, g.sub, head, g.savedHead,
      fun _ => name, by simp [Journal.publish]⟩
  | sync | clear =>
    exact ⟨g.named, g.durableName, g.valid, g.validDisk, g.sub, head, head,
      fun _ => name, fun _ => rfl⟩

-- Successful root sync of a freshly renamed, fully synced .log-next.
-- The old name can survive until this step. File sync alone cannot do this.
def syncName (j : Journal) : Journal := { j with disk := j.live, dir := j.name }

theorem Good.syncName (g : Good s j) : Good s j.syncName :=
  ⟨g.named, g.named, g.valid, g.valid, List.prefix_rfl, g.visibleHead.extend g.sub,
    g.savedHead.extend g.sub, fun _ => rfl, g.unmarked⟩

def replace (j : Journal) (s : Spec) (policy : Policy) : Journal :=
  if policy = .truncateLive then
    { j with live := j.live.take ((j.head.map Boundary.index).getD 0), torn := false }
  else
    let fresh := 1 + max (j.name.getD 0) (j.dir.getD 0)
    { j with live := s.copy j.live, name := some fresh, torn := false }

inductive RecoveryCut where
  | install
  | head (cut : HeadCut)

def recover (j : Journal) (s : Spec) (policy : Policy) (cut : RecoveryCut) : Journal :=
  if j.head = some (s.point j.live) then
    let trimmed := { j with torn := false }
    match cut with
    | .install => trimmed
    | .head c => if j.marked then trimmed.publish s c else trimmed
  else
    let installed := j.replace s policy
    match cut with
    | .install => installed
    | .head c => installed.syncName.publish s c

theorem Good.recover (g : Good s j) (cut : RecoveryCut) :
    let k := j.recover s .protocol cut
    Good s k ∧ j.disk <+: k.disk ∧ k.live = j.live := by
  unfold Journal.recover
  split
  next matchHead =>
    let trim := { j with torn := false }
    have trimOk : Good s trim := { g with }
    cases cut with
    | install => exact ⟨trimOk, List.prefix_rfl, rfl⟩
    | head c =>
      dsimp only
      by_cases m : j.marked = true
      · rw [if_pos m, publish_disk, publish_live]
        exact ⟨trimOk.publish (g.match_durable matchHead) (g.installed matchHead) c,
          List.prefix_rfl, rfl⟩
      · rw [if_neg m]
        exact ⟨trimOk, List.prefix_rfl, rfl⟩
  next behind =>
    let k := j.replace s .protocol
    have same : k.live = j.live := by simp [k, replace, recovery_copy s g.valid]
    have installed : Good s k := by
      refine ⟨by simp [k, replace], g.durableName, same.symm ▸ g.valid, g.validDisk, ?_,
        g.visibleHead, g.savedHead, ?_, g.unmarked⟩
      · rw [same]
        exact g.sub
      · rw [same]
        exact fun eq => (behind eq).elim
    cases cut with
    | install => exact ⟨installed, List.prefix_rfl, same⟩
    | head c =>
      refine ⟨installed.syncName.publish rfl rfl c, ?_, ?_⟩
      · rw [publish_disk]
        exact installed.sub
      · rw [publish_live]
        exact same

theorem recovered_open (s : Spec) (j : Journal) :
    Open s (j.recover s .protocol (.head .clear)) := by
  unfold recover
  split
  next eq =>
    by_cases m : j.marked = true
    · simp only [if_pos m]
      exact ⟨rfl, rfl, rfl⟩
    · simp only [if_neg m]
      exact ⟨eq, Bool.eq_false_iff.mpr m, rfl⟩
  next => exact ⟨rfl, rfl, rfl⟩

inductive WriteCut where
  | short
  | full
  | head (cut : HeadCut)

def full (j : Journal) (s : Spec) (q : Request) : Journal :=
  { j with live := j.live ++ [s.draft j.live q] }

-- Sync of a fresh append updates the durable binding only on the named
-- inode. There is no operation that flushes another writer's failed sync.
def syncFile (j : Journal) : Journal :=
  if j.dir = j.name then { j with disk := j.live } else j

def write (j : Journal) (s : Spec) (q : Request) (cut : WriteCut) : Journal :=
  match cut with
  | .short => { j with torn := true }
  | .full => j.full s q
  | .head c => (j.full s q).syncFile.publish s c

variable {q : Request}

theorem Good.write (g : Good s j) (opened : Open s j) (ok : s.settle j.live q = .eligible)
    (cut : WriteCut) :
    let k := j.write s q cut
    Good s k ∧ j.disk <+: k.disk ∧ k.live <+: j.live ++ [s.draft j.live q] := by
  have name := g.installed opened.matchesLog
  have fullOk : Good s (j.full s q) :=
    ⟨g.named, g.durableName, .snoc g.valid ok, g.validDisk, g.sub.trans (List.prefix_append _ _),
      g.visibleHead, g.savedHead, fun _ => name, g.unmarked⟩
  cases cut with
  | short => exact ⟨{ g with }, List.prefix_rfl, List.prefix_append _ _⟩
  | full => exact ⟨fullOk, List.prefix_rfl, List.prefix_rfl⟩
  | head c =>
    have synced : (j.full s q).syncFile = (j.full s q).syncName := by
      simp [syncFile, Journal.syncName, full, name]
    simp only [Journal.write, synced, publish_live, publish_disk]
    exact ⟨fullOk.syncName.publish rfl rfl c, fullOk.sub, List.prefix_rfl⟩

theorem Good.written (g : Good s j) (opened : Open s j) (q : Request) :
    let k := j.write s q (.head .clear)
    k.disk = j.live ++ [s.draft j.live q] ∧ k.live = k.disk ∧ k.saved = some (s.point k.live) := by
  have name := g.installed opened.matchesLog
  simp [Journal.write, Journal.publish, syncFile, full, name]

-- Power can retain either head binding, forget the cache entirely, or
-- expose a reverted cache. The last case is constrained by the *old*
-- durable log, before making the independent log survival choices.
inductive HeadImage (s : Spec) (j : Journal) : Option Boundary → Prop where
  | visible : HeadImage s j j.head
  | saved : HeadImage s j j.saved
  | absent : HeadImage s j none
  | reverted (pre : Log) (p : pre <+: j.disk) : HeadImage s j (some (s.point pre))

theorem HeadImage.boundary (image : HeadImage s j b) (g : Good s j) :
    BoundaryOf s j.disk b := by
  cases image with
  | visible => exact g.visibleHead
  | saved => exact g.savedHead
  | absent => exact fun _ eq => by cases eq
  | reverted pre p => exact (boundary_here s pre).extend p

-- If a renamed, synced inode survives by name, all its bytes survive.
-- On the old inode the unsynced append can survive whole, be absent, or
-- leave only a torn suffix. Even a torn trim cannot harm complete frames.
def power (j : Journal) (newName whole tail mark : Bool) (head : Option Boundary) : Journal :=
  let inode := if newName then j.name else j.dir
  let log := if whole || (newName && j.name != j.dir) then j.live else j.disk
  ⟨inode, inode, log, log, tail, head, head, mark⟩

theorem Good.power (g : Good s j) (image : HeadImage s j b)
    (newName whole tail mark : Bool) :
    let k := j.power newName whole tail mark b
    Good s k ∧ j.disk <+: k.disk ∧ k.live <+: j.live := by
  have named : (if newName then j.name else j.dir).isSome := by
    split
    · exact g.named
    · exact g.durableName
  have head := image.boundary g
  unfold Journal.power
  dsimp only
  generalize (if newName = true then j.name else j.dir) = inode at named ⊢
  split
  · have liveHead := head.extend g.sub
    exact ⟨⟨named, named, g.valid, g.valid, List.prefix_rfl, liveHead, liveHead,
      fun _ => rfl, fun _ => rfl⟩, g.sub, List.prefix_rfl⟩
  · exact ⟨⟨named, named, g.validDisk, g.validDisk, List.prefix_rfl, head, head,
      fun _ => rfl, fun _ => rfl⟩, List.prefix_rfl, g.sub⟩

end Journal
end HistoryCrash
