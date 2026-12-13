import AncestryJoinSound

/-!
# Ancestry join file binding

An independent decoder for the closed `ANCESTRY_JOIN_1` packet grammar
(blueprint Section 9.1) and a binder that ties every decoded packet to the
complete quoted canonical IR of the same program:

* the packet context must equal the context derived here from the IR's own
  type and local tables (`contextOf`), not one the producer chose;
* the packet sites, in order, must equal the complete census of structured
  `if` joins of every function (`census`); functions with loops or other
  non-structured control refuse the whole file;
* every packet must pass `validateJoin`;
* a join whose predecessor edge is another join's `end` must consume that
  join's validated candidate exactly.

`bind_joins_sound` exports the conditional representation-preservation
theorem for every bound packet. It does not claim that production execution
produced the packets: file I/O and source-to-snapshot capture remain an
explicit bridge until proved.
-/

namespace Vva.AncestryJoin

/-! ## Tokens -/

abbrev Token := List Char

def isSpace (c : Char) : Bool := c == ' ' || c == '\t' || c == '\r' || c == '\n'

def flushToken (cur : Token) (acc : List Token) : List Token :=
  if cur.isEmpty then acc else cur.reverse :: acc

/-- Whitespace-separated tokens; a token opened by a double quote extends to
    the next double quote, so IR names such as `"&mut u8"` stay whole. -/
def tokenizeAux : List Char → Token → Bool → List Token → Option (List Token)
  | [], cur, false, acc => some (flushToken cur acc).reverse
  | [], _, true, _ => none
  | c :: cs, cur, true, acc =>
      if c == '"' then tokenizeAux cs (c :: cur) false acc
      else tokenizeAux cs (c :: cur) true acc
  | c :: cs, cur, false, acc =>
      if isSpace c then tokenizeAux cs [] false (flushToken cur acc)
      else if c == '"' then
        (if cur.isEmpty then tokenizeAux cs [c] true acc else none)
      else tokenizeAux cs (c :: cur) false acc

def tokenize (row : String) : Option (List Token) := tokenizeAux row.toList [] false []

def isComment (row : String) : Bool :=
  match row.toList with
  | '#' :: _ => true
  | _ => false

def tok (s : String) : Token := s.toList

/-! ## Packet grammar -/

abbrev Parser (α : Type) := List Token → Option (α × List Token)

def digitsValue : List Char → Nat → Option Nat
  | [], acc => some acc
  | c :: cs, acc =>
      if 48 ≤ c.toNat && c.toNat ≤ 57 then digitsValue cs (acc * 10 + (c.toNat - 48))
      else none

/-- Canonical unsigned decimal: `0`, or a nonzero digit followed by digits. -/
def natToken : Token → Option Nat
  | [] => none
  | [c] => digitsValue [c] 0
  | c :: d :: ds => if c == '0' then none else digitsValue (c :: d :: ds) 0

def pNat : Parser Nat
  | t :: ts => (natToken t).map (fun n => (n, ts))
  | [] => none

def pTag (tag : String) : Parser Unit
  | t :: ts => if t == tok tag then some ((), ts) else none
  | [] => none

def pBool : Parser Bool
  | t :: ts => if t == tok "0" then some (false, ts)
      else if t == tok "1" then some (true, ts) else none
  | [] => none

def pListN {α : Type} (elem : Parser α) : Nat → Parser (List α)
  | 0, ts => some ([], ts)
  | n + 1, ts => do
      let (x, ts) ← elem ts
      let (xs, ts) ← pListN elem n ts
      pure (x :: xs, ts)

def pList {α : Type} (elem : Parser α) : Parser (List α) := fun ts => do
  let (n, ts) ← pNat ts
  pListN elem n ts

def pPlace : Parser Place := fun ts => do
  let ((), ts) ← pTag "P" ts
  let (localId, ts) ← pNat ts
  let (fields, ts) ← pList pNat ts
  pure ({ localId, fields }, ts)

def pBound : Parser SourceBound := fun ts => do
  let ((), ts) ← pTag "B" ts
  let (origin, ts) ← pPlace ts
  let (exact, ts) ← pBool ts
  pure ({ origin, exact }, ts)

def pRetired : Parser (Option RetiredLoan)
  | t :: ts =>
      if t == tok "N" then some (none, ts)
      else if t == tok "R" then do
        let (instruction, ts) ← pNat ts
        let (sources, ts) ← pList pBound ts
        let (mutable, ts) ← pBool ts
        pure (some { instruction, sources, mutable }, ts)
      else none
  | [] => none

