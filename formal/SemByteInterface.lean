import SemByteControls

/-! Independent type ascription of the 32 audited SemByte results. Each
expected type is written out here (the universal theorems follow the §6.5/§6.6
interfaces verbatim), so a same-named declaration of a weaker type, such as
`True`, fails to elaborate even if its axiom report is clean. -/
namespace Vva.SemByte.Interface

open Vva.SemByte
open Vva.Evidence (ProofEvidence)

example : ∀ (x y : Word),
    Vva.LowerArith.nativeChecked true .add x y = Vva.IRStep.checkedWord .i64 .add x y :=
  @checked_add_i64

example : ∀ (x y : Word),
    (Vva.LowerArith.add64 x y).flags.overflow = true ↔ Vva.IRStep.checkedWord .i64 .add x y = none :=
  @overflow_iff

example : ∀ (mem : Memory) (a : Nat) (w : Word), load64 (store64 mem a w) a = w :=
  @store_load_same

example : ∀ (mem : Memory) (a b : Nat) (w : Word), (a + 8 ≤ b ∨ b + 8 ≤ a) →
    load64 (store64 mem a w) b = load64 mem b :=
  @store_load_other

example : ∀ (frame : Frame) {a b : Nat}, frame.extent ≤ frame.base →
    SlotOK frame.extent a → SlotOK frame.extent b → a ≠ b →
    ∀ j, InSlot frame a j → ¬ InSlot frame b j :=
  @frame_cells_disjoint

example : ∀ (rho : Inputs) (symbols : Symbols) (action : Action),
    evalSymbols rho (track symbols action) = applyAction (evalSymbols rho symbols) action :=
  @track_sound

example : ∀ (f : Function), Supported f → ∀ (rho : Inputs),
    ∃ leaf, leaf ∈ terminalPaths f ∧ PathHolds rho leaf.guards ∧
      ∀ other, other ∈ terminalPaths f → PathHolds rho other.guards → other = leaf :=
  @ir_paths_cover

example : ∀ (f : Function), Supported f → ∀ (rho : Inputs) (q : GuardedCut),
    q ∈ sourceCuts f → PathHolds rho q.guards → IRReachCut f (argumentsFromInputs f rho) rho q :=
  @ir_path_sound

example : ∀ (f : Function), Supported f → ∀ (args : Fin f.params → Word) (left right : SourceExit),
    IRExecution f args left → IRExecution f args right → left = right :=
  @ir_outcome_unique

example : ∀ (image : Image) (code : Code), decode image = some code →
    Encodes image code ∧ CodeWellFormed image code :=
  @decode_sound

example : ∀ (image : Image) (code : Code) (g : GuardRegion), decode image = some code →
    checkGuard image code g = true → GuardShape image code g :=
  @guard_shape

example : ∀ (image : Image) (code : Code) (g : GuardRegion), decode image = some code →
    checkGuard image code g = true → ∀ (initial : Machine) (x y result : Word),
    GuardEntry g initial x y → Vva.IRStep.checkedWord .i64 .add x y = some result →
    ∃ final, Vva.LowerMachine.Trace (step image code) initial final ∧
      NormalGuardExit g initial final result :=
  @guard_normal

example : ∀ (image : Image) (code : Code) (g : GuardRegion), decode image = some code →
    checkGuard image code g = true → ∀ (initial : Machine) (x y : Word),
    GuardEntry g initial x y → Vva.IRStep.checkedWord .i64 .add x y = none →
    ∃ final, Vva.LowerMachine.Trace (step image code) initial final ∧
      TrapGuardExit image g initial final :=
  @guard_trap

example : ∀ (image : Image) (code : Code) (frame : Frame), decode image = some code →
    bodyWritesAllowed image code = true → ∀ (initial final : Machine),
    FrameEntry frame image initial → BodyTrace image code initial final →
    BodyFrame frame initial final :=
  @frame_preserved

example : ∀ (image : Image) (code : Code) (frame : Frame), decode image = some code →
    exactEpilogue image code = true → ∀ (initial : Machine), EpilogueEntry frame image initial →
    ∃ final, Vva.LowerMachine.Trace (step image code) initial final ∧
      EpilogueEffect frame initial final :=
  @epilogue_return

example : ∀ (rows : List String) (functionId : Nat) (image : Image) (plan : Plan),
    validateIR rows functionId image plan = true →
    ∃ f code,
      decodeFunction rows functionId = some f ∧
      decode image = some code ∧
      ∀ (args : Fin f.params → Word) (frame : Frame) (initial : Machine),
        Entry frame image f args initial →
        ∀ q ∈ sourceCuts f,
          PathHolds (snapshot frame initial) q.guards →
          ∃ c final,
            cutFor plan q = some c ∧
            IRReachCut f args (snapshot frame initial) q ∧
            Vva.LowerMachine.Trace (step image code) initial final ∧
            AtCut c final ∧
            CutStorage f (snapshot frame initial) q c final :=
  @every_cutpoint

