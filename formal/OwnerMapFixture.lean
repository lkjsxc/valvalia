import UnitEffects
import OwnerMap
import OwnerMapInput

/-!
Complete measured rows from the checked Owner split, including the rejected
candidate. The reader operates on both candidates before testing the map.
-/
namespace Vva.UnitEffects.OwnerMap.Fixture

def provider : UnitKey := ⟨"provider",
  "4fecdb1a9b892831fbee38e1dd978c1a05529545a45cdd335496bfa459ce3530"⟩
def app : UnitKey := ⟨"app",
  "5e85e113b3da94f922063a27749ba9a5e96c48338ead04a561b911cb11c56289"⟩

def writes : Row := [.hostOp "stdout_write" (by decide +kernel)]
-- Both public tables have Owner at t7 and OwnerRef at t8. Signatures
-- use that common table, even for an app parameter at local t7.
def destructor (u : UnitKey) (name : String) : Contract :=
  ⟨⟨u, name⟩, "(t8:OwnerRef)->t0:()", some writes, writes⟩
def drop := destructor provider "provider::drop"
def decoy := destructor app "app::decoy"
def dispose : Contract := ⟨⟨app, "app::dispose"⟩, "(t7:Owner)->t0:()", some writes, writes⟩

private def primitives := ["type \"()\" unit", "type \"bool\" bool", "type \"i32\" int 32 signed",
  "type \"i64\" int 64 signed", "type \"usize\" int 64 unsigned", "type \"u8\" int 8 unsigned",
  "type \"f64\" f64"]
private def owner := "type \"Owner\" struct move \"value\" 3"
private def ref (i : Nat) := "type \"OwnerRef\" ref mut " ++ toString i
private def types := primitives ++ [owner, ref 7]
private def reversed := primitives ++ [ref 8, owner]

private def header (c : Contract) (pos param : String) (ty : Nat) :=
  ["fn \"" ++ c.binding.name ++ "\" 1 0"] ++
    (c.declared.toList.map fun row => "authority " ++ pos ++
      String.join (row.map fun op => " \"" ++ op.name ++ "\"")) ++
    ["local \"" ++ param ++ "\" " ++ toString ty ++ " let"]
private def self (c : Contract) := header c "@0/1:1" "self"
private def owned := header dispose "@0/5:1" "owned"
private def dropCode := ["local \"done\" 0 let", "@2:1 drop 0", "@3:1 unit 1", "@4:1 return 1"]
private def disposeCode := ["local \"done\" 0 let", "@6:1 drop 0", "@7:1 unit 1", "@8:1 return 1"]

def source : Table := ⟨types, [(7, 0)], [self drop 8 ++ dropCode]⟩
def exposed : Table := ⟨types, [(7, 0)], [self drop 8]⟩
def client (f : Nat) : Table := ⟨reversed, [(8, f)],
  [self decoy 7 ++ dropCode, self drop 7, owned 8 ++ disposeCode]⟩
def published : Table := ⟨types, [(7, 2)], [self decoy 8, owned 7, self drop 8]⟩

private def identityPairs (n : Nat) := (List.range n).map fun i => (i, i)
private def swapped := identityPairs 7 ++ [(7, 8), (8, 7)]
def projectProvider : Mapping := ⟨identityPairs 9, [(0, 0)]⟩
def imports : Mapping := ⟨swapped, [(0, 1)]⟩
def projectApp : Mapping := ⟨swapped, [(0, 0), (1, 2), (2, 1)]⟩

private def pairs (tag : String) (xs : Pairs) :=
  xs.map fun (i, j) => tag ++ " " ++ toString i ++ " " ++ toString j
private def ir (t : Table) :=
  ["velvalia-ir 1", "source \"drop_contract.vva\""] ++ t.types ++
    pairs "destructor" t.destructors ++ t.bodies.flatMap (· ++ ["endfn"])
private def unitRow (u : UnitKey) (body : String) :=
  String.intercalate " " ["unit", u.principal, body, u.identity, body]
private def binding (tag : String) (c : Contract) (row : Row) :=
  String.intercalate " " ([tag, c.binding.owner.principal, c.binding.owner.identity,
    c.binding.name] ++ row.map Operation.name)

