import ReferentCut

/-!
# Ghost memory for the cut of a stored shared reference

Logical cells, a memory that says which cells hold a reference, and the
meaning of a name in that memory. None of these objects is computed from the
checker Booleans in `ReferentCut`. The three facts of the soundness argument
(`docs/ir.md`) are stated here about memory:

1. `Lent`: the caller lent the storage while the stored loan was live, so no
   name through a stored shared reference denotes a cell of the storage.
2. `Stable`: a callee cannot make a stored reference point elsewhere, so every
   name means what it meant at entry.
3. `Touches`: an access that reads a stored reference reads the cell that
   holds it.

`Unique` is not one of the three. It is what prefix overlap rested on before
the cut: exclusive storage is a tree, so each of its cells has one name.
-/

namespace Vva.ReferentCut

structure Cell where
  allocation : Nat
  fields : List Nat
  deriving DecidableEq, Repr

/-- What a cell holds. The payload of plain data plays no part in aliasing. -/
inductive Val where
  | data
  | ref (target : Cell) (shared : Bool)
  deriving DecidableEq, Repr

abbrev Mem := Cell → Val

def Cell.ext (c : Cell) (index : Nat) : Cell :=
  { c with fields := c.fields ++ [index] }

/-- The cell a path leads to. A dereference reads the reference in the
    current cell; its kind must be the kind the path was typed with. -/
def addr (m : Mem) : Cell → Path → Option Cell
  | c, [] => some c
  | c, Proj.field index :: rest => addr m (c.ext index) rest
  | c, Proj.deref shared :: rest =>
      match m c with
      | Val.ref target kind => if kind = shared then addr m target rest else none
      | Val.data => none

def update (m : Mem) (c : Cell) (v : Val) : Mem :=
  fun d => if d = c then v else m d

/-- A path that crosses no shared dereference: it stays in the storage. -/
def Owned (p : Path) : Prop := Proj.deref true ∉ p

instance (p : Path) : Decidable (Owned p) :=
  inferInstanceAs (Decidable (Proj.deref true ∉ p))

/-- Where the storage of each parameter root begins. Every root of the model
    is storage the caller lent exclusively or moved in. -/
structure World where
  base : Nat → Cell

/-- The cell a name denotes. -/
def den (w : World) (m : Mem) (root : Nat) (p : Path) : Option Cell :=
  addr m (w.base root) p

/-- Exclusive storage is a tree: a cell of the storage has one owned name. -/
def Unique (w : World) (m : Mem) : Prop :=
  ∀ (r₁ r₂ : Nat) (p q : Path) (c : Cell), Owned p → Owned q →
    den w m r₁ p = some c → den w m r₂ q = some c → r₁ = r₂ ∧ p = q

/-- Fact 1. A name through a shared reference stored in the storage denotes
    no cell of the storage: the referent, and whatever is reached from it,
    lies outside. -/
def Lent (w : World) (m : Mem) : Prop :=
  ∀ (r₁ r₂ : Nat) (s t x : Path) (c : Cell), Owned s → Owned x →
    den w m r₁ (s ++ Proj.deref true :: t) = some c → den w m r₂ x ≠ some c

/-- Fact 2. Every name means what it meant at entry. -/
def Stable (w : World) (entry now : Mem) : Prop :=
  ∀ (root : Nat) (p : Path), den w now root p = den w entry root p

/-- The first shared dereference of a path, counted from one; zero if none. -/
def cutOf : Path → Nat
  | [] => 0
  | p :: rest =>
      if p = Proj.deref true then 1
      else
        match cutOf rest with
        | 0 => 0
        | k + 1 => k + 2

/-- The cut of a source is the first shared dereference on its path. -/
def WellCut (s : SourceBound) : Prop := s.cut = cutOf s.path

/-- A local that holds a reference: the one exact source the checker recorded
    for its loan, and the cell it points to. -/
structure Holder where
  source : SourceBound
  cell : Cell
  deriving DecidableEq, Repr

/-- The recorded source named, in memory `m`, the cell the holder points to. -/
def Names (w : World) (m : Mem) (h : Holder) : Prop :=
  den w m h.source.root h.source.path = some h.cell

/-- Fact 3, as memory has it. The access to `holder.* ++ rest` touches the
    cell of every reference it dereferences on the way, the cell it ends at
    and every cell reached from there. -/
def Touches (m : Mem) (h : Holder) (rest : Path) (d : Cell) : Prop :=
  (∃ (a : Path) (kind : Bool) (b : Path),
      rest = a ++ Proj.deref kind :: b ∧ addr m h.cell a = some d) ∨
    (∃ e : Path, addr m h.cell (rest ++ e) = some d)

/-- The cells an exclusive loan covers: the storage of its referent. -/
def Covers (m : Mem) (g : Holder) (d : Cell) : Prop :=
  ∃ e : Path, Owned e ∧ addr m g.cell e = some d

/-- The cells a loan may read: everything reached from its referent. -/
def Reads (m : Mem) (g : Holder) (d : Cell) : Prop :=
  ∃ e : Path, addr m g.cell e = some d

/-- The cells a write, a move or an exclusive borrow of `holder.* ++ rest`
    may change: the storage of the place. -/
def Writes (m : Mem) (h : Holder) (rest : Path) (d : Cell) : Prop :=
  ∃ e : Path, Owned e ∧ addr m h.cell (rest ++ e) = some d

/-- The memories a body reaches by writing references into parameter storage
    that `check_external_write` accepts. `slot` is the cell `target` names and
    `value` the written reference. -/
inductive Body (w : World) (entry : Mem) : Mem → Prop
  | start : Body w entry entry
  | write {m : Mem} (target : SourceBound) (slot : Cell) (shared : Bool) (value : Holder) :
      Body w entry m →
      den w m target.root target.path = some slot →
      Names w entry value →
      checkExternalWrite target shared [value.source] = true →
      Body w entry (update m slot (Val.ref value.cell shared))

end Vva.ReferentCut
