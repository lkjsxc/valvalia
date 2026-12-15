import ScopedDeclarations

/-!
Drop correspondence for the measured standalone velvalia IR layouts.
Start at the physical instruction, before L1 erases the place. A complete
cleanup table alone does not tell us which entry that instruction uses.
The same scoped check supplies the owner, exact action, alias resolution,
type row and unique cleanup body. No supplied effect row selects a type.

The stored checker supplies well-typed input. The authorized pin, stable
private file, hashing and faithful quotation remain external. This reader
covers unconditional root and single-field drops in the measured fragment.
An L1 trace is static evidence, with no claim about execution or liveness.
-/
namespace Vva.UnitEffects.Coverage

/-- A successful scan fixes even operands that disappear in the graph.
The independently checked scope is separate from this list equality. -/
theorem Covered.bodies_eq {lines : List String} {c d : Inventory}
    (left : Covered lines c) (right : Covered lines d) : c.bodies = d.bodies := by
  obtain ⟨raw, read, len, cover⟩ := left
  obtain ⟨_, other, size, matchBody⟩ := right
  cases Option.some.inj (read.symm.trans other)
  apply List.ext_getElem (len.trans size.symm)
  intro i ci di
  have bound : i < raw.length := len ▸ ci
  have hit := List.getElem?_eq_getElem bound
  obtain ⟨⟨_, _, _, xs⟩, x, xn, xd, xl, xc, xcAt⟩ := cover i _ hit
  obtain ⟨⟨_, _, _, ys⟩, y, yn, yd, yl, yc, ycAt⟩ := matchBody i _ hit
  rw [Option.some.inj ((List.getElem?_eq_getElem ci).symm.trans x),
    Option.some.inj ((List.getElem?_eq_getElem di).symm.trans y)]
  rw [Block.mk.injEq]
  refine ⟨xn.trans yn.symm, xd.trans yd.symm, xl.trans yl.symm, ?_⟩
  apply List.ext_getElem (xc.trans yc.symm)
  intro j xj yj
  have inside : j < raw[i].code.length := xc ▸ xj
  have slot := List.getElem?_eq_getElem inside
  obtain ⟨_, a, pa⟩ := xcAt j _ slot
  obtain ⟨_, b, pb⟩ := ycAt j _ slot
  cases Option.some.inj (pa.symm.trans pb)
  exact Option.some.inj ((List.getElem?_eq_getElem xj).symm.trans
    (a.trans (b.symm.trans (List.getElem?_eq_getElem yj))))

end Vva.UnitEffects.Coverage

namespace Vva.UnitEffects.Scoped
open Coverage

/-- Keep the local index and the optional field position even when siblings
have the same type. The selected type index is relative to this layout. -/
def Place (types : List String) (f : Framing.Function) (root : Nat)
    (field : Option Nat) (k : Nat) : Prop :=
  ∃ name i row, f.locals[root]? = some (name, i) ∧ types[i]? = some row ∧
    match field with
    | none => k = i
    | some j => ∃ fs, cleanupType row = some (.record fs) ∧ fs[j]? = some k

variable {types : List String} {f : Framing.Function} {root i j k : Nat} {field : Option Nat}

theorem place_type (selected : dropIndex types f.block.locals root field = some k) :
    Place types f root field k ∧ ∃ row, types[k]? = some row := by
  obtain ⟨idx, localType, rest⟩ := Option.bind_eq_some.mp selected
  obtain ⟨row, ty, choice⟩ := Option.bind_eq_some.mp rest
  change (f.locals.map Prod.snd)[root]? = some idx at localType
  rw [List.getElem?_map] at localType
  obtain ⟨⟨name, n⟩, pos, rfl⟩ := Option.map_eq_some'.mp localType
  cases field with
  | none =>
    cases Option.some.inj choice
    exact ⟨⟨name, n, row, pos, ty, rfl⟩, row, ty⟩
  | some j =>
    obtain ⟨t, read, check⟩ := Option.bind_eq_some.mp choice
    cases t with
    | leaf _ => contradiction
    | record fs =>
      obtain ⟨p, atField, checked⟩ := Option.bind_eq_some.mp check
      obtain ⟨_, guardOk, result⟩ := Option.bind_eq_some.mp checked
      cases Option.some.inj result
      have inside : k < types.length := by
        unfold guard at guardOk
        split at guardOk <;> first | assumption | contradiction
      exact ⟨⟨name, n, row, pos, ty, fs, read, atField⟩, _, List.getElem?_eq_getElem inside⟩

