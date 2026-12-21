import HistoryCrash

/-! Small kernel-checked traces through the same steps as the general proof. -/
namespace HistoryCrash.Controls

def archive : Object := [10]
def child : Object := [20]
def blob : Object := [30]
def allObjects := [archive, child, blob]

def spec : Spec where
  root := [0]
  rootTip := 0
  rootRef := [40]
  encode n q := ([n.toUInt8, q.prev.toUInt8, q.action.toUInt8] ++ q.child, 10 * n + q.action)
  blobs _ := [blob]

def birth : Request := ⟨1, 0, child, .birth archive⟩

def start (keys : List Object) : State :=
  snapshot spec ⟨true, keys, keys, keys, none⟩ []

theorem initialized (keys : List Object) : Initial spec (start keys) :=
  (Valid.replay (s := spec) .root (o := ⟨true, keys, keys, keys, none⟩)
    ⟨rfl, fun _ h => h, fun _ h => h, fun _ h => .inl h⟩ rfl (fun _ mem => by cases mem)).1

def approve (u : State) : State := { u with staged := birth :: u.staged }

theorem approve_steps (policy : Policy) (u : State) (openLog : u.log.Open spec)
    (eligible : spec.settle u.log.live birth = .eligible) (clear : u.objects.mark = none)
    (seen : spec.needs birth ⊆ u.objects.names) :
    Run spec policy u (approve u) := by
  refine .cons (.first u birth openLog eligible)
    (.cons (.stage _ birth List.mem_cons_self (.inr clear) seen) ?_)
  simp only [List.erase_cons_head]
  exact .nil _

def written (u : State) := commit spec u birth (.head .clear)

def powerLoss (u : State) : State :=
  ⟨u.log.power false true false false none, u.objects.power u.objects.disk none, [], []⟩

theorem drop_unsynced (policy : Policy) (u : State) (seen : u.objects.disk ⊆ u.objects.names) :
    Step spec policy u none (powerLoss u) :=
  .power u false true false false none .absent u.objects.disk none (fun _ h => h) seen

-- Adopt a complete frame after a failed sync and an interrupted copy.
-- Append a second frame, lose the head and retry the first action. The
-- answer is for record 1 even though the rebuilt head covers record 2.
theorem adopt_then_retry :
    ∃ adopted lost reopened,
      Run spec .protocol (start allObjects) adopted ∧
      Step spec .protocol adopted (some (birth, .recorded 1 11)) adopted ∧
      Run spec .protocol adopted lost ∧ lost.log.saved = none ∧
      Survives spec (adopted.log.live.take 1) birth 1 11 lost ∧
      Step spec .protocol lost none reopened ∧
      Step spec .protocol reopened (some (birth, .recorded 1 11)) reopened ∧
      reopened.log.saved = some (spec.point reopened.log.disk) ∧
      (spec.point reopened.log.disk).index = 2 := by
  let u := start allObjects
  let v := approve u
  let pending := commit spec v birth .full
  let installed := { pending with log := pending.log.recover spec .protocol .install }
  let adopted := { installed with log := installed.log.recover spec .protocol (.head .clear) }
  have before : Run spec .protocol u adopted := by
    refine (approve_steps _ u ⟨rfl, rfl, rfl⟩ rfl rfl (by decide)).trans ?_
    exact .cons (.interrupt v birth (by decide) ⟨rfl, rfl, rfl⟩ (.inr rfl) .full)
      (.cons (.stop pending .syncFailed [] [] (by decide) (by decide))
        (.cons (.recover pending .install)
          (.cons (.stop installed .killed [] [] (by decide) (by decide))
            (.cons (.recover installed (.head .clear)) (.nil _)))))
  have reply : Step spec .protocol adopted (some (birth, .recorded 1 11)) adopted :=
    .answer _ _ _ ⟨rfl, rfl, rfl⟩ rfl (by decide)
  let other : Request := ⟨2, 11, child, .plain [1]⟩
  let ready := { adopted with staged := [other] }
  let second := commit spec ready other (.head .clear)
  let lost := powerLoss second
  have later : Run spec .protocol adopted lost :=
    .cons (.first adopted other ⟨rfl, rfl, rfl⟩ rfl)
      (.cons (.stage _ other List.mem_cons_self (.inl rfl) (by decide))
        (.cons (.write ready other (by decide) ⟨rfl, rfl, rfl⟩ (.inr rfl))
          (.cons (drop_unsynced _ second (by decide)) (.nil _))))
  refine ⟨adopted, lost, _, before, reply, later, rfl,
    acknowledgement_survival (initialized _) before reply (.inr rfl) later,
    .recover lost (.head .clear), ?_, rfl, rfl⟩
  exact .answer _ _ _ ⟨rfl, rfl, rfl⟩ rfl (by decide)

