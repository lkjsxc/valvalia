import Bundle

/-!
A complete type and function map for one measured unit split.
Index spaces are independent. A missing function translation is a failed
lookup, even if the client omitted the corresponding destructor as well.
-/
namespace Vva.UnitEffects.OwnerMap

abbrev Pairs := List (Nat × Nat)

structure Table where
  types : List String
  destructors : Pairs
  bodies : List (List String)
  deriving DecidableEq

structure Mapping where
  types : Pairs
  functions : Pairs
  deriving DecidableEq

def readPair (tag row : String) : Option (Nat × Nat) := do
  let [kind, i, j] := Input.words row | none
  guard (kind == tag)
  return (← Input.decimal i.toList, ← Input.decimal j.toList)

/-- Keep the destructor section separate from the ordinary function reader.
Only this simple, unsealed type grammar occurs in the measured programs. -/
def readTable (rows : List String) : Option Table := do
  let version :: source :: rest := rows | none
  guard (source == "source \"drop_contract.vva\"")
  let (types, rest) := rest.span fun s => (Input.words s).head? == some "type"
  let (drops, rest) := rest.span fun s => (Input.words s).head? == some "destructor"
  let ds ← drops.mapM (readPair "destructor")
  let t ← Bundle.parse (version :: source :: (types ++ rest))
  guard (t.types == types && t.members.isEmpty)
  return ⟨types, ds, t.bodies⟩

def symbol (body : List String) : Option String := do
  let ["fn ", name, " 1 0"] := Input.splitChar '"' (← body.head?) | none
  return name

/-- In this split every local function is published. The public order
comes from the projected function table, including the re-export. -/
def projection (src dst : Table) (types : Pairs) : Option Mapping := do
  let published ← dst.bodies.mapM symbol
  let names ← src.bodies.mapM symbol
  guard (decide published.Nodup && published.length == names.length)
  let functions ← names.zipIdx.mapM fun (name, i) => do
    let j := published.idxOf name
    guard (j < published.length)
    return (i, j)
  return ⟨types, functions⟩

def Table.Valid (t : Table) :=
  (t.destructors.map Prod.fst).Nodup ∧
  ∀ d ∈ t.destructors, d.1 < t.types.length ∧ d.2 < t.bodies.length

-- This fixture maps the whole source, while the destination may have
-- additional definitions. General unit imports may be selective.
def Total (pairs : Pairs) (src dst : Nat) :=
  pairs.length = src ∧ (pairs.map Prod.fst).Nodup ∧ (pairs.map Prod.snd).Nodup ∧
  ∀ p ∈ pairs, p.1 < src ∧ p.2 < dst

def Mapping.Valid (m : Mapping) (src dst : Table) :=
  src.Valid ∧ dst.Valid ∧ Total m.types src.types.length dst.types.length ∧
  Total m.functions src.bodies.length dst.bodies.length

/-- Outer none means translation failed. Inner none is a real promise
that this type has no registered destructor. -/
def expected (src : Table) (m : Mapping) (i : Nat) : Option (Option Nat) :=
  match src.destructors.lookup i with
  | none => some none
  | some f => (m.functions.lookup f).map some

def Preserved (src dst : Table) (m : Mapping) :=
  m.Valid src dst ∧
  ∀ p ∈ m.types, expected src m p.1 = some (dst.destructors.lookup p.2)

instance (src dst : Table) (m : Mapping) : Decidable (Preserved src dst m) := by
  unfold Preserved Mapping.Valid Table.Valid Total
  infer_instance

variable {src dst : Table} {m : Mapping} {i j f : Nat}

theorem Preserved.registered (h : Preserved src dst m) (mapped : (i, j) ∈ m.types)
    (registered : src.destructors.lookup i = some f) :
    ∃ g, m.functions.lookup f = some g ∧ dst.destructors.lookup j = some g := by
  have eq := h.2 (i, j) mapped
  change expected src m i = some (dst.destructors.lookup j) at eq
  unfold expected at eq
  simp only [registered] at eq
  cases found : m.functions.lookup f with
  | none => rw [found] at eq; contradiction
  | some g =>
    rw [found] at eq
    exact ⟨g, rfl, (Option.some.inj eq).symm⟩

theorem Preserved.absent (h : Preserved src dst m) (mapped : (i, j) ∈ m.types)
    (absent : src.destructors.lookup i = none) : dst.destructors.lookup j = none := by
  have eq := h.2 (i, j) mapped
  change expected src m i = some (dst.destructors.lookup j) at eq
  unfold expected at eq
  rw [absent] at eq
  exact (Option.some.inj eq).symm

end Vva.UnitEffects.OwnerMap
