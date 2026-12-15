import UnitEffects
import UnitEffectsCheck
import TypedDropRefinement

/-!
One function drops whole records or follows ordered paths through nested
records. An independent decoder supplies the checked artifact's scope, owner,
ordered local and type tables (including field order), and every Drop/DropIf
in body order, numbered from zero among *all* instructions. Include dormant
sites. Reject destructors, other places and unsupported field types. The
graph covers that same domain.

L1 retains a cleanup reference but erases the place. An untrusted claim must
therefore retain the operand before erasure. Compare it to the decoded operand
and its erasure to the actual graph inventory. This proves correspondence of
the supplied data, not decoding, authentication, ownership, or execution.
Require L1 separately on this same graph for unique aliases and effect closure.
-/
namespace Vva.UnitEffects.FieldDrop

inductive Leaf where
  | scalar | file | readFile
  deriving DecidableEq

def Leaf.shape : Leaf → Shape
  | .scalar => .scalar
  | .file => .resource .file
  | .readFile => .resource .readFile

inductive Ty where
  | leaf (kind : Leaf)
  | record (fields : List Nat)
  deriving DecidableEq

structure Drop where
  ordinal : Nat
  conditional : Bool
  root : Nat
  path : List Nat
  deriving DecidableEq

structure Decoded where
  scope : UnitKey
  owner : String
  locals : List Nat
  types : List Ty
  drops : List Drop

def Decoded.function (d : Decoded) : Id := ⟨d.scope, d.owner, .function⟩
def Decoded.key (d : Decoded) (i : Nat) : Id := ⟨d.scope, "t" ++ toString i, .cleanup⟩

structure Claim where
  drop : Drop
  ref : Id

def Claim.erase (owner : Id) (c : Claim) : TypedDrop.Entry :=
  ⟨(owner, c.drop.ordinal), c.drop.conditional, c.ref⟩

-- The type inventory and the site check use the same ordered body comparison.
def Matches (key : Nat → Id) (g : Graph) (t : Ty) (body : Body) : Prop :=
  match t with
  | .leaf p => body = .cleanup [] p.shape
  | .record fs => ∃ refs, body = .cleanup [] (.struct refs) ∧
      refs.map g.resolve = fs.map (some ∘ key)

def fits (key : Nat → Id) (g : Graph) : Ty → Body → Bool
  | .leaf .scalar, .cleanup [] .scalar
  | .leaf .file, .cleanup [] (.resource .file)
  | .leaf .readFile, .cleanup [] (.resource .readFile) => true
  | .record fs, .cleanup [] (.struct refs) =>
    decide (refs.map g.resolve = fs.map (some ∘ key))
  | _, _ => false

theorem fits_sound {key : Nat → Id} {g : Graph} {t : Ty} {body : Body} (h : fits key g t body = true) :
    Matches key g t body := by
  unfold fits at h
  split at h
  · rfl
  · rfl
  · rfl
  · exact ⟨_, rfl, of_decide_eq_true h⟩
  · contradiction

/-- Index into the actual edge list before resolving the selected alias.
The empty destructor list makes the field and edge ordinals coincide. -/
theorem Matches.edge {key : Nat → Id} {g : Graph} {parent : Node} {fs : List Nat} {j k : Nat}
    (h : Matches key g (.record fs) parent.body) (slot : fs[j]? = some k) :
    ∃ ref, parent.edges[j]? = some (.cleanup, ref) ∧ g.resolve ref = some (key k) := by
  obtain ⟨refs, body, keys⟩ := h
  have atIndex := congrArg (fun xs => xs[j]?) keys
  simp only [List.getElem?_map, slot] at atIndex
  cases pos : refs[j]? with
  | none => rw [pos] at atIndex; contradiction
  | some ref =>
    rw [pos] at atIndex
    refine ⟨ref, ?_, Option.some.inj atIndex⟩
    simp [Node.edges, body, Shape.children, List.getElem?_map, pos]

/-- The site check visits the body of every selected slot, including
intermediate records and the endpoint. It never follows a graph-supplied
index to choose the next type. -/
def Decoded.read (d : Decoded) (g : Graph) (i : Nat) : Option Ty :=
  match d.types[i]?, g.node (d.key i) with
  | some t, some n => if fits d.key g t n.body then some t else none
  | _, _ => none

theorem Decoded.read_sound {d : Decoded} {g : Graph} {i : Nat} {t : Ty}
    (h : d.read g i = some t) :
    d.types[i]? = some t ∧ ∃ n, g.node (d.key i) = some n ∧ Matches d.key g t n.body := by
  unfold Decoded.read at h
  split at h
  · split at h
    · cases Option.some.inj h
      exact ⟨by assumption, _, by assumption, fits_sound (by assumption)⟩
    · contradiction
  · contradiction

