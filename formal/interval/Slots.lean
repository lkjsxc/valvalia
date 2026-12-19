import Interval

/- Live-slot rows of a single-definition u64 body and their value projection.
   `exec` gives the rows a slot semantics in which consumption clears a slot:
   reading a cleared or never-written slot, writing a live slot, or ending
   without a return is a fault. `decode` is the value-free liveness checker
   that produces the `Rhs` list checked by `accept`. -/
namespace Interval

/-- One IR row after the local table. Destinations come first except in
    `assign`, whose source precedes its destination as in the IR text. -/
inductive Row where
  | int (d n : Nat)
  | copy (d a : Nat)
  | move (d a : Nat)
  | assign (a d : Nat)
  | bin (d : Nat) (op : Op) (a b : Nat)
  | drop (a : Nat)
  | ret (a : Nat)

/-- Slots read by a row, in order. -/
def Row.uses : Row → Nat → Bool
  | .copy _ a, i | .move _ a, i | .assign a _, i | .drop a, i | .ret a, i => i == a
  | .bin _ _ a b, i => i == a || i == b
  | .int _ _, _ => false

/-- Slots a row consumes. Only a copy reads without consuming. -/
def Row.consumes : Row → Nat → Bool
  | .copy _ _, _ => false
  | r, i => r.uses i

def upd {α : Type} (f : Nat → α) (i : Nat) (x : α) : Nat → α :=
  fun j => if j = i then x else f j

abbrev Slots := Nat → Option Nat

inductive Out where
  | value (v : Nat)
  | trap
  | fault

def Op.apply : Op → Nat → Nat → Option Nat
  | .add, x, y => if x + y ≤ limit then some (x + y) else none
  | .sub, x, y => if y ≤ x then some (x - y) else none
  | .mul, x, y => if x * y ≤ limit then some (x * y) else none

def put (t : Slots) (d v : Nat) (k : Slots → Out) : Out :=
  match t d with
  | none => k (upd t d (some v))
  | some _ => .fault

def exec (t : Slots) : List Row → Out
  | [] => .fault
  | .ret a :: _ => match t a with
    | some v => .value v
    | none => .fault
  | .drop a :: rs => match t a with
    | some _ => exec (upd t a none) rs
    | none => .fault
  | .int d n :: rs => if n ≤ limit then put t d n (exec · rs) else .trap
  | .copy d a :: rs => match t a with
    | some v => put t d v (exec · rs)
    | none => .fault
  | .move d a :: rs | .assign a d :: rs => match t a with
    | some v => put (upd t a none) d v (exec · rs)
    | none => .fault
  | .bin d op a b :: rs => match t a with
    | none => .fault
    | some x => match upd t a none b with
      | none => .fault
      | some y => match op.apply x y with
        | none => .trap
        | some v => put (upd (upd t a none) b none) d v (exec · rs)

/-- One non-return row of the liveness checker. Every definition initializes
    the next fresh slot; operands must be live and are consumed in order. -/
def step (live : Nat → Bool) (next : Nat) : Row → Option ((Nat → Bool) × Nat × Option Rhs)
  | .int d n => if d = next then some (upd live d true, next + 1, some (.lit n)) else none
  | .copy d a =>
    if live a ∧ d = next then some (upd live d true, next + 1, some (.read a)) else none
  | .move d a | .assign a d =>
    if live a ∧ d = next then some (upd (upd live a false) d true, next + 1, some (.read a))
    else none
  | .bin d op a b =>
    if live a ∧ upd live a false b ∧ d = next then
      some (upd (upd (upd live a false) b false) d true, next + 1, some (.bin op a b))
    else none
  | .drop a => if live a then some (upd live a false, next, none) else none
  | .ret _ => none

/-- A return must be the last row, consume the only live slot and follow
    exactly `declared` definitions and parameters. -/
def clean (live : Nat → Bool) (next a : Nat) : Bool :=
  live a && (List.range next).all fun i => !live i || i == a

def finish (declared : Nat) (live : Nat → Bool) (next : Nat) : Row → List Row → Option (List Rhs × Nat)
  | .ret a, [] => if clean live next a ∧ next = declared then some ([], a) else none
  | _, _ => none

def decode (declared : Nat) (live : Nat → Bool) (next : Nat) : List Row → Option (List Rhs × Nat)
  | [] => none
  | r :: rs => match step live next r with
    | some (l, n, e) => (decode declared l n rs).map fun p => (e.toList ++ p.1, p.2)
    | none => finish declared live next r rs

