import Bundle
import UnitEffectsCheck
import CoverageInput
import DirectCallRefinement
import TypedDropRefinement
import FieldDropRefinement

/-!
Instruction coverage for the checked velvalia IR specimens. Run
`sh formal/check-direct-call-refinement.sh` with LEAN set to Lean 4.19.0.
The runner supplies CoverageInput with the complete ASCII text of each file.
PinnedInventory combines the measured scope, coverage, typed projections and L1.
File I/O, hashing, quotation, authentication and the correspondence of these
readers to the full IR grammar remain external premises.
Coverage starts at the blocks returned by readBodies. The bounded grammar
admits unit, return, one-argument direct calls and unconditional root or
ordered struct-field drops. Other rows fail.
There is no claim of whole-graph correspondence or execution.
-/
namespace Vva.UnitEffects.Coverage

-- Only remove the empty token following a final LF. An empty list cannot
-- pass Bundle.parse, which requires the file header and primitive prefix.
def linesOf (text : String) : List String :=
  match (Input.splitChar '\n' text).reverse with
  | "" :: rows => rows.reverse
  | _ => []

def directLines := linesOf directText
def fieldLines := linesOf fieldText

structure Block (α : Type) where
  name : String
  declared : Option Row
  locals : List Nat
  code : List α
  deriving DecidableEq

-- The stored checker validates source ranges. Here we check just the
-- decimal @[file/]line[:column] spelling of the authority location.
private def boundLocation (loc : String) : Bool :=
  let digits := fun (s : String) => (Input.decimal s.toList).isSome
  let place := fun (s : String) =>
    match Input.splitChar ':' s with
    | [line] => digits line
    | [line, col] => digits line && digits col
    | _ => false
  match loc.toList with
  | '@' :: chars =>
    match Input.splitChar '/' (String.mk chars) with
    | [pos] => place pos
    | [file, pos] => digits file && place pos
    | _ => false
  | _ => false

private def hostLabel (token : String) : Option Operation := do
  let name ← match Input.splitChar '"' token with
    | [name] | ["", name, ""] => some name
    | _ => none
  let op ← decode name
  guard op.host
  return op

/-- Only one authority row is permitted. Its operations form a set, so
repeated names and order disappear. A missing row and an empty set stay
distinct. The outer option records failure, including unknown labels. -/
def readCeiling : List String → Option (Option Row)
  | [] => some none
  | [row] => do
    let "authority" :: loc :: names := Input.words row | none
    guard (boundLocation loc)
    return some (join (← names.mapM hostLabel) [])
  | _ => none

private def readBlock (rows : List String) : Option (Block String) := do
  let header :: body := rows | none
  let ["fn ", name, " 1 0"] := Input.splitChar '"' header | none
  let (authority, rest) := body.partition fun row => (Input.words row).head? == some "authority"
  let declared ← readCeiling authority
  let (locals, code) := rest.span fun row => (Bundle.localType row).isSome
  return ⟨name, declared, ← locals.mapM Bundle.localType, code⟩

def readBodies (lines : List String) : Option (List (Block String)) := do
  let table ← Bundle.parse lines
  table.bodies.mapM readBlock

inductive Op where
  | unit (dst : Nat)
  | ret (src : Nat)
  | call (dst index arg : Nat) (target : String)
  | drop (root : Nat) (path : List Nat)
  deriving DecidableEq

abbrev Instruction := String × Op

private def number (s : String) := Input.decimal s.toList

-- Consume the entire suffix. A malformed step is never an empty path.
private def fieldPath : List String → Option (List Nat)
  | [] => some []
  | "field" :: j :: rest => do return (← number j) :: (← fieldPath rest)
  | _ => none

/-- The direct specimen uses @line and the field specimen uses @line:column.
Retain the location token separately from the zero-based body ordinal. -/
def parseLine (names : List String) (line : String) : Option Instruction := do
  let loc :: args := Input.words line | none
  let '@' :: digits := loc.toList | none
  guard (Input.location loc || (Input.decimal digits).getD 0 > 0)
  let op ← match args with
    | ["unit", d] => pure (Op.unit (← number d))
    | ["return", s] => pure (Op.ret (← number s))
    | ["call", d, k, a] => do
      let i ← number k
      pure (Op.call (← number d) i (← number a) (← names[i]?))
    | "drop" :: r :: rest => pure (Op.drop (← number r) (← fieldPath rest))
    | _ => none
  return (loc, op)

abbrev Entry := Instruction × Nat

structure Inventory where
  scope : UnitKey
  bodies : List (Block Entry)

-- Number every row, including failed parses. An unsupported instruction
-- cannot disappear or be supplied by the candidate as a matching failure.
private def scan (names : List String) (b : Block String) : Block (Option Instruction × Nat) :=
  ⟨b.name, b.declared, b.locals, (b.code.map (parseLine names)).zipIdx⟩