/-- Check every immediate child, including siblings never projected. -/
def Aggregate (d : Decoded) (g : Graph) (parent : Node) (fs : List Nat) :=
  fits d.key g (.record fs) parent.body = true ∧ ∀ k ∈ fs, (d.read g k).isSome = true

instance (d : Decoded) (g : Graph) (parent : Node) (fs : List Nat) :
    Decidable (Aggregate d g parent fs) := by
  unfold Aggregate
  infer_instance

/-- Both the measured rows and the typed inventory follow the path from
the local outwards. Even an empty suffix requires a real type slot. -/
def select (read : Nat → Option Ty) (i : Nat) : List Nat → Option Nat
  | [] => (read i).map fun _ => i
  | j :: rest => do
    let .record fs ← read i | none
    select read (← fs[j]?) rest

private def fields : Ty → Option (List Nat)
  | .record fs => some fs
  | .leaf _ => none

def Exact (d : Decoded) (cs : List Claim) (g : Graph) :=
  (d.drops.map Drop.ordinal).Nodup ∧ cs.map Claim.drop = d.drops ∧
  cs.map (Claim.erase d.function) = TypedDrop.inventory g ∧
  ∀ c ∈ cs, ∃ i ∈ d.locals[c.drop.root]?, ∃ fs ∈ d.types[i]?.bind fields,
    ∃ parent ∈ g.node (d.key i), Aggregate d g parent fs ∧
      ∃ k ∈ select (d.read g) i c.drop.path, g.resolve c.ref = some (d.key k)

instance (d : Decoded) (cs : List Claim) (g : Graph) : Decidable (Exact d cs g) := by
  unfold Exact
  infer_instance

variable {d : Decoded} {cs : List Claim} {g : Graph} {s : Drop} {c : Claim}
  {parent : Node} {fs : List Nat} {j k : Nat}

/-- Equality of place follows from the ordinal, even if sibling keys coincide. -/
theorem Exact.preserves_place (h : Exact d cs g) (member : s ∈ d.drops)
    (claim : c ∈ cs) (same : c.drop.ordinal = s.ordinal) : c.drop = s := by
  have hit : c.drop ∈ d.drops := h.2.1 ▸ List.mem_map_of_mem claim
  exact unique_key h.1 hit member same

/-- The j-th actual L1 edge, including alias resolution, for any field. -/
theorem Aggregate.child (h : Aggregate d g parent fs) (slot : fs[j]? = some k) :
    ∃ ref child t, parent.edges[j]? = some (.cleanup, ref) ∧
      g.resolve ref = some (d.key k) ∧ g.node (d.key k) = some child ∧
      Resolves g ref child ∧ child.key = d.key k ∧ d.types[k]? = some t ∧
      Matches d.key g t child.body := by
  obtain ⟨ref, indexed, resolved⟩ := (fits_sound h.1).edge (parent := parent) slot
  have read := (Option.some_get (h.2 k (List.mem_of_getElem? slot))).symm
  obtain ⟨ty, child, found, body⟩ := Decoded.read_sound read
  obtain ⟨inside, key⟩ := node_found found
  refine ⟨ref, child, _, indexed, resolved, found, ⟨inside, ?_⟩, key, ty, body⟩
  rw [key]
  exact resolve_found resolved

/-- Recover the checked root type and field table for either kind of drop.
The actual graph site must target the whole record or the indexed field. -/
theorem Exact.site (h : Exact d cs g) (member : s ∈ d.drops) :
    ∃ c ∈ cs, c.drop = s ∧ ∃ n ∈ g.nodes, n.key = d.function ∧
    TypedDrop.DropsAt n s.ordinal s.conditional c.ref ∧ (.cleanup, c.ref) ∈ n.edges ∧
    ∃ i fs parent k, d.locals[s.root]? = some i ∧ d.types[i]? = some (.record fs) ∧
      g.node (d.key i) = some parent ∧ Aggregate d g parent fs ∧
      select (d.read g) i s.path = some k ∧ g.resolve c.ref = some (d.key k) := by
  rw [← h.2.1] at member
  obtain ⟨c, claim, same⟩ := List.mem_map.mp member
  have erased : Claim.erase d.function c ∈ TypedDrop.inventory g := by
    rw [← h.2.2.1]
    exact List.mem_map_of_mem claim
  obtain ⟨n, present, entry⟩ := List.mem_flatMap.mp erased
  obtain ⟨key, site⟩ := TypedDrop.site_of_entry entry
  obtain ⟨i, root, fs, record, parent, found, agg, k, selected, target⟩ := h.2.2.2 c claim
  subst s
  refine ⟨c, claim, rfl, n, present, key, site, site.edge, i, fs, parent, k,
    root, ?_, found, agg, selected, target⟩
  cases ty : d.types[i]? with
  | none => rw [ty] at record; contradiction
  | some t =>
    rw [ty] at record
    cases t with
    | leaf _ => contradiction
    | record xs => cases Option.some.inj record; rfl