def pKey : Parser ParentKey := fun ts => do
  let ((), ts) ← pTag "K" ts
  let (holder, ts) ← pPlace ts
  let (retired, ts) ← pRetired ts
  pure ({ holder, retired }, ts)

def pParent : Parser Parent := fun ts => do
  let ((), ts) ← pTag "Q" ts
  let (key, ts) ← pKey ts
  let (definite, ts) ← pBool ts
  let (only, ts) ← pList pBound ts
  pure ({ key, definite, only }, ts)

def pLoan : Parser Loan := fun ts => do
  let ((), ts) ← pTag "L" ts
  let (holder, ts) ← pPlace ts
  let (sources, ts) ← pList pBound ts
  let (mutable, ts) ← pBool ts
  let (parents, ts) ← pList pParent ts
  pure ({ holder, sources, mutable, parents }, ts)

def pState : Parser AState := fun ts => do
  let ((), ts) ← pTag "S" ts
  let (reachable, ts) ← pBool ts
  let (loans, ts) ← pList pLoan ts
  let (active, ts) ← pList pPlace ts
  let (absentReferences, ts) ← pList pPlace ts
  pure ({ reachable, loans, active, absentReferences }, ts)

def pDecl : Parser HolderDecl := fun ts => do
  let ((), ts) ← pTag "D" ts
  let (holder, ts) ← pPlace ts
  let (mutable, ts) ← pBool ts
  pure ({ holder, mutable }, ts)

def pContext : Parser Context := fun ts => do
  let ((), ts) ← pTag "G" ts
  let (holders, ts) ← pList pDecl ts
  let (origins, ts) ← pList pPlace ts
  pure ({ holders, origins }, ts)

def pSite : Parser JoinSite := fun ts => do
  let ((), ts) ← pTag "J" ts
  let (functionIndex, ts) ← pNat ts
  let (instructionIndex, ts) ← pNat ts
  let (leftEdge, ts) ← pNat ts
  let (rightEdge, ts) ← pNat ts
  pure ({ functionIndex, instructionIndex, leftEdge, rightEdge }, ts)

structure Packet where
  context : Context
  input : JoinInput
  cert : JoinCertificate
  deriving DecidableEq, Repr

/-- `ANCESTRY_JOIN_1 context site state state site state END`: actual left,
    actual right, candidate; the first site is the input's, the second the
    certificate's. -/
def pPacket : Parser Packet := fun ts => do
  let ((), ts) ← pTag "ANCESTRY_JOIN_1" ts
  let (context, ts) ← pContext ts
  let (site, ts) ← pSite ts
  let (left, ts) ← pState ts
  let (right, ts) ← pState ts
  let (certSite, ts) ← pSite ts
  let (candidate, ts) ← pState ts
  let ((), ts) ← pTag "END" ts
  pure ({ context, input := { site, left, right },
          cert := { site := certSite, candidate } }, ts)

def pPackets : Nat → List Token → Option (List Packet)
  | _, [] => some []
  | 0, _ :: _ => none
  | n + 1, ts => do
      let (pk, ts) ← pPacket ts
      let pks ← pPackets n ts
      pure (pk :: pks)

def rowTokens : List String → Option (List Token)
  | [] => some []
  | row :: rows =>
      if isComment row then rowTokens rows
      else do
        let ts ← tokenize row
        let rest ← rowTokens rows
        pure (ts ++ rest)

/-- Decode a complete capture: one or more packets, every token consumed.
    Full-line `#` comments are annotations, not data. -/
def decodeCapture (rows : List String) : Option (List Packet) := do
  let ts ← rowTokens rows
  let pks ← pPackets ts.length ts
  if pks.isEmpty then none else some pks

/-! ## Reference encoder (the exact schema Astra's capture must emit) -/

def eNat (n : Nat) : List String := [toString n]
def eBool (b : Bool) : List String := [if b then "1" else "0"]
def eList {α : Type} (f : α → List String) (xs : List α) : List String :=
  toString xs.length :: xs.flatMap f
