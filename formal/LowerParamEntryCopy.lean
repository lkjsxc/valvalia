import LowerParamValidate

/-! The entry copy of a parameter without storage, on the bytes of
`fn scalar(x: i64, y: [i64; 0]) -> i64 { let _ = y; x }`.
Revision 2df676a0 formed the address of an empty copy in RDI, where `x` had
arrived. b6004d1e leaves the copy out. The bytes are the emitted ones. The IR
is the emitted function under a table without the unused library. -/
namespace Vva.LowerParamEntryCopy
open IRStep LowerParamStorage LowerParamValidate

def rows : List String := [
"valvalia-ir 1",
"type \"()\" unit",
"type \"bool\" bool",
"type \"i32\" int 32 signed",
"type \"i64\" int 64 signed",
"type \"usize\" int 64 unsigned",
"type \"u8\" int 8 unsigned",
"type \"f64\" f64",
"type \"[t3;0]\" array 3 0",
"fn \"scalar\" 2 3",
"local \"x\" 3 let",
"local \"y\" 7 let",
"local \"$\" 3 let",
"@1:52 read 2 copy 0",
"@1:1 drop 1",
"@1:1 drop 0",
"@1:1 return 2",
"endfn"]

def f : LowerParamIR.Function := (LowerParamIR.decode rows 0).getD ⟨0,⟨.vector,[],[]⟩⟩
theorem ir_decodes : LowerParamIR.decode rows 0 = some f := by decide

/-- lea rdi,[rbp+0]; mov rsi,[rbp-88]; mov rax,rdi; epilogue -/
def before : List LowerDecode.Byte :=
  [0x48,0x8d,0x7d,0x00,0x48,0x8b,0x75,0xa8,0x48,0x89,0xf8,0x48,
    0x89,0xec,0x5d,0xc3]
/-- mov rax,rdi; epilogue -/
def after : List LowerDecode.Byte :=
  [0x48,0x89,0xf8,0x48,0x89,0xec,0x5d,0xc3]

def beforeCode : LowerParamDecode.Code := (LowerParamDecode.decode before 4096 96).getD []
/-- The old body is inside the slice. It fails, it is not declined. -/
theorem before_decodes : LowerParamDecode.decode before 4096 96 = some beforeCode := by decide

/-- x = 7, and the frame register holds 8192. -/
def inputs : Cells := fun loc =>
  if loc = .reg 7 then 7 else if loc = .reg 5 then 8192 else 0
def nativeEnd : LowerParamDecode.Symbolic :=
  (LowerParamDecode.runTerminal beforeCode 16 (initialNative 4096)).getD (initialNative 4096)
theorem native_found :
    LowerParamDecode.runTerminal beforeCode 16 (initialNative 4096) = some nativeEnd :=
  present_getD (by decide) _
theorem ir_returns_x :
    terminalAtom (LowerParamIR.cuts f.program f.params) (.input (.reg 7)) = true := by decide
theorem native_returns_address :
    (LowerParamDecode.evalState inputs nativeEnd).returned = some 8192 := by decide

/-- No certificate and no fuel makes the old bytes pass. -/
theorem before_refused (fuel : Nat) (maps : List Mapping) :
    validateIR rows 0 before 4096 96 fuel maps = false := by
  simp only [validateIR,ir_decodes]
  exact wrong_return_refuses before_decodes ir_returns_x
    (LowerParamDecode.runTerminal_sound native_found inputs) native_returns_address
    (by decide) fuel maps

def maps : List Mapping := [
  ⟨4096,[.reg 7,.reg 0,.reg 0]⟩,⟨4096,[.reg 0,.reg 0,.reg 7]⟩,
  ⟨4096,[.reg 0,.reg 0,.reg 7]⟩,⟨4096,[.reg 0,.reg 0,.reg 7]⟩,
  ⟨4099,[.reg 0,.reg 0,.reg 0]⟩]
theorem after_accepted : validateIR rows 0 after 4096 96 16 maps = true := by decide

/-- The empty parameter keeps its position: `x` second arrives in RSI, not RDI. -/
def swapped : List String :=
  (rows.set 10 "local \"y\" 7 let").set 11 "local \"x\" 3 let" |>.set 13 "@1:52 read 2 copy 1"
theorem position_counts : (LowerParamIR.decode swapped 0).map (fun g =>
    terminalAtom (LowerParamIR.cuts g.program g.params) (.input (.reg 6))) = some true := by decide

/-- One element is storage, so the same function with `[i64; 1]` is declined. -/
theorem nonempty_declined :
    LowerParamIR.decode (rows.set 8 "type \"[t3;1]\" array 3 1") 0 = none := by decide
/-- A `unit` row cannot make an array. -/
theorem unit_array_declined :
    LowerParamIR.decode (rows.set 13 "@1:52 unit 1") 0 = none := by decide

#print axioms ir_decodes
#print axioms before_decodes
#print axioms native_found
#print axioms ir_returns_x
#print axioms native_returns_address
#print axioms before_refused
#print axioms after_accepted
#print axioms position_counts
#print axioms nonempty_declined
#print axioms unit_array_declined
end Vva.LowerParamEntryCopy