/-- A whole drop reaches the aggregate itself. Apply Aggregate.child to
any slot, including those not named by an explicit field drop. -/
theorem Exact.whole (h : Exact d cs g) (member : s ∈ d.drops) (whole : s.path = []) :
    ∃ c ∈ cs, c.drop = s ∧ ∃ n ∈ g.nodes, n.key = d.function ∧
    TypedDrop.DropsAt n s.ordinal s.conditional c.ref ∧ (.cleanup, c.ref) ∈ n.edges ∧
    ∃ i fs parent, d.locals[s.root]? = some i ∧ d.types[i]? = some (.record fs) ∧
      g.resolve c.ref = some (d.key i) ∧ g.node (d.key i) = some parent ∧
      Resolves g c.ref parent ∧ parent.key = d.key i ∧ Aggregate d g parent fs := by
  obtain ⟨c, claim, same, n, present, key, site, edge, i, fs, parent, k, root, record,
    found, agg, selected, target⟩ := h.site member
  rw [whole, select] at selected
  obtain ⟨_, _, rfl⟩ := Option.map_eq_some'.mp selected
  obtain ⟨inside, parentKey⟩ := node_found found
  refine ⟨c, claim, same, n, present, key, site, edge, i, fs, parent, root, record,
    target, found, ⟨inside, ?_⟩, parentKey, agg⟩
  rw [parentKey]
  exact resolve_found target

/-- The projected action and the j-th aggregate edge can use different raw
aliases. Both lead to the very same typed cleanup node. -/
theorem Exact.projected (h : Exact d cs g) (member : s ∈ d.drops) (proj : s.path = [j]) :
    ∃ c ∈ cs, c.drop = s ∧ ∃ n ∈ g.nodes, n.key = d.function ∧
    TypedDrop.DropsAt n s.ordinal s.conditional c.ref ∧ (.cleanup, c.ref) ∈ n.edges ∧
    ∃ i fs k parent ref child t, d.locals[s.root]? = some i ∧
      d.types[i]? = some (.record fs) ∧ fs[j]? = some k ∧ d.types[k]? = some t ∧
      g.node (d.key i) = some parent ∧ parent.edges[j]? = some (.cleanup, ref) ∧
      g.resolve c.ref = some (d.key k) ∧ g.resolve ref = some (d.key k) ∧
      g.node (d.key k) = some child ∧
      Resolves g c.ref child ∧ Resolves g ref child ∧ child.key = d.key k ∧
      Matches d.key g t child.body := by
  obtain ⟨c, claim, same, n, present, key, site, edge, i, fs, parent, k, root, record,
    found, agg, selected, target⟩ := h.site member
  rw [proj, select] at selected
  obtain ⟨t, read, tail⟩ := Option.bind_eq_some.mp selected
  cases Option.some.inj ((Decoded.read_sound read).1.symm.trans record)
  obtain ⟨idx, slot, hit⟩ := Option.bind_eq_some.mp tail
  rw [select] at hit
  obtain ⟨_, _, rfl⟩ := Option.map_eq_some'.mp hit
  obtain ⟨ref, child, p, indexed, resolved, node, reached, childKey, ty, body⟩ := agg.child slot
  refine ⟨c, claim, same, n, present, key, site, edge, i, fs, idx, parent, ref, child, p,
    root, record, slot, ty, found, indexed, target, resolved, node, ⟨reached.1, ?_⟩,
    reached, childKey, body⟩
  rw [childKey]
  exact resolve_found target

namespace Fixture

/-! Run `velvalia check formal/fixtures/field-drop.vvair` to check the pinned
input. In release, unit precedes both drops.
Instruction 1 (@12:1) drops the right File. Instruction 2 (@13:1) drops the
record. Its static cleanup includes both File positions and the ReadFile.
The digest label and t-index keys are local conventions. -/
private def scope : UnitKey :=
  ⟨"fixture/field-drop.vvair",
   "sha256:0855b02dee581d36648cfd52d23f0d59e84039f59f98aa4574a206f8dafc3d15"⟩

def decoded : Decoded :=
  ⟨scope, "release", [9, 0],
    [.leaf .scalar, .leaf .scalar, .leaf .scalar, .leaf .scalar, .leaf .scalar,
     .leaf .scalar, .leaf .scalar, .leaf .file, .leaf .readFile, .record [7, 7, 8]],
    [⟨1, false, 0, [1]⟩, ⟨2, false, 0, []⟩]⟩