example : ∀ (rows : List String) (functionId : Nat) (image : Image) (plan : Plan),
    validateIR rows functionId image plan = true →
    ∃ f code,
      decodeFunction rows functionId = some f ∧
      decode image = some code ∧
      ∀ (args : Fin f.params → Word) (frame : Frame)
        (initial observed : Machine),
        Entry frame image f args initial →
        ∀ q ∈ sourceCuts f, ∀ c,
          cutFor plan q = some c →
          PathHolds (snapshot frame initial) q.guards →
          Vva.LowerMachine.Trace (step image code) initial observed →
          AtCut c observed →
          CutStorage f (snapshot frame initial) q c observed :=
  @every_execution_at_cut

example : ∀ (rows : List String) (functionId : Nat) (image : Image) (plan : Plan)
    (f : Function) (code : Code),
    decodeFunction rows functionId = some f →
    decode image = some code →
    validateIR rows functionId image plan = true →
    ∀ (args : Fin f.params → Word) (frame : Frame) (initial : Machine) (value : Word),
    Entry frame image f args initial →
    IRExecution f args (.returned value) →
    ∃ final,
      Vva.LowerMachine.Trace (step image code) initial final ∧
      NormalABI frame initial final value :=
  @normal_return

example : ∀ (rows : List String) (functionId : Nat) (image : Image) (plan : Plan)
    (f : Function) (code : Code),
    decodeFunction rows functionId = some f →
    decode image = some code →
    validateIR rows functionId image plan = true →
    ∀ (args : Fin f.params → Word) (frame : Frame) (initial : Machine) (site : Site),
    Entry frame image f args initial →
    IRExecution f args (.overflow site) →
    ∃ final,
      Vva.LowerMachine.Trace (step image code) initial final ∧
      TrapABI frame image site initial final :=
  @overflow_handoff

example : ∀ (rows : List String) (functionId : Nat) (image : Image) (plan : Plan),
    validateIR rows functionId image plan = true →
    ∃ f code,
      decodeFunction rows functionId = some f ∧
      decode image = some code ∧
      ∀ (args : Fin f.params → Word) (frame : Frame) (initial : Machine),
        Entry frame image f args initial →
        ∃ final,
          Vva.LowerMachine.Trace (step image code) initial final ∧
          Terminal final ∧
          RefinesTerminal frame image f args initial final :=
  @selected_refinement

example : ∀ (rows : List String) (functionId : Nat) (image : Image) (plan : Plan),
    validateIR rows functionId image plan = true →
    ∃ f code,
      decodeFunction rows functionId = some f ∧
      decode image = some code ∧
      ∀ (args : Fin f.params → Word) (frame : Frame)
        (initial observed : Machine),
        Entry frame image f args initial →
        Vva.LowerMachine.Trace (step image code) initial observed →
        Terminal observed →
        RefinesTerminal frame image f args initial observed :=
  @every_terminal_execution

example : ∀ (rows : List String) (functionId : Nat) (image : Image)
    (f : Function) (code : Code),
    decodeFunction rows functionId = some f →
    decode image = some code →
    ∀ (args : Fin f.params → Word) (frame : Frame)
      (initial observed : Machine) (expected : SourceExit),
    Entry frame image f args initial →
    IRExecution f args expected →
    Vva.LowerMachine.Trace (step image code) initial observed →
    Terminal observed →
    ¬ ExitMatch frame image expected initial observed →
    ∀ plan, validateIR rows functionId image plan = false :=
  @counterexample_refuses

example : ∀ (expected : Selection) (quoted : QuotedArtifacts)
    (packet : List Byte) (binding : Binding),
    bindPacket expected quoted packet = some binding →
    BoundData expected quoted binding :=
  @bind_packet_sound

example : ∀ (expected : Selection) (quoted : QuotedArtifacts)
    (packet : List Byte) (binding : Binding),
    bindPacket expected quoted packet = some binding →
    validateIR binding.rows binding.functionId binding.image binding.plan = true →
    ProofEvidence (semByteObligation expected quoted binding) :=
  @bound_refinement

/-- The typed obligation's claim is the selected universal statement, not
merely `validateIR = true`. -/
example (expected : Selection) (quoted : QuotedArtifacts) (binding : Binding) :
    Vva.Evidence.Claim (semByteObligation expected quoted binding) =
      (BoundData expected quoted binding ∧
        SemByteStatement binding.rows binding.functionId binding.image binding.plan) := rfl

example : PositiveControls := positive_controls
example : ArithmeticMutantControls := arithmetic_mutant_controls
example : StorageMutantControls := storage_mutant_controls
example : AbiMutantControls := abi_mutant_controls
example : BindingMutantControls := binding_mutant_controls
example : DecoderMutantControls := decoder_mutant_controls
example : ScopeRefusalControls := scope_refusal_controls
example : AdmissionNotEquivalence := admission_not_equivalence

end Vva.SemByte.Interface