private def claimed (b : Block Entry) : Block (Option Instruction × Nat) :=
  ⟨b.name, b.declared, b.locals, b.code.map fun e => (some e.1, e.2)⟩

/-- None stops before the graph comparison. Some false records its refusal. -/
def gate (scope : UnitKey) (lines : List String) (c : Inventory)
    (compareGraph : Inventory → Bool) : Option Bool := do
  if c.scope = scope then
    let raw ← readBodies lines
    if c.bodies.map claimed = raw.map (scan (raw.map Block.name)) then
      return compareGraph c
    else none
  else none

def Covered (lines : List String) (c : Inventory) : Prop :=
  ∃ raw, readBodies lines = some raw ∧ c.bodies.length = raw.length ∧
    ∀ (i : Nat) (b : Block String), raw[i]? = some b → ∃ d : Block Entry,
      c.bodies[i]? = some d ∧
      d.name = b.name ∧ d.declared = b.declared ∧ d.locals = b.locals ∧
      d.code.length = b.code.length ∧
      ∀ (j : Nat) line, b.code[j]? = some line → ∃ ins,
        d.code[j]? = some (ins, j) ∧ parseLine (raw.map Block.name) line = some ins

/-- Reaching either graph verdict requires the exact scope, all bodies in
order, and exactly one successfully decoded entry at each body ordinal. -/
theorem coverage {scope : UnitKey} {lines : List String} {c : Inventory}
    {compareGraph : Inventory → Bool} {v : Bool}
    (h : gate scope lines c compareGraph = some v) :
    c.scope = scope ∧ compareGraph c = v ∧ Covered lines c := by
  unfold gate at h
  split at h
  case isFalse => contradiction
  rename_i scopeEq
  obtain ⟨raw, read, result⟩ := Option.bind_eq_some.mp h
  split at result
  case isFalse => contradiction
  rename_i same
  refine ⟨scopeEq, Option.some.inj result, raw, read, ?_, ?_⟩
  · simpa only [List.length_map] using congrArg List.length same
  intro i b row
  have hit := congrArg (fun xs => xs[i]?) same
  simp only [List.getElem?_map, row] at hit
  cases body : c.bodies[i]? with
  | none => rw [body] at hit; contradiction
  | some d =>
    rw [body] at hit
    have blocks : claimed d = scan (raw.map Block.name) b := Option.some.inj hit
    obtain ⟨name, declared, locals, code⟩ := Block.mk.inj blocks
    refine ⟨d, rfl, name, declared, locals, ?_, ?_⟩
    · simpa only [List.length_map, List.length_zipIdx] using congrArg List.length code
    intro j line pos
    have slot := congrArg (fun xs => xs[j]?) code
    simp only [List.getElem?_map, List.getElem?_zipIdx, pos, Option.map_some,
      Nat.zero_add] at slot
    cases atPos : d.code[j]? with
    | none => rw [atPos] at slot; contradiction
    | some e =>
      rw [atPos] at slot
      obtain ⟨op, ordinal⟩ := Prod.mk.inj (Option.some.inj slot)
      exact ⟨e.1, congrArg some (Prod.ext rfl ordinal), op.symm⟩

/-! Use the same ordered type section as the body reader. The direct artifact
has only unprojected drops and each field artifact has a single function. -/

def calls (c : Inventory) : List Direct.Call :=
  c.bodies.flatMap fun b => b.code.filterMap fun
    | ((_, .call _ _ _ target), i) =>
      some ⟨⟨c.scope, b.name, .function⟩, i, ⟨c.scope, target, .function⟩⟩
    | _ => none

private def drops (b : Block Entry) : List FieldDrop.Drop :=
  b.code.filterMap fun
    | ((_, .drop root path), i) => some ⟨i, false, root, path⟩
    | _ => none

-- These type and field labels are each one quoted word. Bundle.typeWords
-- only permits a single quoted label, which would discard the struct case.
private def typeTokens (row : String) : Option (List String) := do
  let "type" :: name :: tokens := Input.words row | none
  let ["", _, ""] := Input.splitChar '"' name | none
  return tokens

private def primitive : List String → Option TypedDrop.Ty
  | ["unit"] => some .unit
  | ["bool"] => some .bool
  | ["f64"] => some .f64
  | ["file"] => some .file
  | ["int", width, "signed"] => (number width).map (.int · true)
  | ["int", width, "unsigned"] => (number width).map (.int · false)
  | _ => none

private def fieldTypes : List String → Option (List Nat)
  | [] => some []
  | name :: index :: rest => do
    let ["", _, ""] := Input.splitChar '"' name | none
    return (← number index) :: (← fieldTypes rest)
  | _ => none