variable {pin : UnitKey} {text line loc : String} {l : Framing.Layout}
  {c : Inventory} {cs : List FieldDrop.Claim} {ds : List Decl} {g : Graph} {a : Assignment}

/-- The site reference may be an alias. Every reference at this drop must
resolve to the unique node for the selected type slot. Its body is fixed
by Cleanup.Bound.shape, including the empty destructor list. -/
theorem drop (m : Framing.Measured pin l) (h : check pin text c cs ds g a = true)
    (fn : l.functions[i]? = some f) (slot : f.code[j]? = some line)
    (op : parseLine (l.functions.map Framing.Function.name) line = some (loc, .drop root field)) :
    (linesOf text)[(l.beforeCode i f).length + j]? = some line ∧
    ∃ d n ref k row child,
      Bound pin l.types (l.functions.map Framing.Function.name) ds g i f.block d n ∧
      dropIndex l.types f.block.locals root field = some k ∧ Place l.types f root field k ∧
      TypedDrop.DropsAt n j false ref ∧ (.cleanup, ref) ∈ n.edges ∧
      (∀ other, TypedDrop.DropsAt n j false other → other = ref) ∧
      g.resolve ref = some (Cleanup.key pin k) ∧ Resolves g ref child ∧
      (linesOf text)[k + 2]? = some row ∧ Cleanup.Bound pin l.types g k row child := by
  obtain ⟨d, n, sites, owner, body, forward, _⟩ := actions m h fn
  obtain ⟨physical, _, _, parsed, atSite⟩ := forward j line slot
  cases Option.some.inj (parsed.symm.trans op)
  obtain ⟨ref, k, single, selected, resolved⟩ := atSite
  obtain ⟨place, ty, pos⟩ := place_type (f := f) selected
  have site : TypedDrop.DropsAt n j false ref := by
    have hit : (⟨j, .drop ref⟩ : Site) ∈ Sites.atOrdinal sites j := by
      rw [single]
      exact List.mem_cons_self
    exact ⟨_, _, _, body, (List.mem_filter.mp hit).1⟩
  have shape := (measured m h).2.1.shape
  obtain ⟨_, ⟨child, _, reaches, _, _⟩, _⟩ :=
    (shape.nodes n owner.present).2.1 (.cleanup, ref) (List.mem_append_left _ site.edge)
  have key : child.key = Cleanup.key pin k :=
    (Prod.mk.inj (unique_key shape.unique.2.2.1 reaches.2 (resolve_found resolved) rfl)).2
  obtain ⟨idx, row, actual, bound⟩ :=
    (cleanups m h).2 child reaches.1 (by rw [key]; rfl)
  cases bound.index k ty pos key.symm
  refine ⟨physical, d, n, ref, k, row, child, owner, selected, place, site, site.edge,
    ?_, resolved, reaches, actual, bound⟩
  rintro other ⟨_, _, _, eq, member⟩
  rw [body] at eq
  cases eq
  have hit : (⟨j, .drop other⟩ : Site) ∈ Sites.atOrdinal sites j :=
    List.mem_filter.mpr ⟨member, by simp⟩
  rw [single, List.mem_singleton] at hit
  cases hit
  rfl

private theorem shape_at {n : Node} {row : String} {ty : FieldDrop.Ty}
    (bound : Cleanup.Bound pin types g k row n) (decoded : types[k]?.bind cleanupType = some ty) :
    Cleanup.Matches pin g ty n.body := by
  obtain ⟨t, read, shape⟩ := bound.shape
  have parsed : types[k]?.bind cleanupType = some t :=
    Option.bind_eq_some.mpr ⟨row, bound.slot, read⟩
  cases Option.some.inj (parsed.symm.trans decoded)
  exact shape

namespace Fixture
open Pinned.Fixture

