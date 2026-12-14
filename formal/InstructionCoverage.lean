import Bundle
import UnitEffectsCheck
import CoverageInput
import DirectCallRefinement
import TypedDropRefinement
import FieldDropRefinement

/-!
Instruction coverage for two checked velvalia IR specimens. Run
`sh formal/check-direct-call-refinement.sh` with LEAN set to Lean 4.19.0.
The runner supplies CoverageInput, quoting all lines and the file digests.
The supplied principal and digest must belong to these same checked bytes.
File I/O, hashing, quotation, authentication, the correctness of the block
reader and the fixtures' type interpretations remain external premises.
Coverage starts at the blocks returned by readBodies. The bounded grammar
admits unit, return, one-argument direct calls and unconditional root or
single-field drops. Other rows fail. Require L1 separately on the same graph.
There is no claim of whole-graph correspondence or execution.
-/
namespace Vva.UnitEffects.Coverage

structure Block (α : Type) where
  name : String
  locals : List Nat
  code : List α
  deriving DecidableEq

private def readBlock (rows : List String) : Option (Block String) := do
  let header :: authority :: rest := rows | none
  let ["fn ", name, " 1 0"] := Input.splitChar '"' header | none
  let ["authority", _, op] := Input.words authority | none
  guard (op == "file_close" || op == "\"file_close\"")
  let (locals, code) := rest.span fun row => (Bundle.localType row).isSome
  return ⟨name, ← locals.mapM Bundle.localType, code⟩

def readBodies (lines : List String) : Option (List (Block String)) := do
  let table ← Bundle.parse lines
  table.bodies.mapM readBlock

inductive Op where
  | unit (dst : Nat)
  | ret (src : Nat)
  | call (dst index arg : Nat) (target : String)
  | drop (root : Nat) (field : Option Nat)
  deriving DecidableEq

abbrev Instruction := String × Op

private def number (s : String) := Input.decimal s.toList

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
    | ["drop", r] => pure (Op.drop (← number r) none)
    | ["drop", r, "field", i] => pure (Op.drop (← number r) (some (← number i)))
    | _ => none
  return (loc, op)

abbrev Entry := Instruction × Nat

structure Inventory where
  scope : UnitKey
  bodies : List (Block Entry)

-- Number every row, including failed parses. An unsupported instruction
-- cannot disappear or be supplied by the candidate as a matching failure.
private def scan (names : List String) (b : Block String) : Block (Option Instruction × Nat) :=
  ⟨b.name, b.locals, (b.code.map (parseLine names)).zipIdx⟩

private def claimed (b : Block Entry) : Block (Option Instruction × Nat) :=
  ⟨b.name, b.locals, b.code.map fun e => (some e.1, e.2)⟩

/-- None stops before the graph comparison. Some false records its refusal. -/
def gate (scope : UnitKey) (lines : List String) (c : Inventory)
    (compareGraph : Inventory → Bool) : Option Bool := do
  if c.scope = scope then
    let raw ← readBodies lines
    if c.bodies.map claimed = raw.map (scan (raw.map Block.name)) then
      return compareGraph c
    else none
  else none

/-- Reaching either graph verdict requires the exact scope, all bodies in
order, and exactly one successfully decoded entry at each body ordinal. -/
theorem coverage {scope : UnitKey} {lines : List String} {c : Inventory}
    {compareGraph : Inventory → Bool} {v : Bool}
    (h : gate scope lines c compareGraph = some v) :
    c.scope = scope ∧ compareGraph c = v ∧
    ∃ raw, readBodies lines = some raw ∧ c.bodies.length = raw.length ∧
      ∀ (i : Nat) (b : Block String), raw[i]? = some b → ∃ d : Block Entry,
        c.bodies[i]? = some d ∧
        d.name = b.name ∧ d.locals = b.locals ∧ d.code.length = b.code.length ∧
        ∀ (j : Nat) line, b.code[j]? = some line → ∃ ins,
          d.code[j]? = some (ins, j) ∧ parseLine (raw.map Block.name) line = some ins := by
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
    obtain ⟨name, locals, code⟩ := Block.mk.inj blocks
    refine ⟨d, rfl, name, locals, ?_, ?_⟩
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

/-! Project the same inventory into the existing Exact checks. Type tables
come from the fixtures. The direct artifact has only unprojected drops
and the field artifact has a single function. -/

private def calls (c : Inventory) : List Direct.Call :=
  c.bodies.flatMap fun b => b.code.filterMap fun
    | ((_, .call _ _ _ target), i) =>
      some ⟨⟨c.scope, b.name, .function⟩, i, ⟨c.scope, target, .function⟩⟩
    | _ => none

private def drops (b : Block Entry) : List FieldDrop.Drop :=
  b.code.filterMap fun
    | ((_, .drop root field), i) => some ⟨i, false, root, field⟩
    | _ => none

private def directExact (g : Graph) (c : Inventory) : Bool :=
  let ds := c.bodies.flatMap fun b =>
    (drops b).map fun d => (⟨b.name, d.ordinal, d.root, d.conditional⟩ : TypedDrop.Drop)
  let locals := c.bodies.map fun b => (b.name, b.locals)
  let d := { TypedDrop.Fixture.decoded with scope := c.scope, locals, drops := ds }
  c.bodies.all (fun b => (drops b).all fun s => s.field.isNone) &&
    decide (Direct.Exact (calls c) g ∧ TypedDrop.Exact d g)

private def fieldExact (cs : List FieldDrop.Claim) (g : Graph) (c : Inventory) : Bool :=
  match c.bodies with
  | [b] =>
    let d := { FieldDrop.Fixture.decoded with
      scope := c.scope, owner := b.name,
      locals := b.locals, drops := drops b }
    decide (Direct.Exact (calls c) g ∧ FieldDrop.Exact d cs g)
  | _ => false

namespace Fixture

open Direct.Fixture FieldDrop.Fixture

private def provider : Block Entry :=
  ⟨"provider::release", [7, 0],
    [(("@8", .drop 0 none), 0), (("@9", .unit 1), 1), (("@10", .ret 1), 2)]⟩

private def app : Block Entry :=
  ⟨"app::close", [7, 0],
    [(("@18", .call 1 0 0 "provider::release"), 0), (("@19", .ret 1), 1)]⟩

private def handles : Block Entry :=
  ⟨"release", [9, 0], [(("@11:1", .unit 1), 0), (("@12:1", .drop 0 (some 1)), 1),
    (("@13:1", .drop 0 none), 2), (("@14:1", .ret 1), 3)]⟩

private def direct : Inventory := ⟨TypedDrop.Fixture.decoded.scope, [provider, app]⟩
private def field : Inventory := ⟨FieldDrop.Fixture.decoded.scope, [handles]⟩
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
    let code := handles.code.set 2 (("@13:1", .drop 0 none), 4)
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