private def aggregate : List String → Option FieldDrop.Ty
  | ["read_file"] => some (.leaf .readFile)
  | "struct" :: "move" :: fields => (fieldTypes fields).map .record
  | tokens => (primitive tokens).map fun
    | .file => .leaf .file
    | _ => .leaf .scalar

/-- Use the same row decoder for field selection and the complete cleanup table. -/
def cleanupType (row : String) : Option FieldDrop.Ty :=
  (typeTokens row).bind aggregate

/-- The L1 drop action retains only a cleanup reference. Recover the
selected type slot from the checked local and, for a projected place, the
ordered field list. The separate drop proof also checks shape and place. -/
def dropIndex (types : List String) (locals : List Nat) (root : Nat)
    (path : List Nat) : Option Nat := do
  FieldDrop.select (fun i => types[i]?.bind cleanupType) (← locals[root]?) path

inductive Decoded where
  | roots (d : TypedDrop.Decoded)
  | fields (d : FieldDrop.Decoded)

/-- Preserve every type slot and field position, including repeated indices.
Do not erase a projection when selecting the root-only relation. -/
def extract (lines : List String) (c : Inventory) : Option Decoded := do
  let table ← Bundle.parse lines
  guard table.members.isEmpty
  let tokens ← table.types.mapM typeTokens
  if let some types := tokens.mapM primitive then
    guard (c.bodies.all fun b => (drops b).all fun s => s.path.isEmpty)
    let ds := c.bodies.flatMap fun b =>
      (drops b).map fun d => (⟨b.name, d.ordinal, d.root, d.conditional⟩ : TypedDrop.Drop)
    let locals := c.bodies.map fun b => (b.name, b.locals)
    return .roots ⟨c.scope, types, locals, ds⟩
  else
    let [b] := c.bodies | none
    return .fields ⟨c.scope, b.name, b.locals, ← tokens.mapM aggregate, drops b⟩

def Decoded.Exact (cs : List FieldDrop.Claim) (g : Graph) : Decoded → Prop
  | .roots d => cs.isEmpty = true ∧ TypedDrop.Exact d g
  | .fields d => FieldDrop.Exact d cs g

instance (cs : List FieldDrop.Claim) (g : Graph) (d : Decoded) :
    Decidable (d.Exact cs g) := by
  cases d <;> unfold Decoded.Exact <;> infer_instance

def compareSites (lines : List String) (cs : List FieldDrop.Claim) (g : Graph)
    (c : Inventory) : Bool :=
  (extract lines c).any fun d => decide (Direct.Exact (calls c) g ∧ d.Exact cs g)

/-- Before erasure, the claim at this instruction has the entire scanned
operand. The primitive-only branch has no claims and accepts only roots. -/
theorem retained {lines : List String} {c : Inventory} {d : Decoded}
    {cs : List FieldDrop.Claim} {g : Graph} {b : Block Entry} {j root : Nat}
    {loc : String} {path : List Nat}
    (read : extract lines c = some d) (ok : d.Exact cs g) (body : b ∈ c.bodies)
    (entry : b.code[j]? = some ((loc, .drop root path), j)) :
    (path = [] ∧ cs = [] ∧ ∃ roots, d = .roots roots) ∨
    ∃ claim ∈ cs, claim.drop = ⟨j, false, root, path⟩ ∧
      (∀ other ∈ cs, other.drop.ordinal = j → other = claim) ∧
      ∃ n ∈ g.nodes, n.key = ⟨c.scope, b.name, .function⟩ ∧
        TypedDrop.DropsAt n j false claim.ref := by
  have member : (⟨j, false, root, path⟩ : FieldDrop.Drop) ∈ drops b :=
    List.mem_filterMap.mpr ⟨_, List.mem_of_getElem? entry, rfl⟩
  obtain ⟨_, _, rest⟩ := Option.bind_eq_some.mp read
  obtain ⟨_, _, rest⟩ := Option.bind_eq_some.mp rest
  obtain ⟨_, _, result⟩ := Option.bind_eq_some.mp rest
  split at result
  · obtain ⟨_, checked, done⟩ := Option.bind_eq_some.mp result
    cases Option.some.inj done
    unfold guard at checked
    split at checked
    · rename_i empty
      exact .inl ⟨List.isEmpty_iff.mp (List.all_eq_true.mp
        (List.all_eq_true.mp empty b body) _ member), List.isEmpty_iff.mp ok.1, _, rfl⟩
    · contradiction
  · split at result
    · rename_i block single
      rw [single, List.mem_singleton] at body
      subst block
      obtain ⟨_, _, done⟩ := Option.bind_eq_some.mp result
      cases Option.some.inj done
      change FieldDrop.Exact _ cs g at ok
      obtain ⟨claim, inside, same, n, present, key, site, _⟩ := ok.site member
      refine .inr ⟨claim, inside, same, ?_, n, present, key, site⟩
      intro other hit ordinal
      have unique := ok.1
      rw [← ok.2.1, List.map_map] at unique
      exact unique_key unique hit inside (by simp only [Function.comp_apply, same, ordinal])
    · contradiction