/-- The drop in provider::release is instruction zero at @8. Its local is
owned, type 7. Recover the exact File body for any passing descriptor,
including descriptors that reorder the nodes or use a cleanup alias. -/
theorem direct_drop (h : check directPin directText c cs ds g a = true) :
    (linesOf directText)[14]? = some "@8 drop 0" ∧
    (linesOf directText)[12]? = some "local \"owned\" 7 let" ∧
    (linesOf directText)[9]? = some "type \"File\" file" ∧
    ∃ owner ref child, g.node provider.key = some owner ∧
      (∀ r, TypedDrop.DropsAt owner 0 false r ↔ r = ref) ∧
      g.resolve ref = some (Cleanup.key directPin 7) ∧ Resolves g ref child ∧
      g.node (Cleanup.key directPin 7) = some child ∧
      child.key = Cleanup.key directPin 7 ∧ child.body = .cleanup [] (.resource .file) := by
  let f := Framing.direct.functions[0]
  obtain ⟨line, d, n, ref, k, row, child, owner, selected, _, site, _, only,
      resolved, reaches, physical, bound⟩ :=
    drop Framing.originals.1 h (i := 0) (f := f) (j := 0) (line := "@8 drop 0")
      (loc := "@8") (root := 0) (field := none) rfl rfl rfl
  have slot : some 7 = some k := selected
  cases Option.some.inj slot
  have ty : some "type \"File\" file" = some row := bound.slot
  cases Option.some.inj ty
  have shape := shape_at bound (ty := .leaf .file) rfl
  have key : d.key = provider.key := owner.key
  refine ⟨line, ?_, physical, n, ref, child, key ▸ owner.found,
    fun r => ⟨only r, fun eq => eq.symm ▸ site⟩, resolved, reaches,
    bound.found, bound.target, shape⟩
  rw [(measured Framing.originals.1 h).1]
  rfl

/-- A mismatched target or cleanup body cannot be repaired by changing
the supplied inventory, declaration list, claims or effect assignment. -/
theorem mismatch {n : Node} {ref : Id} (owner : g.node provider.key = some n)
    (site : TypedDrop.DropsAt n 0 false ref)
    (bad : g.resolve ref ≠ some (Cleanup.key directPin 7) ∨
      ¬ ∃ child, g.node (Cleanup.key directPin 7) = some child ∧
        child.body = .cleanup [] (.resource .file)) :
    check directPin directText c cs ds g a = false := by
  cases ok : check directPin directText c cs ds g a with
  | false => rfl
  | true =>
    obtain ⟨_, _, _, _, _, child, found, only, resolved, _, node, _, body⟩ := direct_drop ok
    cases Option.some.inj (found.symm.trans owner)
    cases (only ref).mp site
    rcases bad with wrong | wrong
    · exact False.elim (wrong resolved)
    · exact False.elim (wrong ⟨child, node, body⟩)

/-- Compose the measured call and drop at the same provider node. Even
with different aliases at both sites, the closed L1 path contributes
file_close to the caller's effective host row. -/
theorem direct_path (h : check directPin directText c cs ds g a = true) :
    (linesOf directText)[22]? = some "@18 call 1 0 0" ∧
    (linesOf directText)[14]? = some "@8 drop 0" ∧
    ∃ caller owner child callRef dropRef,
      caller.key = app.key ∧ Direct.CallsAt caller 0 callRef ∧ Resolves g callRef owner ∧
      owner.key = provider.key ∧ TypedDrop.DropsAt owner 0 false dropRef ∧
      Resolves g dropRef child ∧ child.key = Cleanup.key directPin 7 ∧
      child.body = .cleanup [] (.resource .file) ∧ Trace g false caller (Resource.labels .file) ∧
      ∃ r, (caller.key, r) ∈ a ∧ Included (Resource.labels .file) (host (caller.summary r).effects) := by
  let f := Framing.direct.functions[1]
  obtain ⟨line, _, _, d, owner, _, name, _, _, _, bound, caller, present, appKey,
      callRef, callSite, edge, target⟩ :=
    call Framing.originals.1 h (i := 1) (f := f) (j := 0) (line := "@18 call 1 0 0")
      (loc := "@18") (dst := 1) (k := 0) (arg := 0) (name := "provider::release") rfl rfl rfl
  obtain ⟨dropLine, _, _, other, dropRef, child, found, only, _, reached, _, key, file⟩ :=
    direct_drop h
  have id : d.key = provider.key := by
    rw [bound.key, Framing.Function.block]
    simp only [name]
    rfl
  rw [← id, bound.found] at found
  cases Option.some.inj found
  have site := (only dropRef).mpr rfl
  have walk : Trace g false caller (Resource.labels .file) := by
    refine .descend present edge target (.descend target.1 site.edge reached
      (.emit reached.1 ?_ rfl))
    unfold Node.immediate
    rw [file]
    exact List.mem_cons_self
  have valid := (measured Framing.originals.1 h).2.1
  obtain ⟨r, row, _⟩ := valid.closed.nodes caller present
  exact ⟨line, dropLine, caller, owner, child, callRef, dropRef, appKey, callSite, target,
    bound.target.trans id, site, reached, key, file, walk, r, row,
    walk_effects_bounded valid.shape valid.closed walk row⟩