-- A genuine publication and continuation that refute the main theorem
-- with just one protocol choice changed.
def Broken (p : Policy) : Prop :=
  ∃ first before after last n t, Initial spec first ∧ Run spec p first before ∧
    Step spec p before (some (birth, .written n t)) after ∧ Run spec p after last ∧
    ¬Survives spec (after.log.live.take n) birth n t last

theorem truncate_loses_prefix : Broken .truncateLive := by
  let u := start allObjects
  let v := approve u
  let ack := written v
  let noHead := powerLoss ack
  let cut := { noHead with log := noHead.log.recover spec .truncateLive .install }
  refine ⟨u, v, ack, powerLoss cut, 1, 11, initialized _,
    approve_steps _ u ⟨rfl, rfl, rfl⟩ rfl rfl (by decide),
    .write v birth (by decide) ⟨rfl, rfl, rfl⟩ (.inr rfl),
    .cons (drop_unsynced _ ack (by decide))
      (.cons (.recover noHead .install) (.cons (drop_unsynced _ cut (by decide)) (.nil _))), ?_⟩
  intro h
  exact Nat.not_succ_le_zero 0 h.frames.length_le

-- A failed blob directory sync leaves clean readable bytes. Without a
-- pending mark the next writer can reuse its archive over the lost blob.
theorem missing_mark_loses_blob : Broken .noObjectMark := by
  let u := start [archive, child]
  let bad := { u with objects := u.objects.publish .noObjectMark blob .renamed }
  let v := approve bad
  let ack := written v
  refine ⟨u, v, ack, powerLoss ack, 1, 11, initialized _,
    .cons (.objects u _ (.put _ blob .renamed (.inl rfl)))
      (.cons (.stop bad .syncFailed [] [] (by decide) (by decide))
        (approve_steps _ bad ⟨rfl, rfl, rfl⟩ rfl rfl (by decide))),
    .write v birth (by decide) ⟨rfl, rfl, rfl⟩ (.inr rfl),
    .cons (drop_unsynced _ ack (by decide)) (.nil _), ?_⟩
  intro h
  have need := h.dependencies (spec.draft [] birth) (by decide) blob (by decide)
  exact (by decide : blob ∉ (powerLoss ack).objects.disk) need.2.1

theorem skipped_sync_loses_archive : Broken .noObjectSync := by
  let u := start [child, blob]
  let bad := { u with objects := u.objects.publish .noObjectSync archive .cleared }
  let v := approve bad
  let ack := written v
  refine ⟨u, v, ack, powerLoss ack, 1, 11, initialized _,
    .cons (.objects u _ (.put _ archive .cleared (.inl rfl)))
      (approve_steps _ bad ⟨rfl, rfl, rfl⟩ rfl rfl (by decide)),
    .write v birth (by decide) ⟨rfl, rfl, rfl⟩ (.inr rfl),
    .cons (drop_unsynced _ ack (by decide)) (.nil _), ?_⟩
  intro h
  have need := h.dependencies (spec.draft [] birth) (by decide) archive (by decide)
  exact (by decide : archive ∉ (powerLoss ack).objects.disk) need.2.1

-- Both writers passed the first check. The second append links to the
-- winner's tip (11), not the requested tip (0). Its written 2 21 has no
-- matching tuple at record 2, even though the bytes themselves survive.
theorem skipped_settlement_breaks_identity : Broken .noSecond := by
  let u := start allObjects
  let a := approve u
  let b := approve a
  let winner := written b
  let loser := written winner
  have both : Run spec .noSecond u b :=
    (approve_steps _ u ⟨rfl, rfl, rfl⟩ rfl rfl (by decide)).trans
      (approve_steps _ a ⟨rfl, rfl, rfl⟩ rfl rfl (by decide))
  have race : Run spec .noSecond u winner := by
    have win : Step spec .noSecond b (some (birth, .written 1 11)) winner :=
      .write b birth (by decide) ⟨rfl, rfl, rfl⟩ (.inr rfl)
    exact both.trans (.cons win (.nil _))
  refine ⟨u, winner, loser, powerLoss loser, 2, 21, initialized _, race,
    .write winner birth (by decide) ⟨rfl, rfl, rfl⟩ (.inl rfl),
    .cons (drop_unsynced _ loser (by decide)) (.nil _), ?_⟩
  intro h
  obtain ⟨pre, f, eq, req, _, _⟩ := h.identity
  have last : (loser.log.live.take 2).getLast?.map Frame.req = some birth := by
    simp [eq, req]
  exact (by decide : (loser.log.live.take 2).getLast?.map Frame.req ≠ some birth) last

end HistoryCrash.Controls