namespace Fixture

open Direct.Fixture FieldDrop.Fixture

private def provider : Block Entry :=
  ⟨"provider::release", some (Resource.labels .file), [7, 0],
    [(("@8", .drop 0 []), 0), (("@9", .unit 1), 1), (("@10", .ret 1), 2)]⟩

private def app : Block Entry :=
  ⟨"app::close", some (Resource.labels .file), [7, 0],
    [(("@18", .call 1 0 0 "provider::release"), 0), (("@19", .ret 1), 1)]⟩

private def handles : Block Entry :=
  ⟨"release", some (Resource.labels .file), [9, 0],
    [(("@11:1", .unit 1), 0), (("@12:1", .drop 0 [1]), 1),
    (("@13:1", .drop 0 []), 2), (("@14:1", .ret 1), 3)]⟩

def direct : Inventory := ⟨TypedDrop.Fixture.decoded.scope, [provider, app]⟩
def field : Inventory := ⟨FieldDrop.Fixture.decoded.scope, [handles]⟩
private def directExact := compareSites directLines []
private def fieldExact := compareSites fieldLines
private def directCheck := directExact (fixture release)
private def fieldCheck := fieldExact originalClaims originalGraph

theorem original :
    gate directScope directLines direct directCheck = some true ∧
    gate fieldScope fieldLines field fieldCheck = some true := by
  decide +kernel

-- A missing return or unit is invisible to both effect projections.
-- Keep the surviving ordinals unchanged, including the two field drops.
theorem missing_instruction :
    let noReturn := { direct with bodies := [provider, { app with code := app.code.take 1 }] }
    let noUnit := { field with bodies := [{ handles with code := handles.code.tail }] }
    directCheck noReturn = true ∧ fieldCheck noUnit = true ∧
    gate directScope directLines noReturn directCheck = none ∧
    gate fieldScope fieldLines noUnit fieldCheck = none := by
  decide +kernel

private def changeSites (f : List Site → List Site) : Graph :=
  { originalGraph with nodes := originalGraph.nodes.map fun n =>
    match n.body with
    | .defined sig decl sites => { n with body := .defined sig decl (f sites) }
    | _ => n }

-- Even coordinated omissions in the candidate, graph and retained claim
-- cannot remove the field instruction from the independent scan.
theorem common_omission :
    let missing := { field with bodies := [{ handles with code := handles.code.eraseIdx 1 }] }
    let graph := changeSites List.tail
    let check := fieldExact originalClaims.tail graph
    check missing = true ∧ checkEffects graph FieldDrop.Fixture.rows = true ∧
    gate fieldScope fieldLines missing check = none := by
  decide +kernel

-- The reviewed counterexample changes the whole drop at @13:1 from
-- ordinal 2 to 4 everywhere. The four actual rows have indices 0 through 3.
theorem out_of_body_ordinal :
    let code := handles.code.set 2 (("@13:1", .drop 0 []), 4)
    let late := { field with bodies := [{ handles with code }] }
    let cs := originalClaims.modify 1 fun c => { c with drop := { c.drop with ordinal := 4 } }
    let graph := changeSites fun sites => sites.modify 1 fun s => { s with ordinal := 4 }
    let check := fieldExact cs graph
    check late = true ∧ checkEffects graph FieldDrop.Fixture.rows = true ∧
    check field = false ∧ gate fieldScope fieldLines late check = none := by
  decide +kernel

-- Keeping all the same ordinals is insufficient if the table is reordered.
theorem order :
    let reversed := { direct with bodies := [app, provider] }
    let shuffled := { field with bodies := [{ handles with code := handles.code.reverse }] }
    directCheck reversed = true ∧
    gate directScope directLines reversed directCheck = none ∧
    gate fieldScope fieldLines shuffled fieldCheck = none := by
  decide +kernel

theorem wrong_scope :
    let wrongPrincipal := { direct.scope with principal := field.scope.principal }
    let wrongDigest := { field.scope with identity := direct.scope.identity }
    gate directScope directLines { direct with scope := wrongPrincipal } directCheck = none ∧
    gate fieldScope fieldLines { field with scope := wrongDigest } fieldCheck = none := by
  decide +kernel

theorem graph_refusal :
    let self := directExact (fixture ⟨direct.scope, app.name, .function⟩)
    gate directScope directLines direct self = some false ∧
    gate fieldScope fieldLines field (fieldExact originalClaims.tail originalGraph) =
      some false := by
  decide +kernel

end Fixture
end Vva.UnitEffects.Coverage
