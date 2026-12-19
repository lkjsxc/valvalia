import Init

/- The value projection of single-definition u64 IR. Destinations increase
   from the arity. The decoder checks liveness before erasing drops and
   treating transfers as copies. None denotes an arithmetic trap. -/
namespace Interval

abbrev limit : Nat := 18446744073709551615
abbrev Span := Nat × Nat
abbrev Store := Nat → Nat
abbrev Proof := Nat → Span

inductive Op where
  | add | sub | mul

inductive Rhs where
  | lit (n : Nat)
  | read (i : Nat)
  | bin (op : Op) (a b : Nat)

def eval (s : Store) : Rhs → Option Nat
  | .lit n => if n ≤ limit then some n else none
  | .read i => some (s i)
  | .bin .add a b => if s a + s b ≤ limit then some (s a + s b) else none
  | .bin .sub a b => if s b ≤ s a then some (s a - s b) else none
  | .bin .mul a b => if s a * s b ≤ limit then some (s a * s b) else none

def run (result pc : Nat) (s : Store) : List Rhs → Option Nat
  | [] => some (s result)
  | e :: es => do
      let v ← eval s e
      run result (pc + 1) (fun i => if i = pc then v else s i) es

def rule (p : Proof) (pc : Nat) : Rhs → Bool
  | .lit n => decide ((p pc).1 ≤ n ∧ n ≤ (p pc).2)
  | .read i => decide (i < pc ∧ (p pc).1 ≤ (p i).1 ∧ (p i).2 ≤ (p pc).2)
  | .bin op a b =>
    let x := p a
    let y := p b
    let z := p pc
    decide (a < pc ∧ b < pc) &&
    match op with
    | .add => decide (z.1 ≤ x.1 + y.1 ∧ x.2 + y.2 ≤ z.2)
    | .sub => decide (y.2 ≤ x.1 ∧ z.1 ≤ x.1 - y.2 ∧ x.2 - y.1 ≤ z.2)
    | .mul => decide (z.1 ≤ x.1 * y.1 ∧ x.2 * y.2 ≤ z.2)

def check (p : Proof) (result pc : Nat) : List Rhs → Bool
  | [] => decide (result < pc)
  | e :: es => decide ((p pc).2 ≤ limit) && rule p pc e && check p result (pc + 1) es

def InBox (x : Nat) (r : Span) : Prop := r.1 ≤ x ∧ x ≤ r.2 ∧ r.2 ≤ limit
def Fits (s : Store) (p : Proof) (pc : Nat) : Prop := ∀ i, i < pc → InBox (s i) (p i)

theorem step_sound {p : Proof} {s : Store} {pc : Nat} {e : Rhs}
    (h : Fits s p pc) (top : (p pc).2 ≤ limit) (ok : rule p pc e = true) :
    ∃ v, eval s e = some v ∧ InBox v (p pc) := by
  cases e with
  | lit n =>
    simp [rule] at ok
    exact ⟨n, if_pos (Nat.le_trans ok.2 top), ok.1, ok.2, top⟩
  | read i =>
    simp [rule] at ok
    obtain ⟨l, u, _⟩ := h i ok.1
    exact ⟨s i, rfl, Nat.le_trans ok.2.1 l, Nat.le_trans u ok.2.2, top⟩
  | bin op a b =>
    simp only [rule, Bool.and_eq_true, decide_eq_true_eq] at ok
    obtain ⟨⟨ha, hb⟩, bounds⟩ := ok
    obtain ⟨al, au, _⟩ := h a ha
    obtain ⟨bl, bu, _⟩ := h b hb
    cases op with
    | add =>
      simp at bounds
      have l := Nat.le_trans bounds.1 (Nat.add_le_add al bl)
      have u := Nat.le_trans (Nat.add_le_add au bu) bounds.2
      exact ⟨s a + s b, if_pos (Nat.le_trans u top), l, u, top⟩
    | sub =>
      simp at bounds
      have safe := Nat.le_trans bu (Nat.le_trans bounds.1 al)
      have l := Nat.le_trans bounds.2.1 (Nat.le_trans
        (Nat.sub_le_sub_right al _) (Nat.sub_le_sub_left bu _))
      have u := Nat.le_trans (Nat.sub_le_sub_right au _)
        (Nat.le_trans (Nat.sub_le_sub_left bl _) bounds.2.2)
      exact ⟨s a - s b, if_pos safe, l, u, top⟩
    | mul =>
      simp at bounds
      have l := Nat.le_trans bounds.1 (Nat.mul_le_mul al bl)
      have u := Nat.le_trans (Nat.mul_le_mul au bu) bounds.2
      exact ⟨s a * s b, if_pos (Nat.le_trans u top), l, u, top⟩

theorem sound {p : Proof} {s : Store} {pc result : Nat} {code : List Rhs}
    (h : Fits s p pc) (ok : check p result pc code = true) :
    ∃ v, run result pc s code = some v ∧ InBox v (p result) := by
  induction code generalizing pc s with
  | nil =>
    simp [check] at ok
    exact ⟨s result, rfl, h result ok⟩
  | cons e es ih =>
    simp only [check, Bool.and_eq_true, decide_eq_true_eq] at ok
    obtain ⟨v, hv, inside⟩ := step_sound h ok.1.1 ok.1.2
    simp only [run, hv, Option.bind_eq_bind, Option.bind_some]
    apply ih _ ok.2
    intro i hi
    dsimp only
    split
    · rename_i eq; subst i; exact inside
    · rename_i ne
      exact h i (Nat.lt_of_le_of_ne (Nat.le_of_lt_succ hi) ne)

def accept (arity result : Nat) (code : List Rhs) (bounds : List Span) : Bool :=
  bounds.length == arity + code.length &&
  bounds.all (fun r => decide (r.1 ≤ r.2 ∧ r.2 ≤ limit)) &&
  check (fun i => bounds[i]?.getD (1, 0)) result arity code

theorem accept_sound {arity result : Nat} {code : List Rhs} {bounds : List Span} {s : Store}
    (h : Fits s (fun i => bounds[i]?.getD (1, 0)) arity)
    (ok : accept arity result code bounds = true) :
    ∃ v, run result arity s code = some v ∧ InBox v (bounds[result]?.getD (1, 0)) := by
  exact sound h (Bool.and_eq_true _ _ |>.mp ok).2

end Interval