def params (arity : Nat) : Nat → Bool := fun i => decide (i < arity)

def acceptRows (arity declared : Nat) (rows : List Row) (bounds : List Span) : Bool :=
  match decode declared (params arity) arity rows with
  | some (code, result) => accept arity result code bounds
  | none => false

def lift : Option Nat → Out
  | some v => .value v
  | none => .trap

/-- Slot contents agree with the projected store on live slots; dead slots are empty. -/
def Agree (t : Slots) (s : Store) (live : Nat → Bool) : Prop :=
  ∀ i, t i = if live i then some (s i) else none

def Below (live : Nat → Bool) (next : Nat) : Prop := ∀ i, live i = true → i < next

theorem agree_read {t s live a} (h : Agree t s live) (ha : live a = true) :
    t a = some (s a) := by
  rw [h a, if_pos ha]

theorem agree_kill {t s live} (h : Agree t s live) (a : Nat) :
    Agree (upd t a none) s (upd live a false) := by
  intro i; unfold upd; by_cases e : i = a <;> simp [e, h i]

theorem agree_def {t s live d} (h : Agree t s live) (v : Nat) :
    Agree (upd t d (some v)) (fun i => if i = d then v else s i) (upd live d true) := by
  intro i; unfold upd; by_cases e : i = d <;> simp [e, h i]

theorem below_kill {live next} (h : Below live next) (a : Nat) :
    Below (upd live a false) next := by
  intro i hi; unfold upd at hi; by_cases e : i = a <;> simp [e] at hi; exact h i hi

theorem below_def {live next} (h : Below live next) :
    Below (upd live next true) (next + 1) := by
  intro i hi; unfold upd at hi
  by_cases e : i = next
  · omega
  · simp [e] at hi; have := h i hi; omega

theorem fresh {t s live next} (h : Agree t s live) (b : Below live next) : t next = none := by
  rw [h next]
  cases e : live next
  · rfl
  · exact absurd (b next e) (Nat.lt_irrefl _)

theorem eval_bin (s : Store) (op : Op) (a b : Nat) :
    eval s (.bin op a b) = op.apply (s a) (s b) := by
  cases op <;> rfl

theorem run_cons (result pc : Nat) (s : Store) (e : Rhs) (es : List Rhs) :
    run result pc s (e :: es) = match eval s e with
      | some v => run result (pc + 1) (fun i => if i = pc then v else s i) es
      | none => none := by
  simp only [run, Option.bind_eq_bind]
  cases eval s e <;> rfl

/-- Projection lemma for one fresh definition. -/
theorem put_project {t s live next rs code result}
    (h : Agree t s live) (b : Below live next)
    (ih : ∀ {t' : Slots} {s' : Store}, Agree t' s' (upd live next true) →
      exec t' rs = lift (run result (next + 1) s' code))
    (v : Nat) :
    put t next v (exec · rs) =
      lift (run result (next + 1) (fun i => if i = next then v else s i) code) := by
  simp only [put, fresh h b]
  exact ih (agree_def h v)

/-- Every row list accepted by the liveness checker executes in the slot
    semantics exactly as its value projection: no fault, a trap exactly where
    the projection traps, and otherwise the same result value. -/