def capture :=
  [unitRow provider "bcc907781f4ed385e74394e9163df4e4a5a6db51bf15c67e84a150f2b08f093a"] ++
  pairs "type" projectProvider.types ++
  [binding "local 0 false true" drop [], binding "public 0 true" drop drop.row] ++
  ir source ++ ir exposed ++ pairs "import-type" imports.types ++
  pairs "import-function" imports.functions ++
  [unitRow app "eb459b7b87db29e39e42cc0ba5836f595c88bb9d65aba3c8815932e84b14a7b8",
   "depends " ++ provider.principal ++ " " ++ provider.identity] ++ pairs "type" projectApp.types ++
  [binding "local 0 false true" decoy [], binding "local 1 true true" drop drop.row,
   binding "local 2 false true" dispose writes, binding "public 0 true" decoy decoy.row,
   binding "public 1 true" dispose dispose.row, binding "public 2 false" drop drop.row] ++
  ir (client 1) ++ ir published ++ ["candidate"] ++ ir (client 0) ++
  ["refused E_UNIT 0/1:1 imported destructor was omitted, replaced or newly introduced",
   "ok authority ceiling IR and units: text/binary refusals, honest twins, authenticated imports and exact fact/verdict parity"]

set_option maxRecDepth 8192

theorem measured : Capture.rows = capture := by decide +kernel

structure Split where
  definition : Table
  interface : Table
  left : Mapping
  transfer : Mapping
  accepted : Table
  reexport : Table
  right : Mapping
  refused : Table
  deriving DecidableEq

def sample : Split :=
  ⟨source, exposed, projectProvider, imports, client 1, published, projectApp, client 0⟩

/-- Section positions are fixed by the complete measurement. Read every
numeric pair, including both local-to-public type maps, and recover the
two function projections independently from their ordered symbols. -/
def read (rows : List String) : Option Split := do
  let part := fun start size => (rows.drop start).take size
  let p ← readTable (part 12 20)
  let i ← readTable (part 32 16)
  let a ← readTable (part 75 32)
  let r ← readTable (part 107 24)
  let bad ← readTable (part 132 32)
  let left ← projection p i (← (part 1 9).mapM (readPair "type"))
  let right ← projection a r (← (part 60 9).mapM (readPair "type"))
  let ts ← (part 48 9).mapM (readPair "import-type")
  let fs ← (part 57 1).mapM (readPair "import-function")
  return ⟨p, i, left, ⟨ts, fs⟩, a, r, right, bad⟩

theorem decoded : read Capture.rows = some sample := by decide +kernel

-- Follow the root local through its own body. The only three instructions
-- are a drop at ordinal zero, a unit initialization and a return.
private def dropped (body : List String) : Option Nat := do
  let ops ← (body.drop 4).mapM Bundle.opWords
  let [["drop", root], ["unit", "1"], ["return", "1"]] := ops | none
  let i ← Input.decimal root.toList
  guard (i == 0)
  Bundle.localType (← body[2 + i]?)

structure Route where
  owner : Nat
  field : Nat
  receiver : Nat
  function : Nat
  name : String
  deriving DecidableEq

/-- Both candidates have an actual matching receiver. Reading the selected
function does not assume which one is authorized by the provider. -/
def route (t : Table) : Option Route := do
  let caller ← t.bodies[2]?
  guard (symbol caller == some dispose.binding.name)
  let ty ← dropped caller
  let ["type", "\"Owner\"", "struct", "move", "\"value\"", field] :=
    Input.words (← t.types[ty]?) | none
  let f ← t.destructors.lookup ty
  let callee ← t.bodies[f]?
  let receiver ← Bundle.localType (← callee[2]?)
  guard (t.types[receiver]? == some (ref ty))
  return ⟨ty, ← Input.decimal field.toList, receiver, f, ← symbol callee⟩

def intended : Route := ⟨8, 3, 7, 1, drop.binding.name⟩
def alternate : Route := ⟨8, 3, 7, 0, decoy.binding.name⟩

theorem operands :
    route sample.accepted = some intended ∧ route sample.refused = some alternate ∧
    (sample.definition.bodies[0]?).bind dropped = some 8 ∧
    (sample.accepted.bodies[0]?).bind dropped = some 7 ∧
    sample.accepted.bodies[1]? = some (self drop 7) ∧
    sample.accepted.bodies = sample.refused.bodies ∧
    sample.accepted.types = sample.refused.types := by decide +kernel