private def owner : Id := ⟨scope, "release", .function⟩
private def ty (i : Nat) : Id := ⟨scope, "t" ++ toString i, .cleanup⟩
private def closeRow : Row := [.close "file_close" (by decide +kernel)]

private def claims (j : Nat) (ref : Id) : List Claim :=
  [⟨⟨1, false, 0, [j]⟩, ref⟩, ⟨⟨2, false, 0, []⟩, ty 9⟩]

private def refs := [ty 7, ty 7, ty 8]
private def file : Body := .cleanup [] (.resource .file)
private def readFile : Body := .cleanup [] (.resource .readFile)

private def graph (target : Id) (children : List Id) (files input : Body) : Graph :=
  initial ([
    ⟨owner, .defined "(t9:Handles)->t0:()" (some closeRow)
      [⟨1, .drop target⟩, ⟨2, .drop (ty 9)⟩]⟩] ++
    ((List.range 7).map fun i => ⟨ty i, .cleanup [] .scalar⟩) ++
    [⟨ty 7, files⟩, ⟨ty 8, input⟩, ⟨ty 9, .cleanup [] (.struct children)⟩])

def rows : Assignment :=
  [(owner, closeRow)] ++ ((List.range 7).map fun i => (ty i, [])) ++
    [(ty 7, closeRow), (ty 8, closeRow), (ty 9, closeRow)]

def originalGraph := graph (ty 7) refs file readFile
def originalClaims := claims 1 (ty 7)

theorem original :
    Exact decoded originalClaims originalGraph ∧ checkEffects originalGraph rows = true := by
  decide +kernel

private def withField (j : Nat) : Decoded :=
  { decoded with drops := [⟨1, false, 0, [j]⟩, ⟨2, false, 0, []⟩] }

/-- Same-type siblings have identical erasures. A consistent change of both
inputs passes, so an independent decoding is essential. -/
theorem swapped_index :
    (claims 0 (ty 7)).map (Claim.erase owner) = (claims 1 (ty 7)).map (Claim.erase owner) ∧
    ¬ Exact decoded (claims 0 (ty 7)) originalGraph ∧
    ¬ Exact (withField 0) (claims 1 (ty 7)) originalGraph ∧
    Exact (withField 0) (claims 0 (ty 7)) originalGraph ∧
    ¬ Exact (withField 3) (claims 3 (ty 7)) originalGraph := by
  decide +kernel

theorem wrong_resource :
    let selected := graph (ty 7) refs readFile readFile
    let sibling := graph (ty 7) refs file file
    ¬ Exact decoded (claims 1 (ty 7)) selected ∧ checkEffects selected rows = true ∧
    ¬ Exact decoded (claims 1 (ty 7)) sibling ∧ checkEffects sibling rows = true := by
  decide +kernel

theorem wrong_target :
    let changed := graph (ty 8) refs file readFile
    ¬ Exact decoded (claims 1 (ty 8)) changed ∧ checkEffects changed rows = true ∧
    ¬ Exact decoded (claims 1 (ty 7)) changed ∧
    Exact (withField 2) (claims 2 (ty 8)) changed := by
  decide +kernel

theorem child_order :
    let swapped := graph (ty 7) [ty 8, ty 7, ty 7] file readFile
    let omitted := graph (ty 7) [ty 7, ty 8] file readFile
    ¬ Exact decoded (claims 1 (ty 7)) swapped ∧ checkEffects swapped rows = true ∧
    ¬ Exact decoded (claims 1 (ty 7)) omitted ∧ checkEffects omitted rows = true := by
  decide +kernel

private def aliased (k : Nat) : Graph :=
  let ref : Id := ⟨scope, "right", .cleanup⟩
  let g := graph (ty 7) [ty 7, ref, ty 8] file readFile
  { g with aliases := (ref, ty k) :: g.aliases }

theorem child_alias :
    Exact decoded (claims 1 (ty 7)) (aliased 7) ∧ checkEffects (aliased 7) rows = true ∧
    ¬ Exact decoded (claims 1 (ty 7)) (aliased 8) ∧ checkEffects (aliased 8) rows = true := by
  decide +kernel

theorem root_identity :
    let two := { decoded with locals := [9, 9] }
    let moved : List Claim := [⟨⟨1, false, 1, [1]⟩, ty 7⟩, ⟨⟨2, false, 0, []⟩, ty 9⟩]
    Exact two (claims 1 (ty 7)) originalGraph ∧ ¬ Exact two moved originalGraph ∧
    Exact { two with drops := moved.map Claim.drop } moved originalGraph ∧
    ¬ Exact { decoded with locals := [7, 0] } (claims 1 (ty 7)) originalGraph := by
  decide +kernel

end Fixture
end Vva.UnitEffects.FieldDrop