def ePlace (x : Place) : List String := "P" :: eNat x.localId ++ eList eNat x.fields
def eBound (b : SourceBound) : List String := "B" :: ePlace b.origin ++ eBool b.exact
def eRetired : Option RetiredLoan → List String
  | none => ["N"]
  | some r => "R" :: eNat r.instruction ++ eList eBound r.sources ++ eBool r.mutable
def eKey (k : ParentKey) : List String := "K" :: ePlace k.holder ++ eRetired k.retired
def eParent (p : Parent) : List String :=
  "Q" :: eKey p.key ++ eBool p.definite ++ eList eBound p.only
def eLoan (l : Loan) : List String :=
  "L" :: ePlace l.holder ++ eList eBound l.sources ++ eBool l.mutable ++ eList eParent l.parents
def eState (a : AState) : List String :=
  "S" :: eBool a.reachable ++ eList eLoan a.loans ++ eList ePlace a.active ++
    eList ePlace a.absentReferences
def eDecl (d : HolderDecl) : List String := "D" :: ePlace d.holder ++ eBool d.mutable
def eContext (g : Context) : List String :=
  "G" :: eList eDecl g.holders ++ eList ePlace g.origins
def eSite (s : JoinSite) : List String :=
  ["J", toString s.functionIndex, toString s.instructionIndex, toString s.leftEdge,
   toString s.rightEdge]
def encodePacket (pk : Packet) : String :=
  " ".intercalate ("ANCESTRY_JOIN_1" :: eContext pk.context ++ eSite pk.input.site ++
    eState pk.input.left ++ eState pk.input.right ++ eSite pk.cert.site ++
    eState pk.cert.candidate ++ ["END"])

/-! ## Canonical IR reader -/

inductive TypeDef where
  | scalar
  | ref (mutable : Bool) (target : Nat)
  | struct (fields : List Nat)
  | other
  deriving DecidableEq, Repr

def structFields : List Token → Option (List Nat)
  | [] => some []
  | name :: ty :: rest =>
      match name with
      | '"' :: _ => do
          let n ← natToken ty
          let ns ← structFields rest
          pure (n :: ns)
      | _ => none
  | [_] => none

/-- Classify the supported types. Sealed structs, enums, arrays, vectors,
    slices, boxes, strings and host types are `other` and refuse below. -/
def typeDef : List Token → TypeDef
  | [k] => if k == tok "unit" || k == tok "bool" || k == tok "char" || k == tok "f64"
      then .scalar else .other
  | [k, a, b] =>
      if k == tok "int" && (b == tok "signed" || b == tok "unsigned") then .scalar
      else if k == tok "ref" && (a == tok "mut" || a == tok "shared") then
        match natToken b with
        | some n => .ref (a == tok "mut") n
        | none => .other
      else .other
  | k :: mode :: rest =>
      if k == tok "struct" && (mode == tok "copy" || mode == tok "move") then
        match structFields rest with
        | some fs => .struct fs
        | none => .other
      else .other
  | [] => .other

structure IRFun where
  locals : List Nat
  ops : List (List Token)
  deriving DecidableEq, Repr

structure IRProg where
  types : List TypeDef
  funs : List IRFun
  deriving DecidableEq, Repr

/-- Reader state: types so far, finished functions, open function. -/
structure IRAcc where
  types : List TypeDef
  funs : List IRFun
  current : Option IRFun

/-- One row. Rows outside this grammar (enum variants, destructors, witness
    and slot metadata, ...) refuse the file: they belong to features the
    Slice 1 fragment does not cover. -/
def irRow (acc : IRAcc) : List Token → Option IRAcc
  | [] => some acc
  | t :: rest =>
      match acc.current with
      | none =>
          if t == tok "type" then
            match rest with
            | _ :: body => some { acc with types := acc.types ++ [typeDef body] }
            | [] => none
          else if t == tok "fn" then some { acc with current := some { locals := [], ops := [] } }
          else none
      | some f =>
          if t == tok "local" then
            match rest with
            | _ :: ty :: _ => (natToken ty).map (fun n =>
                { acc with current := some { f with locals := f.locals ++ [n] } })
            | _ => none
          else if t == tok "endfn" then some { acc with funs := acc.funs ++ [f], current := none }
          else match t with
            | '@' :: _ => some { acc with current := some { f with ops := f.ops ++ [rest] } }
            | _ => none

def irRows (acc : IRAcc) : List String → Option IRAcc
  | [] => some acc
  | row :: rows =>
      if isComment row then irRows acc rows
      else do
        let ts ← tokenize row
        let acc ← irRow acc ts
        irRows acc rows