/-- Recover the retained operands before erasure from the same measured
file. A change to field 0 fails even when the candidate and claim agree
and the graph stays identical. -/
theorem field_claims (h : check fieldPin fieldText c cs ds g a = true) :
    c = Coverage.Fixture.field ∧
    cs.map FieldDrop.Claim.drop = [⟨1, false, 0, some 1⟩, ⟨2, false, 0, none⟩] := by
  obtain ⟨_, scope, covered, _, _, d, read, ok⟩ := Pinned.accepted (accepted h).1
  have same : c = Coverage.Fixture.field := by
    have bodies := covered.bodies_eq (Pinned.accepted Pinned.Fixture.original.2).2.2.1
    cases c
    exact congr (congrArg Inventory.mk scope) bodies
  rw [same] at read
  cases Option.some.inj (read.symm.trans Pinned.Fixture.extraction.2)
  exact ⟨same, ok.2.1⟩

/-- The projected drop and edge 1 of the whole record reach the same File
node, even though field 0 also has type 7. These static edges say nothing
about the number of dynamic closes. -/
theorem field_drop (h : check fieldPin fieldText c cs ds g a = true) :
    (linesOf fieldText)[17]? = some "@12:1 drop 0 field 1" ∧
    (linesOf fieldText)[18]? = some "@13:1 drop 0" ∧
    ∃ owner parent child act whole edge,
      owner ∈ g.nodes ∧ owner.key = handles.key ∧
      TypedDrop.DropsAt owner 1 false act ∧ TypedDrop.DropsAt owner 2 false whole ∧
      Resolves g whole parent ∧ parent.key = Cleanup.key fieldPin 9 ∧
      parent.edges[1]? = some (.cleanup, edge) ∧ Resolves g act child ∧ Resolves g edge child ∧
      child.key = Cleanup.key fieldPin 7 ∧ child.body = .cleanup [] (.resource .file) := by
  let f := Framing.field.functions[0]
  obtain ⟨proj, _, owner, act, k, _, child, b, selected, _, site, _, _, _, reach, _, bound⟩ :=
    drop Framing.originals.2 h (i := 0) (f := f) (j := 1) (line := "@12:1 drop 0 field 1")
      (loc := "@12:1") (root := 0) (field := some 1) rfl rfl rfl
  obtain ⟨all, _, other, whole, idx, _, parent, o, sel, _, move, _, _, _, agg, _, record⟩ :=
    drop Framing.originals.2 h (i := 0) (f := f) (j := 2) (line := "@13:1 drop 0")
      (loc := "@13:1") (root := 0) (field := none) rfl rfl rfl
  have same := b.only other o.present (o.target.trans (o.key.trans b.key.symm))
  subst other
  have seven : some 7 = some k := selected
  have nine : some 9 = some idx := sel
  cases Option.some.inj seven
  cases Option.some.inj nine
  have file := shape_at bound (ty := .leaf .file) rfl
  obtain ⟨refs, body, targets⟩ := shape_at record (ty := .record [7, 7, 8]) rfl
  have hit := congrArg (fun xs => xs[1]?) targets
  simp only [List.getElem?_map] at hit
  cases pos : refs[1]? with
  | none => rw [pos] at hit; cases hit
  | some ref =>
    rw [pos] at hit
    have resolved : g.resolve ref = some (Cleanup.key fieldPin 7) := Option.some.inj hit
    refine ⟨proj, all, owner, parent, child, act, whole, ref, b.present, b.target.trans b.key, site, move,
      agg, record.target, ?_, reach, ⟨reach.1, ?_⟩, bound.target, file⟩
    · simp [Node.edges, body, Shape.children, List.getElem?_map, pos]
    · rw [bound.target]
      exact resolve_found resolved

end Fixture
end Vva.UnitEffects.Scoped