theorem exec_project {declared : Nat} {rows : List Row} :
    ∀ {live : Nat → Bool} {next : Nat} {t : Slots} {s : Store} {code : List Rhs} {result : Nat},
    decode declared live next rows = some (code, result) →
    Agree t s live → Below live next →
    exec t rows = lift (run result next s code) := by
  induction rows with
  | nil => intro _ _ _ _ _ _ h; simp [decode] at h
  | cons r rs ih =>
    intro live next t s code result h ag bl
    rw [decode] at h
    split at h
    · rename_i l n e hs
      simp only [Option.map_eq_some', Prod.mk.injEq] at h
      obtain ⟨⟨c, x⟩, hd, rfl, rfl⟩ := h
      cases r with
      | int d k =>
        simp only [step] at hs
        split at hs
        · rename_i hdn; subst hdn
          simp only [Option.some.injEq, Prod.mk.injEq] at hs
          obtain ⟨rfl, rfl, rfl⟩ := hs
          simp only [exec, Option.toList, List.singleton_append, run_cons, eval]
          split
          · dsimp only
            exact put_project ag bl
              (fun ag' => ih hd ag' (below_def bl)) k
          · rfl
        · simp at hs
      | copy d a =>
        simp only [step] at hs
        split at hs
        · rename_i hc; obtain ⟨ha, hdn⟩ := hc; subst hdn
          simp only [Option.some.injEq, Prod.mk.injEq] at hs
          obtain ⟨rfl, rfl, rfl⟩ := hs
          simp only [exec, agree_read ag ha, Option.toList, List.singleton_append, run_cons, eval]
          exact put_project ag bl
            (fun ag' => ih hd ag' (below_def bl)) (s a)
        · simp at hs
      | move d a =>
        simp only [step] at hs
        split at hs
        · rename_i hc; obtain ⟨ha, hdn⟩ := hc; subst hdn
          simp only [Option.some.injEq, Prod.mk.injEq] at hs
          obtain ⟨rfl, rfl, rfl⟩ := hs
          simp only [exec, agree_read ag ha, Option.toList, List.singleton_append, run_cons, eval]
          exact put_project (agree_kill ag a) (below_kill bl a)
            (fun ag' => ih hd ag' (below_def (below_kill bl a))) (s a)
        · simp at hs
      | assign a d =>
        simp only [step] at hs
        split at hs
        · rename_i hc; obtain ⟨ha, hdn⟩ := hc; subst hdn
          simp only [Option.some.injEq, Prod.mk.injEq] at hs
          obtain ⟨rfl, rfl, rfl⟩ := hs
          simp only [exec, agree_read ag ha, Option.toList, List.singleton_append, run_cons, eval]
          exact put_project (agree_kill ag a) (below_kill bl a)
            (fun ag' => ih hd ag' (below_def (below_kill bl a))) (s a)
        · simp at hs
      | bin d op a b =>
        simp only [step] at hs
        split at hs
        · rename_i hc; obtain ⟨ha, hb, hdn⟩ := hc; subst hdn
          simp only [Option.some.injEq, Prod.mk.injEq] at hs
          obtain ⟨rfl, rfl, rfl⟩ := hs
          have ag1 := agree_kill ag a
          have bl1 := below_kill bl a
          simp only [exec, agree_read ag ha, agree_read ag1 hb, Option.toList,
            List.singleton_append, run_cons, eval_bin]
          cases hv : op.apply (s a) (s b) with
          | none => rfl
          | some v =>
            exact put_project (agree_kill ag1 b) (below_kill bl1 b)
              (fun ag' => ih hd ag' (below_def (below_kill bl1 b))) v
        · simp at hs
      | drop a =>
        simp only [step] at hs
        split at hs
        · rename_i ha
          simp only [Option.some.injEq, Prod.mk.injEq] at hs
          obtain ⟨rfl, rfl, rfl⟩ := hs
          simp only [exec, agree_read ag ha, Option.toList, List.nil_append]
          exact ih hd (agree_kill ag a) (below_kill bl a)
        · simp at hs
      | ret a => simp [step] at hs
    · cases r with
      | ret a =>
        cases rs with
        | cons _ _ => simp [finish] at h
        | nil =>
          simp only [finish] at h
          split at h
          · rename_i hc
            simp only [Option.some.injEq, Prod.mk.injEq] at h
            obtain ⟨rfl, rfl⟩ := h
            have ha : live a = true := by simp [clean] at hc; exact hc.1.1
            simp [exec, agree_read ag ha, run, lift]
          · simp at h
      | _ => simp [finish] at h

/-- Combined with `sound`: accepted rows and bounds make the slot execution
    return a value inside the result interval for every initial store in the
    parameter intervals. -/
theorem acceptRows_sound {arity declared : Nat} {rows : List Row} {bounds : List Span}
    {s : Store} (h : Fits s (fun i => bounds[i]?.getD (1, 0)) arity)
    (ok : acceptRows arity declared rows bounds = true) :
    ∃ code result v, decode declared (params arity) arity rows = some (code, result) ∧
      exec (fun i => if i < arity then some (s i) else none) rows = .value v ∧
      InBox v (bounds[result]?.getD (1, 0)) := by
  unfold acceptRows at ok
  split at ok
  · rename_i code result hd
    obtain ⟨v, hv, inside⟩ := accept_sound h ok
    refine ⟨code, result, v, hd, ?_, inside⟩
    have ag : Agree (fun i => if i < arity then some (s i) else none) s (params arity) := by
      intro i; by_cases e : i < arity <;> simp [params, e]
    have bl : Below (params arity) arity := by intro i hi; simpa [params] using hi
    rw [exec_project hd ag bl, hv]; rfl
  · simp at ok

/-! ## Refusal of a second use after consumption -/

def Dead (live : Nat → Bool) (next a : Nat) : Prop := live a = false ∧ a < next

theorem step_below {live next r l n e} (b : Below live next)
    (hs : step live next r = some (l, n, e)) : Below l n ∧ next ≤ n := by
  cases r with
  | int _ _ =>
    simp only [step] at hs; split at hs
    · rename_i hc; subst hc; simp only [Option.some.injEq, Prod.mk.injEq] at hs
      obtain ⟨rfl, rfl, rfl⟩ := hs; exact ⟨below_def b, by omega⟩
    · simp at hs
  | copy _ _ =>
    simp only [step] at hs; split at hs
    · rename_i hc; obtain ⟨_, rfl⟩ := hc; simp only [Option.some.injEq, Prod.mk.injEq] at hs
      obtain ⟨rfl, rfl, rfl⟩ := hs; exact ⟨below_def b, by omega⟩
    · simp at hs
  | move _ _ | assign _ _ =>
    simp only [step] at hs; split at hs
    · rename_i hc; obtain ⟨_, rfl⟩ := hc; simp only [Option.some.injEq, Prod.mk.injEq] at hs
      obtain ⟨rfl, rfl, rfl⟩ := hs; exact ⟨below_def (below_kill b _), by omega⟩
    · simp at hs
  | bin _ _ _ _ =>
    simp only [step] at hs; split at hs
    · rename_i hc; obtain ⟨_, _, rfl⟩ := hc; simp only [Option.some.injEq, Prod.mk.injEq] at hs
      obtain ⟨rfl, rfl, rfl⟩ := hs; exact ⟨below_def (below_kill (below_kill b _) _), by omega⟩
    · simp at hs
  | drop _ =>
    simp only [step] at hs; split at hs
    · simp only [Option.some.injEq, Prod.mk.injEq] at hs
      obtain ⟨rfl, rfl, rfl⟩ := hs; exact ⟨below_kill b _, by omega⟩
    · simp at hs
  | ret _ => simp [step] at hs

theorem upd_ne {α : Type} (f : Nat → α) {i j : Nat} (x : α) (h : j ≠ i) : upd f i x j = f j := by
  simp [upd, h]

theorem upd_eq {α : Type} (f : Nat → α) (i : Nat) (x : α) : upd f i x i = x := by
  simp [upd]

/-- A dead slot below `next` stays dead: no later definition can revive it. -/
theorem step_dead {live next r l n e a} (d : Dead live next a)
    (hs : step live next r = some (l, n, e)) : Dead l n a := by
  obtain ⟨da, an⟩ := d
  have ne : a ≠ next := by omega
  cases r with
  | int _ _ =>
    simp only [step] at hs; split at hs
    · rename_i hc; subst hc; simp only [Option.some.injEq, Prod.mk.injEq] at hs
      obtain ⟨rfl, rfl, rfl⟩ := hs; exact ⟨by rw [upd_ne _ _ ne, da], by omega⟩
    · simp at hs
  | copy _ _ =>
    simp only [step] at hs; split at hs
    · rename_i hc; obtain ⟨_, rfl⟩ := hc; simp only [Option.some.injEq, Prod.mk.injEq] at hs
      obtain ⟨rfl, rfl, rfl⟩ := hs; exact ⟨by rw [upd_ne _ _ ne, da], by omega⟩
    · simp at hs
  | move _ b | assign b _ =>
    simp only [step] at hs; split at hs
    · rename_i hc; obtain ⟨_, rfl⟩ := hc; simp only [Option.some.injEq, Prod.mk.injEq] at hs
      obtain ⟨rfl, rfl, rfl⟩ := hs
      refine ⟨?_, by omega⟩
      rw [upd_ne _ _ ne]; unfold upd; split <;> simp [da]
    · simp at hs
  | bin _ _ b c =>
    simp only [step] at hs; split at hs
    · rename_i hc; obtain ⟨_, _, rfl⟩ := hc; simp only [Option.some.injEq, Prod.mk.injEq] at hs
      obtain ⟨rfl, rfl, rfl⟩ := hs
      refine ⟨?_, by omega⟩
      rw [upd_ne _ _ ne]; unfold upd; split <;> (try split) <;> simp [da]
    · simp at hs
  | drop b =>
    simp only [step] at hs; split at hs
    · simp only [Option.some.injEq, Prod.mk.injEq] at hs
      obtain ⟨rfl, rfl, rfl⟩ := hs
      refine ⟨?_, an⟩
      unfold upd; split <;> simp [da]
    · simp at hs
  | ret _ => simp [step] at hs

/-- A consuming row leaves its consumed slot dead. -/
theorem step_consume {live next r l n e a} (b : Below live next) (c : r.consumes a = true)
    (hs : step live next r = some (l, n, e)) : Dead l n a := by
  cases r with
  | int _ _ => simp [Row.consumes, Row.uses] at c
  | copy _ _ => simp [Row.consumes] at c
  | move _ x | assign x _ =>
    simp [Row.consumes, Row.uses] at c; subst c
    simp only [step] at hs; split at hs
    · rename_i hc; obtain ⟨hx, rfl⟩ := hc; simp only [Option.some.injEq, Prod.mk.injEq] at hs
      obtain ⟨rfl, rfl, rfl⟩ := hs
      have := b a hx
      exact ⟨by rw [upd_ne _ _ (by omega), upd_eq], by omega⟩
    · simp at hs
  | bin d _ x y =>
    simp only [step] at hs; split at hs
    · rename_i hc; obtain ⟨hx, hy, rfl⟩ := hc; simp only [Option.some.injEq, Prod.mk.injEq] at hs
      obtain ⟨rfl, rfl, rfl⟩ := hs
      have bx := b x hx
      have by' : y < d := by
        unfold upd at hy; split at hy
        · simp at hy
        · exact b y hy
      simp [Row.consumes, Row.uses] at c
      rcases c with rfl | rfl
      · refine ⟨?_, by omega⟩
        rw [upd_ne _ _ (by omega)]; unfold upd; split <;> simp
      · exact ⟨by rw [upd_ne _ _ (by omega), upd_eq], by omega⟩
    · simp at hs
  | drop x =>
    simp [Row.consumes, Row.uses] at c; subst c
    simp only [step] at hs; split at hs
    · rename_i hx; simp only [Option.some.injEq, Prod.mk.injEq] at hs
      obtain ⟨rfl, rfl, rfl⟩ := hs
      exact ⟨upd_eq _ _ _, b a hx⟩
    · simp at hs
  | ret _ => simp [step] at hs

/-- Any row reading a dead slot is refused by `step`. -/
theorem step_use_dead {live next r a} (d : Dead live next a) (u : r.uses a = true) :
    step live next r = none := by
  obtain ⟨da, _⟩ := d
  cases r with
  | int _ _ => simp [Row.uses] at u
  | copy _ x | move _ x | assign x _ | drop x =>
    simp [Row.uses] at u; subst u; simp [step, da]
  | bin _ _ x y =>
    simp [Row.uses] at u
    rcases u with rfl | rfl
    · simp [step, da]
    · simp only [step]; rw [if_neg]; rintro ⟨_, hy, _⟩
      unfold upd at hy; split at hy
      · simp at hy
      · rw [da] at hy; simp at hy
  | ret _ => rfl

theorem decode_stuck {declared live next r rs} (hs : step live next r = none) (ne : rs ≠ []) :
    decode declared live next (r :: rs) = none := by
  rw [decode, hs]; simp only
  cases r <;> cases rs <;> first | exact absurd rfl ne | rfl

theorem decode_dead_use {declared a u post} :
    ∀ {mid live next}, Dead live next a → u.uses a = true →
    decode declared live next (mid ++ u :: post) = none := by
  intro mid
  induction mid with
  | nil =>
    intro live next d hu
    simp only [List.nil_append]
    rw [decode, step_use_dead d hu]; simp only
    cases u <;> cases post <;> simp only [finish]
    simp [Row.uses] at hu; subst hu
    rw [if_neg]; rintro ⟨hc, _⟩; simp [clean, d.1] at hc
  | cons r rs ih =>
    intro live next d hu
    cases hs : step live next r with
    | none => exact decode_stuck hs (by simp)
    | some p =>
      obtain ⟨l, n, e⟩ := p
      simp only [List.cons_append]
      rw [decode, hs]; simp only
      rw [ih (step_dead d hs) hu]; rfl

/-- The checker refuses every body in which a slot is read after a row has
    consumed it, wherever the two rows occur. -/
theorem second_use_refused {declared : Nat} {c u : Row} {a : Nat} {pre mid post : List Row} :
    ∀ {live next}, Below live next → c.consumes a = true → u.uses a = true →
    decode declared live next (pre ++ c :: mid ++ u :: post) = none := by
  induction pre with
  | nil =>
    intro live next b hc hu
    cases hs : step live next c with
    | none => exact decode_stuck hs (by simp)
    | some p =>
      obtain ⟨l, n, e⟩ := p
      simp only [List.nil_append, List.cons_append]
      rw [decode, hs]; simp only
      rw [decode_dead_use (step_consume b hc hs) hu]; rfl
  | cons r rs ih =>
    intro live next b hc hu
    cases hs : step live next r with
    | none => exact decode_stuck hs (by simp)
    | some p =>
      obtain ⟨l, n, e⟩ := p
      have := @ih l n (step_below b hs).1 hc hu
      simp only [List.append_assoc, List.cons_append] at this ⊢
      rw [decode, hs]; simp only
      rw [this]; rfl

theorem acceptRows_second_use {arity declared : Nat} {c u : Row} {a : Nat}
    {pre mid post : List Row} {bounds : List Span}
    (hc : c.consumes a = true) (hu : u.uses a = true) :
    acceptRows arity declared (pre ++ c :: mid ++ u :: post) bounds = false := by
  have b : Below (params arity) arity := by intro i hi; simpa [params] using hi
  unfold acceptRows
  rw [second_use_refused b hc hu]

/-! ## Controls on the emitted rows of `fn case0(x: u64, y: u64) -> u64 { let t = x + y; t + 2 }` -/

def case0 : List Row :=
  [.copy 2 0, .copy 3 1, .bin 4 .add 2 3, .assign 4 5, .copy 6 5, .int 7 2, .bin 8 .add 6 7,
   .drop 5, .drop 1, .drop 0, .ret 8]

def case0Bounds : List Span :=
  [(0, 10), (2, 9), (0, 10), (2, 9), (2, 19), (2, 19), (2, 19), (2, 2), (4, 21)]

theorem case0_projection :
    decode 9 (params 2) 2 case0 =
      some ([.read 0, .read 1, .bin .add 2 3, .read 4, .read 5, .lit 2, .bin .add 6 7], 8) := rfl

theorem case0_accepted : acceptRows 2 9 case0 case0Bounds = true := rfl

/-- Moving parameter 0 into slot 2 consumes it; its later drop is a second use. -/
theorem case0_move_then_drop_refused :
    acceptRows 2 9 ([.move 2 0, .copy 3 1, .bin 4 .add 2 3, .assign 4 5, .copy 6 5, .int 7 2,
      .bin 8 .add 6 7, .drop 5, .drop 1] ++ [.drop 0, .ret 8]) case0Bounds = false :=
  acceptRows_second_use (pre := []) (c := .move 2 0) (u := .drop 0) (a := 0)
    (mid := [.copy 3 1, .bin 4 .add 2 3, .assign 4 5, .copy 6 5, .int 7 2, .bin 8 .add 6 7,
      .drop 5, .drop 1]) (post := [.ret 8]) rfl rfl

/-- The second operand of a binary row reads the slot its first operand consumed. -/
theorem case0_same_operand_refused :
    acceptRows 2 9 [.copy 2 0, .copy 3 1, .bin 4 .add 2 2, .assign 4 5, .copy 6 5, .int 7 2,
      .bin 8 .add 6 7, .drop 5, .drop 1, .drop 0, .ret 8] case0Bounds = false := rfl

/-- Returning a consumed slot is refused. -/
theorem case0_dead_return_refused :
    acceptRows 2 9 [.copy 2 0, .copy 3 1, .bin 4 .add 2 3, .assign 4 5, .copy 6 5, .int 7 2,
      .bin 8 .add 6 7, .drop 5, .drop 1, .drop 0, .ret 5] case0Bounds = false := rfl

/-- The slot semantics itself faults on the moved-then-dropped twin. -/
theorem case0_move_then_drop_faults :
    exec (fun i => if i < 2 then some 1 else none) [.move 2 0, .copy 3 1, .bin 4 .add 2 3,
      .assign 4 5, .copy 6 5, .int 7 2, .bin 8 .add 6 7, .drop 5, .drop 1, .drop 0, .ret 8] =
      .fault := rfl

theorem case0_exec : exec (fun i => if i < 2 then some (10 - 8 * i) else none) case0 = .value 14 :=
  rfl

end Interval