/-- Decode the complete quoted canonical file, keeping numeric function order. -/
def decodeIR : List String → Option IRProg
  | header :: rows =>
      if header == "velvalia-ir 1" then do
        let acc ← irRows { types := [], funs := [], current := none } rows
        if acc.current.isSome then none else some { types := acc.types, funs := acc.funs }
      else none
  | [] => none

/-- Supported typed addresses below one place: scalar leaves and struct
    prefixes are origins; reference leaves are holders. -/
def placesOf (types : List TypeDef) : Nat → Place → Nat → Option (List HolderDecl × List Place)
  | 0, _, _ => none
  | fuel + 1, place, ty =>
      match types[ty]? with
      | some .scalar => some ([], [place])
      | some (.ref m _) => some ([{ holder := place, mutable := m }], [])
      | some (.struct fs) => do
          let parts ← ((List.range fs.length).zip fs).mapM (fun (j, fty) =>
            placesOf types fuel { place with fields := place.fields ++ [j] } fty)
          pure (parts.flatMap Prod.fst, place :: parts.flatMap Prod.snd)
      | _ => none

/-- The context of one function, derived from the IR's own tables in local
    order (holders and origins each in local order, struct fields depth-first). -/
def contextOf (prog : IRProg) (f : Nat) : Option Context := do
  let fn ← prog.funs[f]?
  let parts ← ((List.range fn.locals.length).zip fn.locals).mapM (fun (i, ty) =>
    placesOf prog.types (prog.types.length + 1) { localId := i, fields := [] } ty)
  pure { holders := parts.flatMap Prod.fst, origins := parts.flatMap Prod.snd }

/-- Structured `if` joins of one function in `end` order. The left edge is the
    current predecessor's last instruction (`end - 1`); the right edge is the
    saved then-branch's last instruction (`else - 1`), or the `if` itself when
    there is no `else`. Loops and non-structured control refuse. -/
def censusOps (f : Nat) : Nat → List (Nat × Option Nat) → List (List Token) →
    Option (List JoinSite)
  | _, stack, [] => if stack.isEmpty then some [] else none
  | pc, stack, op :: ops =>
      match op with
      | name :: _ =>
          if name == tok "if" then censusOps f (pc + 1) ((pc, none) :: stack) ops
          else if name == tok "else" then
            match stack with
            | (i, none) :: rest => censusOps f (pc + 1) ((i, some pc) :: rest) ops
            | _ => none
          else if name == tok "end" then
            match stack with
            | (i, e) :: rest => do
                let sites ← censusOps f (pc + 1) rest ops
                pure ({ functionIndex := f, instructionIndex := pc, leftEdge := pc - 1,
                        rightEdge := match e with
                          | some e => e - 1
                          | none => i } :: sites)
            | [] => none
          else if name == tok "loop" || name == tok "break" || name == tok "continue" ||
              name == tok "break-to" || name == tok "continue-to" then none
          else censusOps f (pc + 1) stack ops
      | [] => none

/-- The complete join-site census of the file, function by function. -/
def census (prog : IRProg) : Option (List JoinSite) := do
  let per ← ((List.range prog.funs.length).zip prog.funs).mapM (fun (f, fn) =>
    censusOps f 0 [] fn.ops)
  pure per.flatten

/-! ## Binding -/

inductive Outcome where
  | accepted
  | irRefused
  | malformedPacket
  | censusMismatch
  | contextMismatch (packet : Nat)
  | rejected (packet : Nat)
  | notConsumed (packet : Nat)
  deriving DecidableEq, Repr

/-- A join whose predecessor edge is another join's `end` consumes exactly
    that join's validated candidate. -/
def consumedB (all : List Packet) (q : Packet) : Bool :=
  all.all (fun p =>
    !(eqb p.input.site.functionIndex q.input.site.functionIndex &&
      eqb p.input.site.instructionIndex q.input.site.leftEdge) ||
    eqb q.input.left p.cert.candidate) &&
  all.all (fun p =>
    !(eqb p.input.site.functionIndex q.input.site.functionIndex &&
      eqb p.input.site.instructionIndex q.input.site.rightEdge) ||
    eqb q.input.right p.cert.candidate)