theorem projections :
    Preserved sample.definition sample.interface sample.left ∧
    Preserved sample.accepted sample.reexport sample.right := by decide +kernel

/-- Even with arbitrary candidate registrations, the one at the mapped
Owner slot must name the unique mapped provider function. -/
theorem required_target {ds : Pairs}
    (h : Preserved exposed {client 1 with destructors := ds} imports) :
    ds.lookup 8 = some 1 := by
  obtain ⟨g, mapped, registered⟩ :=
    h.registered (i := 7) (j := 8) (f := 0) (by decide +kernel) rfl
  exact registered.trans mapped.symm

theorem single_target (f : Nat) : Preserved exposed (client f) imports ↔ f = 1 := by
  constructor
  · intro h
    exact Option.some.inj (required_target (ds := [(8, f)]) h)
  · rintro rfl
    decide +kernel

/-- No other mapped provider type has a destructor, so no client slot
they reach may acquire one. -/
theorem no_new_target {ds : Pairs}
    (h : Preserved exposed {client 1 with destructors := ds} imports) {p : Nat × Nat}
    (mapped : p ∈ imports.types) (other : p.1 ≠ 7) : ds.lookup p.2 = none := by
  apply h.absent (i := p.1) (j := p.2) mapped
  change List.lookup p.1 [(7, 0)] = none
  rw [List.lookup_cons, beq_false_of_ne other]
  rfl

/-- Omitted, replaced and added registrations all fail. The mapped
interface admits exactly one destructor list for this client. -/
theorem only_registration (ds : Pairs) :
    Preserved exposed {client 1 with destructors := ds} imports ↔ ds = [(8, 1)] := by
  constructor
  · intro h
    have firsts : ∀ d ∈ ds, d.1 = 8 := by
      intro (a, b) member
      have bound : a < 9 := (h.1.2.1.2 _ member).1
      have free : a ≠ 8 → ds.lookup a = none := by
        intro ne
        match a, bound with
        | 0, _ => exact no_new_target h (p := (0, 0)) (by decide) (by decide)
        | 1, _ => exact no_new_target h (p := (1, 1)) (by decide) (by decide)
        | 2, _ => exact no_new_target h (p := (2, 2)) (by decide) (by decide)
        | 3, _ => exact no_new_target h (p := (3, 3)) (by decide) (by decide)
        | 4, _ => exact no_new_target h (p := (4, 4)) (by decide) (by decide)
        | 5, _ => exact no_new_target h (p := (5, 5)) (by decide) (by decide)
        | 6, _ => exact no_new_target h (p := (6, 6)) (by decide) (by decide)
        | 7, _ => exact no_new_target h (p := (8, 7)) (by decide) (by decide)
        | 8, _ => exact (ne rfl).elim
      match Nat.decEq a 8 with
      | isTrue eq => exact eq
      | isFalse ne =>
        have same := List.lookup_eq_none_iff.mp (free ne) (a, b) member
        simp at same
    match ds, required_target h, firsts, h.1.2.1.1 with
    | [(a, b)], target, f, _ =>
      obtain rfl : a = 8 := f (a, b) List.mem_cons_self
      obtain rfl : b = 1 := by simpa [List.lookup] using target
      rfl
    | x :: y :: rest, _, f, unique =>
      have hx := f x List.mem_cons_self
      have hy := f y (List.mem_cons_of_mem _ List.mem_cons_self)
      simp [hx, hy] at unique
  · rintro rfl
    exact (single_target 1).mpr rfl

/-- Test only the imported destructor obligation on the two parsed client
tables. Neither the app publication nor the refusal diagnostic is an input. -/
def checkMap (s : Split) (t : Table) := decide (Preserved s.interface t s.transfer)

def decoyAccepted := (read Capture.rows).any fun s => checkMap s s.refused

theorem pair :
    (read Capture.rows).any (fun s => checkMap s s.accepted) = true ∧
    decoyAccepted = false ∧ sample.transfer.Valid sample.interface sample.refused := by
  rw [decoyAccepted, decoded]
  unfold Mapping.Valid Table.Valid Total
  decide +kernel

end Vva.UnitEffects.OwnerMap.Fixture