def checkPackets (prog : IRProg) (all : List Packet) : Nat → List Packet → Outcome
  | _, [] => .accepted
  | k, pk :: pks =>
      if contextOf prog pk.input.site.functionIndex = some pk.context then
        if validateJoin pk.context pk.input pk.cert = true then
          if consumedB all pk = true then checkPackets prog all (k + 1) pks
          else .notConsumed k
        else .rejected k
      else .contextMismatch k

def bindCapture (ir capture : List String) : Outcome :=
  match decodeIR ir with
  | none => .irRefused
  | some prog =>
      match census prog with
      | none => .irRefused
      | some sites =>
          match decodeCapture capture with
          | none => .malformedPacket
          | some pks =>
              if pks.map (fun pk => pk.input.site) = sites then checkPackets prog pks 0 pks
              else .censusMismatch

theorem checkPackets_accepted {prog : IRProg} {all : List Packet} :
    ∀ {k : Nat} {pks : List Packet}, checkPackets prog all k pks = .accepted →
      ∀ pk ∈ pks, contextOf prog pk.input.site.functionIndex = some pk.context ∧
        validateJoin pk.context pk.input pk.cert = true ∧ consumedB all pk = true
  | _, [], _, pk, hpk => absurd hpk List.not_mem_nil
  | k, q :: qs, h, pk, hpk => by
      unfold checkPackets at h
      split at h
      next ctx =>
        split at h
        next valid =>
          split at h
          next used =>
            rcases List.mem_cons.1 hpk with e | hpk
            · subst e; exact ⟨ctx, valid, used⟩
            · exact checkPackets_accepted h pk hpk
          next => cases h
        next => cases h
      next => cases h

theorem consumedB_sound {all : List Packet} {q : Packet} (h : consumedB all q = true) :
    ∀ p ∈ all, p.input.site.functionIndex = q.input.site.functionIndex →
      (p.input.site.instructionIndex = q.input.site.leftEdge →
        q.input.left = p.cert.candidate) ∧
      (p.input.site.instructionIndex = q.input.site.rightEdge →
        q.input.right = p.cert.candidate) := by
  simp only [consumedB, Bool.and_eq_true, List.all_eq_true] at h
  intro p hp fe
  constructor
  · intro ie
    have := h.1 p hp
    rw [eqb_iff.2 fe, eqb_iff.2 ie] at this
    exact eqb_iff.1 (by simpa using this)
  · intro ie
    have := h.2 p hp
    rw [eqb_iff.2 fe, eqb_iff.2 ie] at this
    exact eqb_iff.1 (by simpa using this)

/-- File binding: complete IR decoding, the complete join census, IR-derived
    contexts, validation of every selected join and exact candidate
    consumption across adjacent joins yield representation preservation at
    every bound site. This states no claim that production execution produced
    the decoded snapshots. -/
theorem bind_joins_sound {ir capture : List String} (bound : bindCapture ir capture = .accepted) :
    ∃ prog packets, decodeIR ir = some prog ∧ decodeCapture capture = some packets ∧
      census prog = some (packets.map (fun pk => pk.input.site)) ∧
      ∀ pk ∈ packets,
        contextOf prog pk.input.site.functionIndex = some pk.context ∧
        pk.input.site = pk.cert.site ∧
        (∀ p ∈ packets, p.input.site.functionIndex = pk.input.site.functionIndex →
          (p.input.site.instructionIndex = pk.input.site.leftEdge →
            pk.input.left = p.cert.candidate) ∧
          (p.input.site.instructionIndex = pk.input.site.rightEdge →
            pk.input.right = p.cert.candidate)) ∧
        ∀ (w : World) (s : Sigma),
          (Represents pk.context w pk.input.left s ∨ Represents pk.context w pk.input.right s) →
          Represents pk.context w pk.cert.candidate s := by
  unfold bindCapture at bound
  split at bound
  · cases bound
  next prog hprog =>
    split at bound
    · cases bound
    next sites hsites =>
      split at bound
      · cases bound
      next pks hpks =>
        split at bound
        next same =>
          refine ⟨prog, pks, hprog, hpks, same ▸ hsites, fun pk hpk => ?_⟩
          obtain ⟨ctx, valid, used⟩ := checkPackets_accepted bound pk hpk
          exact ⟨ctx, (validateJoin_parts valid).1, consumedB_sound used,
            fun w s rep => join_certificate_sound pk.context w pk.input pk.cert valid s rep⟩
        next => cases bound

end Vva.AncestryJoin
