# valvalia IR reference

The valvalia IR has explicit types, functions, local slots, places and structured
instructions. Executable bodies are monomorphic; checked unit package envelopes
also describe abstract owned parameters and concrete specializations. Producers may construct arbitrary IR.
Only the checker can produce the `CheckedProgram` or `CheckedUnit` accepted by a backend.
Source `E_PRIVACY` enforces field access in source programs, and the independent
checker mints the wrapper that supplies IR admission authority.
[Authenticated units](units.md) independently verify imported interface contracts;
a unit never fabricates a whole-program admission.
Parsing text, producing transformed IR and loading store bytes grant no authority.
The [x86-64 UEFI target](uefi.md#sealed-machine-route) binds platform leaves
to checked function and type slots. Its child image carries IR text and an
entry slot so the build driver can recheck the IR and verify the native bytes.
Source configuration and call-site file/line macros add no trusted IR operation.
The producer selects conditional syntax and emits ordinary booleans, integers and
text; the checker and independent interpreter apply their existing contracts.
Inherent and required trait associated constants are source producer forms.
Their uses produce ordinary literal and constructor instructions subject to the
same independent check.
Declared trait application regions are source proof evidence. A fixed trait
input uses the ordinary reference-origin check before IR admission.
Specialization emits a monomorphic call through the existing IR contract.
The source producer resolves named literal array lengths to concrete counts that
use the existing checked array type and layout rules.
Debug builders are ordinary source aggregates holding exclusive formatter views.
Their calls, field storage and returned origins use the existing independent checks;
changing a builder's returned view to static is invalid. Formatting adds no IR authority.
Declarative expression and type captures are source producer data. Their replayed
origins and lexical block ownership grant no checked IR privilege; a captured
borrowed type must satisfy the same parameter-derived return-origin contract.
Statement macro output splices into source blocks before ordinary elaboration.
Its locals, loans, temporary lifetimes and cleanup use the existing checked rules;
positions, splice coordinates and capture roles add no trusted IR operation.
Implementation member macros likewise produce ordinary source methods,
associated constants and type definitions. The checker receives the constructor
instructions and monomorphic calls produced by ordinary lowering.

## Text and identity

Files use `.vvair` and begin with the exact first line `valvalia-ir 1`.
The revision describes the text format. Unsupported or absent headers are errors.
`valvalia ir SOURCE` writes it; `check`, `build`, `run`, `test` and `authority` accept it.

`ir` serializes the admitted original program. Native emission may instead use
a rechecked optimization of that program. `build --profile --profile-ir PATH`
writes the exact checked IR selected for native emission, including the
original fallback when an optimization candidate is rejected. See
[native CPU profiles and selected IR](#native-cpu-profiles-and-selected-ir).

Optional `source "path"` records assign diagnostic file indices in order. They
carry no read authority. Nonempty maps require every function/instruction file
index to exist; empty paths reject. Source emission binds actual source/library
roots before authentication, so program directories and explicit library paths
remain openable. Paths and metadata survive text/binary round trips and inlining.
CLI input without source records uses the `.vvair` path and actual instruction
line in that file; raw in-memory IR interpretation retains producer metadata.

Types and functions are indexed from zero in declaration order. A function's
locals are indexed from zero; its first `params` locals are parameters.
Names identify diagnostics and selection of entry functions and grant parameters.
Type names do not grant authority or change a type's shape. Function names must be unique.
Source-produced member labels retain an encoded resolved owner path alongside
the exact source ordinal; family substitution labels retain the resolved family
owner. The checked certificate projects these labels and checked type arguments
to review identity. Neither the label nor its origin metadata grants admission,
visibility, or authority; unit linkage keeps its separate exact binding grammar.

Outside quoted words, whitespace separates tokens and `#` starts a comment.
Quoted words use JSON-style string escapes. Instructions begin with
`@line:column`; `@line` means column 1. A function may specify its file index.
An instruction may override that file with `@file/line:column`, preserving the
original location when an IR transformation copies code between functions.
Text-format errors use E_IR_TEXT; checker errors retain instruction locations.

The complete [scalar program](../tests/reference/scalar.vvair) is an executable
reference case: its expectation is 42 and the native gate runs both routes.

The first seven types must match this primitive prefix exactly, including names.

## Types

| Text after `type NAME` | Meaning and checked constraints |
| --- | --- |
| `unit`, `bool`, `char`, `f32`, `f64` | Unit, booleans, Unicode scalar values, binary32 and binary64. Binary32 has size and alignment four bytes. |
| `int BITS signed\|unsigned` | BITS is 8, 16, 32, 64 or 128. |
| `struct copy\|move NAME TYPE ...` | Ordered named fields. A copy declaration requires every field to be Copy. |
| `enum copy\|move` ... `endtype` | Ordered alternatives written `variant NAME FIELD TYPE ...`; Copy requires Copy payloads. Non-Copy affine enums use move; affine is rejected with a token edit to move. |
| `struct sealed copy\|move ...`, `enum sealed copy\|move` | Construction and representation access belong to the declaring unit. The unit binder supplies the principal and declaration slot. |
| `struct consume ...` | Sealed linear owner with one payload, or opaque `?Drop` parameter with no fields. |
| `ref shared\|mut TYPE` | Shared or exclusive reference to a sized value, slice or text; a function referent permits only shared references. |
| `slice shared\|mut TYPE` | Unsized sequence shape; values require a reference type. |
| `array TYPE LENGTH` | Fixed-length owned elements. |
| `vec TYPE`, `box TYPE` | Owned growable sequence or owned indirection. |
| `text` | Owned UTF-8, stored like `vec` of bytes. No place projection enters it. [Owned text](#owned-text) |
| `cell TYPE` | Sealed inline storage with its payload's layout. The payload is copied or exchanged whole through a shared reference; no place projection enters it. |
| `refcell TYPE` | One signed 64-bit borrow word followed by the payload. Only a guard reaches the payload. |
| `rc TYPE` | One owned address of a shared block: two counts, then the payload. |
| `weak TYPE` | One owned address of the block of an `rc TYPE` that does not keep the payload. |
| `guard shared\|mut REF` | Affine borrow guard. REF must be `ref shared C` with C a `refcell`. It is one address, and its only reference leaf is that sealed REF. |
| `str` | Unsized immutable UTF-8 text; values require a shared reference. |
| `dyn [drop-authority OP ...]` ... `endtype` | Sealed unsized interface with ordered monomorphic slots and an owning cleanup ceiling, carried by shared or exclusive references or an owning Box. Omitted cleanup authority is empty. |
| `function RESULT PARAM ... [authority OP ...]` | Unsized borrowed-call signature with an advertised host ceiling, empty when omitted. Parameters must be sized values and the result must be owned, sized and contain no views. Only shared references may carry this type. |
| `world`, `arguments`, `environment`, `exit_status`, `stdout`, `stdin`, `stderr`, `terminal`, `directory`, `read_directory`, `file`, `read_file`, `foreign_command`, `foreign_session`, `image`, `channel`, `worker`, `read_region`, `null_device`, `process`, `clock`, `child`, `listener`, `connector`, `tcp_port`, `temporary_files`, `readiness`, `entropy`, `stop`, `threads` | Affine authority-bearing values. |

The checker lays out every type of the table and refuses one whose size does not fit
64 bits with E_TYPE, even if [no value of it exists](../tests/conformance/ir/type_extent_forged.vvair).
[Smaller limits](language.md#size-limits) of an engine are not part of admission.

[Computed dimensions](language.md#computed-dimensions) arrive as concrete
array lengths. The producer runs a separately checked, capability-free call
closure in the interpreter. The final program carries no evaluation proof or
extra operation. Compare concrete layouts at linkage. A symbolic call
or a matching source signature alone cannot establish layout equality.
Reuse must account for helper bodies, reflected fields, target widths
and the debug-assertion mode. The checker compares exact array types at each
call, including an [accepted call](../tests/conformance/comptime/count_pass.vvair)
and its [forged parameter](../tests/conformance/comptime/count_forged.vvair).

[Compile-time types](language.md#compile-time-types) also disappear before
execution. The isolated selector returns an ordinal into a finite list of
source type paths. The producer resolves the selected path and checks the
concrete program independently. A function over a `comptime T: type` becomes
one ordinary function for each written type, and a field loop becomes normal
member projections, calls and control flow. The
[forged field type](../tests/conformance/reflection/field_type_forged.vvair) and
[forged field place](../tests/conformance/reflection/field_place_forged.vvair)
change one such copy and fail checking. For a [compile-time record](language.md#compile-time-records), the
producer evaluates the selected constructor in a disposable checked
function. Each type field contributes a source ordinal and each value
field a machine word. The compiler supplies the field index and includes
it in the evaluation key. A higher-order choice remains a source type
until the next projection. The [forged assignment](../tests/conformance/universes/format_forged.vvair)
changes only the destination type of a projected byte and fails checking.
The IR has no universe, reflection instruction, type-valued local or
special privilege for generated code. An IR consumer checks the actual
array lengths, member types and calls without consulting the source.
Changing the [selected field type](../tests/conformance/comptime/selector_field_forged.vvair)
while retaining its original constructor operand fails that check.

For a [finite family](language.md#finite-families), the producer runs an
isolated checked function for each world and candidate. Its result
pairs an admission flag with a `usize` projection or a Boolean answer.
An excluded world skips the body and its value is ignored. A type result
uses an ordinary empty Copy struct for each distinct column of its
family. Numeric results use ordinary constants. The checker enforces
concrete types and moves. The [call test](../tools/const-functions-test.sh)
changes one parameter in [emitted IR](../tests/conformance/across/identity.vva)
to the other tag with identical fields. The call fails with `E_TYPE`.
The source premise and the comparison of columns confer no IR privilege.

All type indices must exist. Recursive by-value layouts reject; introduce Box or
another indirection. Unsized text cannot be stored by value or as a container
element. Mutable text references reject. Box, Vec and owned arrays may contain
shared reference leaves, including those of nested aggregates. They exclude
exclusive references, guards and callable references. Struct/enum views
may live in locals, parameters and results. Cell and refcell payloads are sized
and contain no views. A guard is itself a view. Cells and guards are
never Copy, and a Copy aggregate cannot contain one.

The 128-bit integer types use the existing integer shape; the seven-type
primitive prefix and IR version are unchanged. On the native x86-64 target,
both signednesses occupy 16 bytes with alignment 16, stored low 64-bit half
before high half in little-endian order. Aggregate field offsets and array
strides use that layout. Copies, references and the aggregate call/return path
preserve the complete value. Native scalar entry results use exactly 16
little-endian bytes for these types; every existing scalar keeps its eight-byte
result payload. The driver prints the full signed or unsigned decimal value. Independently
authenticated unit layouts retain the same 16-byte extent and alignment with
the aggregate ABI flag; decoded claims must exactly match the independently
derived layout, including during cached interface reuse.

Scalars and shared references are Copy. Exclusive references and capability
values are affine. Aggregate Copy declarations are independently checked.
A custom destructor is declared `destructor TYPE FUNCTION`; it belongs to one
non-Copy struct/enum and has signature `fn(&mut T) -> ()`. Ordinary calls cannot
invoke destructor functions directly. A drop applies no `store-leaf` contract, so
a destructor may declare one only for storage that its value owns, not behind a
reference in it
([forged](../tests/conformance/container_views/drop_outside_forged.vvair)). Each
input must select a shared reference in the value. The value itself, `from 0`, is
refused: its fields are destroyed one by one after the body
([forged](../tests/conformance/container_views/drop_lends_itself_forged.vvair)).

### Owned text

A `text` always holds valid UTF-8. Only the six `text_` operations and an empty
`vec_new` make or change one, and no place projection enters it, so no program
can name one of its bytes for writing. `text_view` therefore needs no check,
while `str_from_utf8` keeps its own. The library's String is a struct around one
`text`. The checker does not know its name: a specification length, and the shape
of a foreign sealed type that such a length reads, belong to every non-Copy struct
whose one field is a `text`. The interpreter validates the bytes again in every
`text_view`. The [forging cases](../tests/conformance/owned_text/) try to make a
text from other bytes, to reach its bytes and to keep a view across an edit.

A general opaque type with a named rule was compared and not chosen. A trusted
kind pays only where another IR type carries an invariant that the checker and
the emitter assume, and `str` is the only one. A C string or another validated
buffer has no such type, so a sealed library struct already serves it.

## Functions and places

```text
fn NAME PARAMETER_COUNT RESULT_TYPE [file FILE_INDEX] [test]
[authority @FILE_INDEX/LINE:COLUMN OPERATION ...]
local NAME TYPE let|mut
...
endfn
```

The optional authority field is an upper bound on the function's conservative
transitive host-operation set. An absent field is unbounded; a present empty
field forbids host operations. The source producer and text reader canonicalize
names as a sorted distinct set. The independent checker validates the vocabulary
and canonical representation, then derives all local operations, including
unreachable instructions, transitive calls and structural/custom cleanup.
Each call edge consumes the callee's declared host set when present, otherwise its
derived set; this also applies to recursive and custom-destructor edges. The
function's own derived host set must be a subset of its declaration. A callee body
change within its declared ceiling leaves callers' host summaries unchanged.
Checking-unit interfaces export that declared host set after containment succeeds;
unbounded functions retain their derived rows. Non-host intrinsic facts remain
part of unit identity for independent computation-policy checks.
Borrowed-callable and dyn-witness coercions likewise use the target's declared set
when present, otherwise its derived set, and independently prove containment
in the selected interface contract. Erased contracts default to the empty set.
Pure intrinsics do not consume authority. Cleanup names such as `file_close` are host
operations even though they are not intrinsic instructions.
The capability-free intrinsic set is `char_from_u32`, `f32_from_bits`,
`f32_to_bits`, `f64_from_bits`, `f64_to_bits`, `f32_sqrt`, `f64_sqrt`, `u64_leading_zeros`,
`u64_trailing_zeros`, `u64_swap_bytes`, `array_repeat`, `str_len`,
`str_as_bytes`, `str_from_utf8`, `text_from_utf8`, `text_into_bytes`, `text_view`,
`text_append`, `text_push`, `text_truncate`, `assert`, `vec_new`, `vec_len`, `vec_push`,
`vec_pop`, `vec_fill`, `slice_copy`, `disjoint_mut`, `split_at_mut`, `replace`, `swap`, `box_new`, `rc_new`, `rc_clone`, `rc_strong_count`, `rc_unique`, `rc_take`, `rc_downgrade`, `rc_upgrade`, `rc_weak_count`, `cast`, `clone`, `cell_new`, `cell_into_inner`,
`cell_get`, `cell_replace`, `refcell_try_borrow`, `refcell_try_borrow_mut`,
`arena_incarnation` and the [dense slice operations](#dense-slice-intrinsics).
Their native and interpreter implementations have no user allocator or trap
hooks; allocation and trapping remain outside host-authority accounting.

`E_AUTHORITY` locates the declaration and names the first forbidden operation
in lexical order plus a finite call path from the bounded instance. An imported
callee's authenticated summary is terminal evidence when its body is unavailable.
A call charged to a declared ceiling terminates there with `(declared ceiling)`,
or `(authenticated import; declared ceiling)` for an imported callee, without
claiming the operation occurs in the current callee body.
Source-less text IR locates the declaration at its actual directive; explicit
source records preserve the supplied file/line/column. Function binary framing
(`VVAIRF04`, full program `VVAIRB10`) includes the optional bound and position.
Decoding supplies no admission. Exported unit headers carry the same field;
imports match bound presence and set, and independently checked local closures
use authenticated dependency summaries. Reused body proofs do not skip this
transitive check. Checked-meaning and instance identities retain the bound while
erasing its diagnostic location.

### Function specifications

The standalone [implication checker](proof.md) consumes admitted clauses.
Its certificate is separate from the IR.

Generic templates lower these same clauses independently for each demanded
concrete function, including methods after impl, trait and method substitution.
The receiver is an ordinary signature slot; it grants no additional observation.
No template-level or new predicate IR node is admitted. Trait declarations
select inherited graphs by resolved declaration and parameter position. An
explicit implementation restatement must exactly match its declared graph;
concrete bodies preserve the declaration coordinates.

A function carries ordered `requires` and `ensures` lists. Each clause has its
own source file/line/column and a finite scalar node vector. Text IR records one
clause per directive; node positions start at zero:

```text
requires @0/2:1 param:0 int:0 binary:>=:0:1
ensures @0/3:1 result param:0 binary:>:0:1
```

Nodes are `bool:true`, `bool:false`, `int:SIGNED_I64`, `usize:UNSIGNED_64`,
`param:INDEX`, `param_len:INDEX`, `param_owned_len:INDEX`, `result`,
`result_len`, `result_owned_len`, `param_field:INDEX:PATH`, `result_field:PATH`,
`not:NODE`, or `binary:OP:LEFT:RIGHT`.
The owned-length operations are semantically distinct from view-length reads,
even where one native word happens to contain both counts. Unsigned literals encode the complete fixed 64-bit range.
Every referenced node strictly precedes its user. Parameter indices address the
signature and denote entry snapshots, never body-local values. Both result forms
are legal only in ensures. Scalar reads admit bool and signed/unsigned 64-bit
integers. Length reads require `Ref { mutable: false, inner }`, where inner is
`Slice { mutable: false, .. }` or `Str`; neither matching layout nor a type name
proves this shape. Capture descriptor counts once, without retaining view pointers
or reading elements. Slice counts are elements and string counts are bytes.
Return lengths are captured before result transfer.

Owned-container length is a separately checked, total observation. Only a
concrete `Vec<T>` owner, canonical `String` owner, or a parameter that is one
loan of either, shared or exclusive, is admitted; only owned `Vec<T>` or
`String` results are admitted. An unowned
view, nested reference, other nominal with the same layout, or a projected
field is not an owned-container observation. A lent parameter must carry
an ordinary valid, live loan; existing loan checking independently refuses
aliasing. The concrete vector type has the checked `Vec { inner }` IR kind.
An owned text is a non-Copy struct whose one field has the kind `text`, as the
library's String is. Neither its name nor its field's name counts, and a bare
`text` has no owned length. Both IR checker and raw interpreter validate that
descriptor independently. Reading this length observes field zero. If the
wrapper is sealed, only a [declared member](../tests/conformance/owned_text/sealed_length_member.vvair)
may use the owned-length term, including through a
[parameter loan](../tests/conformance/owned_text/sealed_length_loan.vvair).
This applies to entry counts in both clause kinds and to result counts in
postconditions. A [forwarder](../tests/fixtures/sealed-units/text_relay.vvair)
can still have clauses that do not observe the wrapper.

This bound is an IR representation contract, not a call to a potentially
user-defined `len` method. Counts are vector element counts (including ZST) or
String byte counts; no element bytes are inspected.

A field observation reads one scalar inside a parameter or the result.
`PATH` is one or more field ordinals in canonical decimal joined by dots, in
the declaration order of the checked struct: `param_field:1:0` is field 0 of
parameter 1 and `result_field:0.2` is field 2 of field 0 of the result. The
root type is a struct, or a `Ref { mutable: false }` whose inner type is a
struct. A root behind an exclusive reference is refused in both kinds of
clause. Every step must be a field of a struct that is neither sealed nor
must-consume, so a path enters no reference, box, vector, array, enum or cell
and asks no owner for access. The path must end at a bool or a signed or
unsigned 64-bit integer. The checker refuses an empty path, an ordinal outside
its struct, and `result_field` in a precondition. The raw interpreter makes
the same checks on its own, and again on the value while it reads.

A parameter field is one word captured **once at entry**, with the other
parameter observations and before the precondition runs. A referent is read
through its live shared loan as an ordinary read. A result field is captured at
a normal return before the transfer. A body that changes a struct it received
by value does not change what a postcondition reads. The checker keeps no fact
about a field observation, proves no clause from one and discharges no call
with one. The clause is a guard that both engines always run.
A dyn slot clause may read a field of a
[struct parameter](../tests/conformance/ir/spec_field_dyn_parameter.vvair). Its
receiver is the interface type, which has no fields, so a
[receiver field](../tests/conformance/ir/spec_field_dyn_receiver.vvair) is
refused, and so is a witness whose
[clause differs](../tests/conformance/ir/spec_field_dyn_witness.vvair) from the slot.
The [implication checker](proof.md) and the counterexample search model one
value per signature position, and decline a clause with a field observation.

Parameter observations snapshot the count **once at entry**, before any body
mutation, including through an exclusive receiver. `old(v.len())` in an
`ensures` clause denotes exactly this owned-parameter snapshot and lowers to
`param_owned_len`; it is not a second read at return. Bare `v.len()` already
has entry-snapshot semantics as other parameter observations do; source
`ensures` clauses refuse the bare form for a `&mut` parameter. `old` is
refused in preconditions, on results, on non-owned parameters, and on any
other expression; it has no general arbitrary-expression semantics.
`result.len()` reads the owned result count at a normal return, before
transfer/drop. No postcondition follows a body trap. Neither a precondition
nor checked abstract definition may assume a predicate is true.

Each arithmetic node admits a single non-chaining unsigned-word delta:
`usize + usize` or `usize - usize` (including view/owned length words).
Distinct deltas may be compared in the same predicate.
Its value is the **exact mathematical** sum or difference, represented by two
64-bit limbs as a signed widened count: a signed high limb (-1, 0, or +1)
and unsigned low limb. This makes addition above `u64::MAX` and subtraction
below zero ordinary predicate values, not wrapping, saturation, language traps
or an invalid/unknown truth value. A widened value can be compared with another
widened value or a plain `usize` using exact signed-128 ordering/equality; it
cannot be used in another arithmetic operation or coerced into a source
`usize` or `i64`. Each arithmetic input must be a plain `usize`, so the
fixed-width widened representation is sufficient for every admitted graph.
A nonnegative unsuffixed decimal literal representable as `i64` is
contextually treated as `usize` only when it directly participates in `+` or `-` with a `usize` operand.
Signed arithmetic, multiplication, division, nested arithmetic, casts and
other source operators remain outside this fragment. Regular source and
checked-IR integer operations retain their existing overflow policy.

The independent structural checker validates source coordinates, every node,
input/result kinds (including the distinct widened count kind), exact view shapes,
operator membership and a final bool, even in unused functions and bodyless imported headers. Equality requires matching
scalar kinds or a `usize`/widened mix; ordering requires matching i64 operands
or compatible unsigned/widened counts, with signed-high/unsigned-low ordering. Only `! && || == != < <= > >=`
and the strictly typed `usize + usize` /
`usize - usize` operations are admitted; parsing an ordinary BinaryOp alone
grants no fragment membership. Unsigned/widened mixed comparisons are admitted,
while signed/widened mixing and chained arithmetic are independently refused.

Finite acyclic evaluation gives a predicate-local proof of termination, no host
effects, no guest allocation and no language traps. Clause failure is a separate
boundary guard, enforced by each engine at entry or normal return with R0009 or
R0010. The engines enforce every clause, including those the checker can
prove for a particular body or call as described below. Metadata cannot be
bypassed by omitting ordinary assertion instructions. Unit signatures compare
predicate structure, and authenticated restoration rechecks graph membership.

The read-only constant-return proof is narrower than runtime evaluation:
for a checked concrete body with the canonical `usize` result type, every
syntactic return (including unreachable returns) must name a nonparameter,
immutable `usize` local with exactly one static `int` producer, carrying a
nonnegative signed-64 literal. Any other destination writer, assignment to
that local or address-taking of it disqualifies it. Drops/consumption cannot
create a value; checked initialization guarantees a reached return has a
live operand. Repeated execution of the single literal producer gives the
same value. The minimum of those literals proves an existing exact three-node
`result >= usize:N` graph when it is at least N. The maximum proves
`result <= usize:N` when it is at most N. No returns,
imported/bodyless headers, negative literal encodings, copies, arithmetic,
calls, parameter-dependent operands, mutable or borrowed locals, or
unrecognized graph shapes supply evidence. This deliberately incomplete
analysis scans the full body without path pruning or assuming a precondition.
There is no producer proof directive, serialized proof, trait-wide promise,
or guard elision; a graph unsupported by body evidence is still only a
runtime guard. The authenticated query projects the derived proof for the
selected concrete implementation instance.

A reachable direct checked call can additionally discharge one existing
three-node `argP >= usize:N` or `argP <= usize:N` requires clause at its own instruction ordinal.
The parameter and actual slot must be canonical `usize` (`ir::U64`). Literal
and proved-result evidence use the same full-body producer analysis: an
immutable nonparameter slot with exactly one writer, no Assign or address-taking,
and a producer ordinal before the call. A nonnegative literal must satisfy the
required bound. Alternatively the producer is a direct Call whose concrete
target has an existing ensures bound in the same direction, independently
proved above and at least as strong as the required bound. Only a normal
returned value can initialize that destination.

Guard-refinement evidence is derived independently from checked structured
control flow. Its eligible origins are immutable scalar parameters with no body
writer and immutable scalar locals with at most one supported syntactic
initialization, with no address-taking. Nonmoving whole-local reads preserve
scalar identity through temporaries; a whole-local assignment is a fresh value,
not an alias. Initialization, consumption, moving reads, drops (including
conditional drops) and writes discard affected evidence, including aliases and
comparison witnesses of a dead origin. Unsupported writers do not identify an
eligible value. The condition of an If must carry a comparison witness from
canonical unsigned operands, one origin and one nonnegative literal K. Only
true `x >= K`, false `x < K`, true `K <= x`, and false `K > x` establish
`x >= K`. A path takes the maximum of its bounds; a merge retains only agreed
identities and the minimum bound across all reachable predecessors (absent
means zero). Return and Trap have no normal successor. Every loop entry,
backedge and exiting transfer resets scalar evidence; a guard may justify a
call within the same iteration, not across iterations or after exit. Dead calls
receive no proof. The pass is skipped without a candidate direct-call clause
and uses sparse facts rather than an instruction-by-local state matrix.

The query distinguishes `constant-argument-lower-bound`,
`constant-argument-upper-bound`, `proved-result-lower-bound`,
`proved-result-upper-bound`, and `guard-refined-lower-bound`. All retain
`enforcement=runtime`. Caller requires declarations are not assumptions. Signed
or negative encoded constants, casts, narrowing, arithmetic (including wrapping
and saturating forms), strict-bound increment transforms, projections, dereferences,
aggregates, arbitrary call results, indirect and dyn calls, and imported proof
assertions do not supply guard evidence. No proof is serialized. This proves only
that argument predicate when the particular call is reached; it does not remove
either runtime guard, prove other clauses, or establish termination. Runtime
check elision needs a separately hardened admission authority.

The optional signed result query accepts checked unary `i64 -> i64` bodies.
It follows acyclic structured branches, whole-local scalar copies,
assignments, drops and signed comparisons between the entry input and a
literal. It resolves each incoming value using that edge's input interval
before joining unequal numeric facts, including assignments to the same
result slot. A missing fact at any reachable return prevents evidence. The
interval and original return PCs are derived properties of a checked body
and add no serialized IR or admission rule.

A separate guard-refinement analysis proves a lower bound on the length of
one live immutable slice descriptor. It accepts only an immutable local of
shared reference to an immutable slice, with no descriptor storage address
taken, and either a parameter or one supported descriptor initialization
(shared slice borrow, exact shared reborrow, whole-local copy/transfer).
Unsupported producers, mutable storage, repeated writers, changed extents,
and their dependent descriptor producers are excluded. A copy/transfer into
a new local does not inherit the old descriptor's bound.

Only independently admitted `VecLen` of an exact shared dereference borrow
or whole-local copy of that descriptor establishes an observed length.
The observation and the unsigned literals can pass through nonmoving whole
scalar copies and assignments; comparison witnesses can pass through boolean
copies. True `len >= K`, false `len < K`, true `K <= len`, and false
`K > len` establish a minimum K. No arithmetic, signed or negative-encoded
unsigned literal, dynamic index, strict-bound increment, or arbitrary
call result supplies length evidence. The index must be a nonnegative
encoded canonical `usize` literal, possibly copied, and the admitted
nonmoving Read or shared Borrow place must be exactly descriptor, deref,
index. The proof tests `k < minimum` directly, never increments k or K.
An empty minimum or maximum unsigned index cannot yield a proof.

Moving/consuming/dropping a descriptor (including conditional drop),
reassigning it, taking an exclusive loan, and forming a subview discard
affected evidence; loans to descriptor storage disqualify its origin even
when created earlier. Checked ownership and loan admission establish the
remaining shared descriptor's validity. Mutable vectors, subviews, projected
descriptors, pointer/length pairs and nested index projections are not
assumed to preserve length. At reachable merges retain agreed origins and
the minimum of all incoming bounds (absent is zero). Loop entry, backedge
and exiting transfer reset evidence; dead instructions receive no proof.
The pass is demand-driven and uses sparse forward facts.

The contracts query identifies each such proof by instruction ordinal,
descriptor slot, projection ordinal, literal index and minimum with
`scope=checked-index-site rule=guard-refined-slice-index-bound enforcement=runtime`.
This is an independently re-derived checked-IR proposition, not serialized
authority or a proof about a different descriptor, future execution, or
unchecked producer. Native and interpreter bounds checks remain unchanged.
Any future elision requires Track E admission-authority hardening.

Each dyn slot carries ordered `slot-requires` and `slot-ensures` directives
with canonical identity coordinates `@0/1:1`. These are not runtime trap sites.
The independently checked descriptor graph cannot observe the erased receiver.
Every witness, even unused and owning, must have exactly those predicate graphs
on its selected concrete function. The body retains its authored trap sites.
Authenticated type interfaces and checked graph identity include slot predicates.

Binary function/program formats are `VVAIRF04` / `VVAIRB10`. Predicate nodes,
clause order and coordinates are losslessly encoded. Node tags 11 and 12 are the
two field observations: tag 11 is followed by the parameter index, the step
count and each ordinal, and tag 12 by the count and the ordinals. A count of
zero is refused when the node is checked. Semantic comparisons erase
coordinates but retain graph structure; they do not prove logical equivalence
between different graphs. Checked source edits can require identical ordered
graphs over matching function instances. Graph reads retain their positional
parameter and result types when proving equality. Query rendering names nodes
once, so shared DAGs have linear output rather than recursively expanded expressions.

A `test` function takes no parameters and returns unit. Control cannot fall
through endfn. Slice, str, function and dyn cannot be direct local/result types.
There are no source overloads, trait lookup or inference in checked IR; indirect calls use only sealed callable or interface descriptors.

A place is `LOCAL` followed by zero or more projections:

| Projection | Meaning |
| --- | --- |
| `deref` | Referent of a reference or owned box, the payload of an rc block, or the payload of the refcell a guard holds. |
| `field INDEX` | Struct field or statically bounded fixed-array slot. |
| `variant TAG FIELD` | Enum payload field, requiring a checked active-tag fact. |
| `index LOCAL` | Sequence element selected by a shared read of the initialized index local, even when writing the element. |

Projection types, mutability and index types are checked. A fixed-array
`field K` requires K < the declared length and selects the element type.
Unlike `index LOCAL`, its identity cannot change when a local is reassigned.
Dynamic indexing retains a runtime bounds check and remains a borrowed access;
moving or dropping through it or a reference rejects. Use replacement for a
borrowed element, or a fixed owned slot for partial array consumption.

### Fixed array slot ownership

Fixed slots use the same initialization state as struct fields. Moving or
strictly dropping a slot makes that path absent; a second extraction, read or
strict drop rejects with E_MOVE. Distinct literal slots are disjoint. A dynamic
index conservatively overlaps every slot, including when it is used to write
through an element's Box. Replacement or partial cleanup may address an exact
absent slot or its known ancestor; it cannot project through an absent or
inexactly aliased owner. Exact-slot assignment restores its initialized state.
Custom-Drop ancestors still forbid partial movement.

The independent interpreter raises `M_USE_AFTER_MOVE` when a value is moved while
one of its parts is absent. Only cleanup may take such a value.

A whole-array read, transfer, borrow or call requires all slots initialized.
Structural `drop`/`drop-if` of the original owner destroys only remaining
initialized slots, in declaration order. Branch joins retain possible and
definite absence separately; loop backedges require compatible slot state.
An early exit must explicitly retire the remainder. Returning with its live
owner shell rejects with E_IR, even when an untrusted producer omits cleanup.

No new IR operation, wire variant, array layout or transported presence mask is
introduced. Native flags live in the current frame; the interpreter independently
stores each element in a presence-tracked cell. Both are driven by checked
places, not a producer-supplied claim that a suffix was consumed. The checker
independently validates type, bounds, moves, aliases and complete exit cleanup.
See [qualification and future call contracts](../tests/affine-arrays/README.md).

## Operations

DST, SRC, LEFT, RIGHT and operands in argument lists are local indices.
PLACE follows the grammar above. Constructors, calculations, assignments,
calls and intrinsics consume operand locals even when their types are Copy;
use `read ... copy` to retain a value. Destinations must be uninitialized.

| Text after the source location | Effect |
| --- | --- |
| `unit DST` | Initialize unit. |
| `int DST VALUE` | Initialize an integer, bool (0/1), or valid Unicode scalar. VALUE remains a signed 64-bit bit pattern; a 128-bit destination sign-extends it for both signednesses. |
| `float DST BITS` | Initialize f32 or f64 from an unsigned bit pattern. An f64 destination has type ID 6, the f64 of the primitive prefix. All bits must fit the destination width. NaN literals are `0x7fc00000` for f32 and `0x7ff8000000000000` for f64. |
| `text DST HEX_BYTES` | Immutable module-lifetime str or exact-length u8-array reference; str bytes must be UTF-8. |
| `read DST copy\|move PLACE` | Copy a Copy value or transfer ownership from PLACE. |
| `borrow DST shared\|mut PLACE` | Create a checked reference and its loan. |
| `slice-borrow DST shared\|mut PLACE` | Borrow array/vector storage as a slice, or one value of the element type as a slice of length one. |
| `view-range DST shared\|mut exclusive\|inclusive START END PLACE` | Consume usize bounds and borrow a range; preserve source/parent loans. |
| `array DST ELEMENT ...` | Build an array of exactly the declared length. |
| `struct DST FIELD ...` | Build fields in declaration order. |
| `variant DST TAG FIELD ...` | Build the selected alternative and establish its tag. |
| `assign SRC PLACE` | Transfer SRC into writable storage. An existing owner needs explicit destruction first. |
| `drop PLACE` | Destroy initialized storage; structural cleanup skips moved children. |
| `drop-if PLACE` | Destroy only if this exact owned storage is initialized; projected ancestors must exist. |
| `unary DST OP SRC` | Typed scalar negation or complement. |
| `binary DST OP LEFT RIGHT` | Typed scalar arithmetic, bit operations, comparison or wrapping arithmetic. |
| `par` | Pair the two immediately following direct call records. Both inputs must already be available. |
| `call DST FUNCTION ARG ...` | Direct call with exact parameter/result types. |
| `bind DST FUNCTION ENV` | Consume a thin shared environment reference into a shared function reference. The checked target takes that exact environment type followed by the function signature parameters. |
| `invoke DST CALLEE ARG ...` | Consume a shared function descriptor and exact explicit arguments; invoke its checked target with the borrowed environment as its first argument. |
| `dyn-bind DST WITNESS SOURCE` | Consume a thin reference, concrete Box, `rc` or `weak` into the same kind of value of the interface. Preserve the loan and mode for references and transfer the allocation for Box. An `rc` or `weak` stays one handle of its block, so no count changes. |
| `dyn-call DST CALLEE SLOT ARG ...` | Consume the descriptor and explicit arguments; call the checked slot with its payload as implicit receiver and map every returned loan through the slot contract. |
| `tag DST SRC` | Read an enum discriminant without consuming the enum. |
| `tag-test DST SRC TAG` | Produce a boolean tag witness for a local enum. |
| `tag-test-place DST TAG PLACE` | Produce a witness for a projected enum place. |
| `intrinsic DST NAME ARG ...` | Apply one of the checked signatures below. |
| `if CONDITION`, `else`, `end` | Structured boolean branch. |
| `loop`, `end` | Structured repetition. |
| `break`, `continue` | Transfer to the nearest loop's exit or backedge. |
| `break-to DEPTH`, `continue-to DEPTH` | Select an enclosing loop; zero is nearest, and only loops count. |
| `return SRC` | Transfer the result after checking remaining owners and loans. |
| `trap MESSAGE` | Terminate with a located trap; there is no unwinding. Codes from R0016 use the zero-based lexical order of distinct message strings, so duplicating/reordering instructions preserves them. |

Unary `-` supports signed integers and both float types. Unary `!` supports integers and bool.
Integer binary operations are `+ - * / % & | ^ << >>`, comparisons, and
`wrapping_add wrapping_sub wrapping_mul`. Both float types support `+ - * / %`
and IEEE comparisons. Floating `%` uses the exact remainder after truncating
the mathematical quotient toward zero, preserving the dividend sign even
on zero. For a finite dividend and infinite divisor it returns the dividend.
A zero divisor, infinite dividend or NaN operand produces canonical NaN.
Char supports comparisons. Bool supports equality and logical/bit
operators. Comparisons produce bool. Floating-point negation flips the sign
bit, and binary arithmetic rounds to the declared precision with ties to even
and canonicalizes NaNs. Bit conversions preserve every bit.

For a 128-bit destination, `int DST -1` therefore produces all 128 one bits,
including for an unsigned destination. Other full-width constants compose two
`u64` halves with existing casts, a shift by 64 and bitwise OR; no new literal
instruction or widened textual operand is introduced.

Ordinary integer arithmetic and shifts are checked for every width, independently
of source debug configuration. Overflow, signed minimum negation, signed minimum
divided or reduced by -1, and a negative or excessive shift count trap `R0001`.
A zero divisor traps `R0002`. A 128-bit shift checks the entire count, including
its high half, against 128. Signed right shift extends the sign bit; unsigned
right shift inserts zeroes. Wrapping operations compute modulo the declared
width. Source release-mode choices must already appear as wrapping operations
or an explicitly masked shift count in the admitted IR.
Source scalar layout queries produce ordinary `int` instructions with a
`usize` destination.

Integer casts sign-extend signed inputs and zero-extend unsigned inputs when
widening, and truncate when narrowing; equal-width signedness changes preserve
the bits. Both 128-bit types accept casts from integers, bool, char and floats,
and cast to integers or floats. Integer-to-float and binary64-to-binary32 casts
round once to nearest, ties to even. A finite binary32 value widens exactly.
Between float widths, NaN casts keep the sign and high payload bits and quiet
signaling NaNs. Float-to-integer conversion truncates toward zero, saturates
outside the destination range and maps NaN to zero. The independent interpreter
validates these type and value rules.

The intrinsic signatures are checked in `src/check/kernel.vva` and `src/check/kernel/io.vva`:

| Intrinsics | Contract |
| --- | --- |
| `array_repeat` | Copy one element into a declared array of length at least two. |
| `vec_new vec_len vec_push vec_pop` | Typed array/slice/vector length, the byte count of a text behind a shared loan, and vector ownership operations; mutation requires an exclusive vector reference. |
| `vec_fill` | `(&mut Vec<T>, T, usize) -> ()` for a primitive scalar T: append that many copies. Exceeding the representable extent traps R0006 before any write. |
| `slice_copy` | `(&mut [T], &[T]) -> ()` for a primitive scalar T: overwrite the common prefix and preserve the suffix. The exclusive loan excludes overlap. |
| `split_at_mut` | Consume `(&mut [T], usize)` for sized T and return a non-Copy two-field struct. Each field has the input slice reference type. Check the cut against the length before lending either half. |
| `disjoint_mut` | Consume `(&mut [T], usize, usize)` and return a non-Copy two-field struct containing the same `&mut T` type in each field; T must be sized. Both indices must differ and be in bounds, otherwise R0003. The checker mints owner-bound sibling loans; no serialized partition identity is accepted. |
| `box_new` | Consume one value into Box of that exact type. |
| `rc_new` | `(T) -> rc T`: a new block with strong count 1 and weak count 0. |
| `rc_clone` | `(&rc T) -> rc T` or `(&weak T) -> weak T`: add 1 to the count of that kind and return another handle. The largest count, 2^64-1 strong or 2^63-1 weak, traps R0001 before writing. |
| `rc_strong_count` | `(&rc T) -> u64` or `(&weak T) -> u64` (unsigned 64-bit scalar): the number of `rc` handles. |
| `rc_weak_count` | `(&rc T) -> u64` or `(&weak T) -> u64`: the number of `weak` handles, also after the payload has ended. |
| `rc_downgrade` | `(&rc T) -> weak T`: add 1 to the weak count and return a weak handle, with the trap of `rc_clone`. |
| `rc_upgrade` | `(&weak T) -> rc T`: add 1 to the strong count and return a handle, with the trap of `rc_clone`. A strong count of 0 traps R0009. |
| `rc_unique` | `(&mut rc T) -> &mut T`: consume the reference and lend the payload exclusively. A strong count other than 1 traps R0009. If the block has weak handles, the payload first moves to a new block that has none, and they keep the old one with strong count 0. The loan on the handle lives on in the result, so nothing can clone, read or end that handle before the result ends. |
| `rc_take` | `(rc T) -> T`: end the last handle and return the payload whole, without destroying it. A strong count other than 1 traps R0009. Weak handles see a strong count of 0. |
| `arena_incarnation` | `() -> u64` (unsigned 64-bit scalar): mint the next nonzero execution-local incarnation. One counter shared by all functions and linked units, initially zero; exhaustion traps R0001 before returning or wrapping. No host operation or grant. |
| `cell_new cell_into_inner` | Consume a payload into `cell` or `refcell` storage of that exact type, with an unused borrow word; or consume the owned storage and return its payload. |
| `cell_get cell_replace` | `(&cell T) -> T` copies a Copy payload; `(&cell T, T) -> T` exchanges it. Both take a shared reference. |
| `refcell_try_borrow refcell_try_borrow_mut` | `(&refcell T) -> Option<guard>`: a non-Copy enum `None`, `Some(guard)` whose guard has the matching exclusivity and exactly the argument's reference type. |
| `replace` | Exchange through an exclusive reference and return the old owned value. |
| `swap` | `(&mut T, &mut T) -> ()`: exchange two separate places. Nothing is dropped. T is sized and holds no references: the loan behind each reference would have to move with its value. |
| `clone` | Copy a Copy referent that is not itself a reference or a slice; `read copy` through a dereference copies an inner reference. General source Clone dispatch is an ordinary call. |
| `str_len str_as_bytes str_from_utf8` | Byte length, immutable byte view, or UTF-8 validation preserving the source lifetime. |
| `text_from_utf8` | `(vec u8) -> enum`: the first alternative holds a `text` of the same bytes if they are valid UTF-8, the second returns the `vec` unchanged. |
| `text_into_bytes` | `(text) -> vec u8`: give up the text and keep its bytes. |
| `text_view` | `(&text) -> &str`: the whole text, without a check. The result carries the operand's loan. |
| `text_append` | `(&mut text, &str) -> ()`. The exclusive loan excludes a view of the same text. |
| `text_push` | `(&mut text, char) -> ()`: append the UTF-8 encoding. |
| `text_truncate` | `(&mut text, u64) -> ()`: keep that many bytes. R0003 before any write unless a character starts or the text ends there. |
| `char_from_u32` | Return None or Some(valid Unicode scalar). |
| `cast` | Checked scalar type combinations, including both 128-bit integers; references and capabilities cannot be cast. |
| `f32_from_bits f32_to_bits`, `f64_from_bits f64_to_bits` | Bit-preserving conversion between floats and unsigned integers of the same width, including NaN payloads. The f64 forms take or give type ID 6. |
| `f32_sqrt f64_sqrt` | `(f32) -> f32` or `(f64) -> f64`, with type ID 6 for f64: the IEEE 754 square root, rounded to nearest with ties to even. Negative zero returns itself. Any other negative operand and every NaN return the positive quiet NaN without payload, `0x7fc00000` or `0x7ff8000000000000`. |
| `u64_leading_zeros u64_trailing_zeros` | `(u64) -> u32`: the zeros above the highest or below the lowest set bit, and 64 for zero. |
| `u64_swap_bytes` | `(u64) -> u64`: the eight bytes in reverse order. |
| `assert` | Consume bool, returning unit or trapping. |
| `world_stdout world_stdin world_stderr world_process world_clock world_entropy` | Derive the named capability through an exclusive World reference; world_entropy returns owned entropy directly. |
| `terminal_raw terminal_restore` | `(&mut terminal) -> i64` saves and applies raw mode or restores the outstanding snapshot. Zero on success, negative errno on failure. A second raw operation returns -16 and preserves the snapshot. The execution host also attempts restoration at completion, including traps. See [terminal scope](terminal.md). |
| `terminal_size` | `(&mut terminal) -> i64` returns columns in bits 16–31 and rows in bits 0–15, or negative errno. |
| `terminal_wait` | `(&mut terminal, usize) -> i64` polls only standard input. Returns 1 on input, hangup or error, 0 on timeout, or negative errno. Milliseconds above 2147483647 return -22 before narrowing. |
| `entropy_fill` | `(&mut entropy, &mut [u8]) -> Result<(), i64>`: fill the entire slice from the kernel random source. |
| `world_arg_count world_arg_len world_arg_copy` | Read/copy byte arguments, excluding argv0, through an exclusive World or Arguments reference. Empty and non-UTF-8 arguments are preserved. |
| `environment_len` | `(&mut environment) -> i64`: length of the granted variable's value, or -1 when absent. Empty values have length zero. |
| `environment_copy` | `(&mut environment, &mut [u8]) -> usize`: copy at most the destination length from that same value; return bytes copied, zero when absent. No supplied lookup name or enumeration. |
| `world_exit_status` | Set the requested u8 process status through an exclusive World or ExitStatus reference; execution and normal cleanup continue, and the last value wins. |
| `world_directory directory_open directory_open_directory` | Acquire a root Directory from World, or a File/Directory beneath an existing Directory. |
| `world_open_executable` | `(&mut world, &[u8]) -> Result<file,i64>` opens a NUL-terminated path read-only and close-on-exec by ordinary host resolution, exactly as `world_directory` selects a root, so host links such as /bin -> usr/bin and sh -> dash resolve. It grants no Directory and no descendant path authority. The File is ordinary: opened O_RDONLY with no execute-permission check, which `process_spawn` leaves to the kernel. |
| `read_directory_open read_directory_open_directory` | `(&mut read_directory, &[u8] path) -> Result<read_file/read_directory, i64>`: exact read-only kinds; only regular files enter ReadFile. No writable File/Directory result substitution is admitted. |
| `read_file_len` | `(&mut read_file) -> Result<usize,i64>` observes the held regular file's byte length with fstat. A nonregular descriptor fails EINVAL and a negative size fails EOVERFLOW. The timestamp need not be representable. |
| `read_file_read_at` | `(&mut read_file, &mut [u8], usize offset) -> Result<usize,i64>` uses pread64 on the held file without moving the cursor. Only the returned prefix of the slice is written. Offsets above 2^63−1 fail EOVERFLOW. EOF returns zero. |
| `file_seek` | `(&mut file, i64 offset, u8 origin) -> Result<usize,i64>`: origins 0/1/2 are SET/CUR/END; others fail EINVAL. O_APPEND controls writes independently of the seek offset. |
| `file_modified_nanoseconds` | `(&mut file/read_file) -> Result<usize,i64>`: fstat of that held regular inode; Unix mtime nanoseconds, EINVAL for nonregular, EOVERFLOW for pre-epoch or unrepresentable time. |
| `foreign_run` | `(&mut foreign_command, &mut read_directory, &mut null_device, &[u8] argv, usize duration_ns) -> Result<read_file,i64>`: exact typed loans, immutable initial image, fixed kernel profile below, synchronous deadline plus kill/reap. |
| `foreign_image` | `(&mut foreign_command) -> Result<read_file,i64>`: fresh read view of immutable transformed initial ELF; checked code can hash these exact bytes. |
| `foreign_start` | `(&mut foreign_command, &mut read_directory, &mut null_device, &[u8], usize duration_ns) -> Result<foreign_session,i64>`: attached confined session; explicit argv encoding and retained read-only root. |
| `foreign_exchange foreign_finish` | `(&mut foreign_session, &[u8], &mut [u8], usize duration_ns) -> i64` exchanges exact framed bytes transactionally; `(&mut foreign_session, usize duration_ns) -> i64` sends input EOF and returns cached raw wait status. Negative results are errno; [full lifecycle](programs-foreign-session-contract.md). |
| `world_file` | `(&mut world, u8 selector) -> Result<file,i64>`: 0 anonymous file, 1/2/3 owned stdin/stdout/stderr, 4 running executable; closed standard streams produce closed Files. The narrow one-operand form `(&mut temporary_files) -> Result<file,i64>` can only create an anonymous read/write file using existing selector 0. A selector-bearing narrow form, missing World selector, shared receiver or different authority type is invalid IR. |
| `world_pipe` | `(&mut world) -> Result<(file,file),i64>` returns two distinct blocking, close-on-exec owners in read, write order. The runtime releases any partially acquired owner on failure. |
| `world_listen` | `(&mut world, &[u8]) -> Result<listener, i64>`: bind and listen on an exact IPv4 socket address. |
| `world_unix_listen` | `(&mut world, &[u8]) -> Result<listener,i64>` binds and listens on a pathname beginning with `/`, at most 107 bytes followed by exactly one NUL. The listener is nonblocking and close-on-exec. |
| `listener_accept listener_accept_nodelay` | `(&mut listener) -> Result<file, i64>` accepts a blocking, close-on-exec stream. The second requires TCP before accepting and disables Nagle before returning, closing the new stream on configuration failure. |
| `world_connector` | `(&mut world, &[u8]) -> Result<connector, i64>`: authorize one exact numeric IPv4 TCP destination. |
| `world_tcp_port` | `(&mut world, u16 port) -> Result<tcp_port,i64>`: nonzero outbound IPv4 TCP port authority, errno 22 for zero. No socket is opened. |
| `tcp_port_connector` | `(&mut tcp_port, &[u8] host) -> Result<connector,i64>`: exactly four IPv4 octets, with the owned authority supplying the immutable port. Other lengths return 22; caller bytes cannot carry a different port. |
| `connector_connect` | `(&mut connector) -> Result<file, i64>`: connect only to its authorized destination. |
| `connector_connect_deadline` | `(&mut connector, usize deadline) -> Result<file, i64>`: same destination, absolute monotonic nanoseconds; nonblocking connect, readiness and SO_ERROR, returning a blocking owned File or the fresh positive errno. Expiry returns 110 and every unsuccessful attempt closes its private socket. |
| `world_unix_connect directory_unix_connect` | `(&mut world/directory, &[u8] path) -> Result<file,i64>`: exactly one trailing NUL; absolute World path or confined Directory descendant. Returns a nonblocking close-on-exec stream. |
| `file_send_message` | `(&mut file, &[u8], Vec<file>, usize deadline) -> Result<usize,i64>`: consume all input owners on every result; raw bytes and SCM_RIGHTS, without framing. |
| `file_receive_message` | `(&mut file, &mut [u8], usize descriptor_limit, usize deadline) -> Result<(usize,Vec<file>),i64>`: affine success aggregate and File vector; transactional byte output and close-on-truncation ownership. |
| `listener_address` | `(&mut listener, &mut [u8]) -> i64` writes its exact sixteen-byte IPv4 local address and returns zero or negative errno. Invalid sizes and non-IPv4 listeners return -22 without writing the buffer. |
| `world_readiness` | `(&mut world) -> Result<readiness, i64>`: own a kernel readiness set. |
| `world_stop` | `(&mut world) -> Result<stop, i64>`: claim SIGTERM and own a nonblocking signal descriptor. |
| `stop_requested` | `(&mut stop) -> Result<bool, i64>`: consume a pending SIGTERM or return false; true remains sticky for this Stop. |
| `stop_target` | `(&mut stop) -> Result<u32, i64>`: identify the execution's explicit SIGTERM endpoint. |
| `file_set_nonblocking listener_set_nonblocking` | Exclusive handle and bool; set O_NONBLOCK on its open file description, returning Result<(), i64>. |
| `readiness_watch_file` | `(&mut readiness, &mut file, usize token, u8 interest) -> Result<(), i64>`: add or update a watch; interest is 0..3. |
| `readiness_watch_listener` | `(&mut readiness, &mut listener, usize token) -> Result<(), i64>`: add or update an acceptance watch. |
| `readiness_watch_stop` | `(&mut readiness, &mut stop, usize token) -> Result<(), i64>`: add or update a watch for unread SIGTERM. |
| `readiness_unwatch_file readiness_unwatch_listener readiness_unwatch_stop` | Exclusive readiness and corresponding exclusive handle; remove its watch, returning Result<(), i64>. |
| `readiness_wait` | `(&mut readiness, &mut clock, usize deadline) -> Result<Vec<(usize,u8)>, i64>`: owned token/event tuples by an absolute monotonic nanosecond deadline. |
| `directory_create_new directory_open_append directory_create_private` | `(&mut directory, &[u8] path) -> Result<file, i64>`: constrained exclusive create, create/append, or exclusive private create. The path has exactly one trailing NUL. |
| `directory_sync file_sync` | Exclusive Directory or File respectively; fsync its storage, returning Result<(), i64>. |
| `file_truncate` | `(&mut file, usize length) -> Result<(), i64>`: set the file length without changing its offset. |
| `file_lock_exclusive` | `(&mut file) -> Result<(), i64>`: nonblocking advisory exclusive flock, held until the last duplicate closes. |
| `file_lock_wait` | `(&mut file) -> Result<(), i64>`: blocking advisory exclusive flock, retrying EINTR; held until the last duplicate closes. |
| `file_set_private` | `(&mut file) -> Result<(), i64>`: fchmod to exactly 0600. |
| `file_duplicate` | Duplicate an exclusively borrowed File, sharing its offset and preserving closed state. Return Result<File, i64>. |
| `file_readonly` | Reopen an exclusively borrowed File read-only with a fresh offset at zero, preserving closed state. Return Result<File, i64>, with ESPIPE (29) for a pipe or FIFO. No path authority is granted. |
| `file_seal` | `(&mut file) -> i64`: F_ADD_SEALS with SEAL/SHRINK/GROW/WRITE, zero or negative errno; never accepts ReadFile or manufactures image authority. |
| `file_rewind file_executable directory_rewind` | Seek to byte zero or make a File executable; return zero or negative errno. |
| `directory_read` | Exclusively borrow Directory/ReadDirectory and read Linux directory records into mutable bytes; return count or negative errno. |
| `directory_create directory_remove directory_rename` | Mutate NUL-terminated basenames through exclusive Directory references. Reject slash, empty name, dot and dot-dot. Return zero or negative errno. |
| `directory_rename_new` | `(&mut directory, &[u8] old, &[u8] new) -> i64`: same held parent, validated NUL-terminated basenames, atomic absent-only rename. An occupied destination is never replaced; unsupported syscall/filesystem errors have no fallback. |
| `directory_open_regular` | `(&mut directory, &[u8] name) -> Result<file,i64>`: one validated basename; retain its inode without following a final symlink, require a regular file, then reopen that inode read-only. |
| `directory_identity` | `(&mut directory, &mut [u8]) -> i64`: require exactly 16 output bytes; write little-endian device/inode from the held directory. Invalid length, non-directory or any metadata error leaves every output byte unchanged. |
| `clock_read` | Clock plus mutable bytes of length at least 16. Write little-endian i64 seconds/nanoseconds from CLOCK_MONOTONIC; return zero or negative errno. |
| `clock_unix_seconds` | `(&mut clock) -> Result<i64, i64>`: signed CLOCK_REALTIME seconds since Unix epoch; negative successful timestamps remain distinct from positive errno. |
| `clock_unix_nanoseconds` | `(&mut clock) -> Result<usize, i64>`: CLOCK_REALTIME nanoseconds since Unix epoch, which may jump; negative or unrepresentable timestamps return EOVERFLOW (75). |
| `process_spawn` | Exclusive Process, shared executable File, NUL-separated argv, and four shared Files for stdin/stdout/stderr/fd3. Execute with empty environment; return Result<Child, i64>. |
| `process_try_wait` | `(&mut process) -> i64`. Nonblocking. Return one unowned Linux wait status plus one, zero for no ready unowned child (including ECHILD), or negative errno. |
| `child_wait child_terminate` | Exclusive Child. Wait takes a nonblocking bool and returns zero while running, Linux wait status plus one when reaped, or negative errno. Terminate requests SIGKILL; drop terminates and reaps a live direct child. |
| `child_request_stop` | `(&mut child) -> Result<(), i64>`: send SIGTERM only to the owned child without waiting; a reaped child returns ECHILD. |
| `stdin_read file_read file_write` | Use an exclusive authority reference and a byte slice; return i64 count or negative errno. FileRead accepts File/ReadFile; FileWrite requires File. |
| `stdout_write stderr_write` | Write an immutable byte slice through the corresponding exclusive authority reference. |

The native process and the interpreter's descriptor broker each poll only
their own children. The serial host assumes waitable SIGCHLD children, no
tracing and no competing reaper. A poll retries interrupted waits and saves
each managed exit in its owner's existing record before polling again.
Saving an exit requires no allocation. A positive pid becomes a negative
encoded status, which can never be signaled or matched as a pid. Child
signals then return ECHILD. Child.wait or Child.try_wait consumes the saved
status once. Worker and ForeignSession retain their ordinary wait, deadline
and cleanup rules. A native Child keeps the first page of its argument
mapping as a stable record until wait or drop. The broker uses its private
record as handle identity across pid reuse.

The [World fixture](../tests/fixtures/world/process_wait.vva) gives the
waiting host both owned and unowned children using Linux CLONE_PARENT.
Run `bash tools/programs-foreign-session-adversarial.sh --compiler target/valvalia`
to check [managed exits](../tests/fixtures/process/managed_wait.vva) against
the kernel's child list on both hosts.

Listener and Connector addresses contain exactly 16 bytes: bytes 0..2 hold AF_INET (2) as a
little-endian u16, bytes 2..4 hold the port as a big-endian u16, bytes 4..8 hold
the IPv4 octets, and the remaining bytes are padding. A zero port requests a
kernel-selected listener port. Construction rejects another length or family with errno
22. Connector additionally requires zero padding and snapshots the destination. Address queries require an exact 16-byte writable slice and reject another
length without writing it. No DNS lookup or outbound connection is implicit.

Listener is non-Copy and non-Data. Structural destruction closes its owned
handle; accepted Files follow ordinary File read/write/drop rules. Connector is
non-Copy and non-Data, but owns only an immutable endpoint: constructing or dropping
it acquires or releases no socket. Each connect returns a separate owned stream.
Capability acquisition results require a non-Copy enum with two alternatives: one success
field of the declared capability type, then one i64 errno field. Native capability
values occupy eight bytes except Stop, whose descriptor and sticky observation
occupy sixteen bytes. Owned descriptors are close-on-exec and promoted above
standard streams before exposure, preserving any originally closed stdio.
Interrupted operations retry; closing consumes the descriptor without retry.
The kernel determines backlog and resource limits.

Readiness is affine and non-Data. It owns only the wait set; dropping it does not
close watched handles. Registration borrows are temporary and retain no language
views. Tokens are caller data, never descriptors or authority. Interest bits are
1 readable and 2 writable; zero watches full close/error only. Other bits fail
EINVAL. Re-registering the same descriptor updates its token and interests.
Event bits are 1 readable, 2 writable, 4 closed and 8 error. Read interest also
reports peer write-half closure; write-only interest does not repeatedly report
that half-close while a response remains backpressured. Readable data may accompany
closure and must be drained before treating the stream as empty.
A nonblocking operation returns errno 11 when it would block; readiness is a hint,
so another operation must still handle that result. Aliases share O_NONBLOCK.
The kernel removes registrations on final open-file-description closure; when
aliases remain, explicitly unwatch before closing the registered descriptor.
Each wait returns at most 64 events, with no bound on registered handles. A past
deadline polls once without blocking. EINTR recomputes the remaining absolute
time. An empty result means the deadline elapsed without a ready event.

Every descendant path beneath an acquired Directory/ReadDirectory resolves with openat2
RESOLVE_BENEATH|RESOLVE_NO_SYMLINKS|RESOLVE_NO_MAGICLINKS: a symlink at any component
refuses with ELOOP (40), even when its target stays beneath the root, so no host follows
a link during lookup. Only openat2 ENOSYS selects the openat fallback, which also follows
no link and is otherwise stricter: openat2 admits an in-root `..` and empty components
(sub/../file, sub//file, a trailing separator) that the fallback refuses. It acquires every component
with O_NOFOLLOW, keeps each directory inode owned while opening its child, and
rejects absolute paths, parent/empty components and every symlink, including an
O_PATH final symlink; an intermediate link may report ENOTDIR (20) there instead of ELOOP. A `.` component is admitted by both routes. Unix socket lookup opens the leaf O_PATH|O_NOFOLLOW, which Linux lets return a final link even under RESOLVE_NO_SYMLINKS, so `directory_unix_connect` refuses a link identity with ELOOP itself and any other non-socket with ENOTSOCK (88) on both routes. Native execution copies the actual validated path length;
the independent broker splits/restores its private request payload. Both return
host allocation/open errors without a guessed path or component limit.
The two routes differ in what they prove. openat2 is one kernel-scoped lookup beneath
the held descriptor. The fallback authorizes each step from the directory descriptor it
already acquired: it shows descent through those held inodes, not continuous
reachability from the original root while another process renames directories across
its boundary, and neither route removes mount or hard-link aliases. Unlink and rename
act on a basename entry in a resolved parent and never follow that entry.
ReadDirectory and ReadFile are distinct affine, non-Data kinds. Reading and
directory enumeration accept their exact kinds; mutating, lock, executable,
duplicate and writable conversion operations do not. Read opens acquire O_PATH,
check regular-file mode on that inode, and only then reopen the same inode for
reading, so a named FIFO/device is never data-opened. mtime and contents refer to
that same acquired inode even after atomic replacement.

Absent-only rename uses Linux x86-64 renameat2 with RENAME_NOREPLACE in the
same acquired directory. Both names reject slash, empty name, dot, dot-dot,
interior NUL and a missing trailing NUL. It has no check-then-replacing-rename
path. Directory regular-open uses O_PATH|O_NOFOLLOW before fstat and data
access; symlinks, directories, FIFOs and devices refuse without a data open.
The retained identity descriptor stays alive through the read-only reopen.

Directory identity observes st_dev and st_ino from fstat of the same held
descriptor, requires S_IFDIR, and copies only those two u64 values after
successful validation. Kernel metadata is read into private scratch, never
directly into the caller's 16-byte result. The ordinary library helper
`std::io::directory_identity` returns `Result<[u8;16],i64>` and needs an
exclusive Directory borrow. These values describe a held kernel directory;
they may be recycled after release and do not enter semantic/image identities.

Storage creation preserves the Directory's acquired identity and constrains paths
with openat2 RESOLVE_BENEATH|RESOLVE_NO_SYMLINKS|RESOLVE_NO_MAGICLINKS.
create_new and create_private use O_CREAT|O_EXCL|O_RDWR; open_append uses
O_CREAT|O_APPEND|O_RDWR|O_NOFOLLOW, never truncates, starts at offset zero, and places each
write at the current end. A final symlink returns ELOOP (40), even if its target
would remain beneath the granted directory. Ordinary creation requests mode 0666; private creation
requests mode 0600 atomically, both subject to umask. Existing paths cause an
exclusive create to fail. set_private sets exactly 0600 regardless of umask,
restricting future opens but never revoking already-open descriptors. File sync
and directory sync are separate durability effects; directory sync opens a
readable descriptor for the acquired directory and may fail if that access is
unavailable. Advisory locks do not exclude noncooperating writers. Closed File
sentinels return EBADF for these effects without operating on inherited stdin.

Entropy is affine and non-Data. Derivation has no fallible acquisition; fill uses
kernel getrandom with flags zero, blocking until randomness is ready, and retries
EINTR and short reads. Empty slices succeed. On a later error, the filled prefix
remains changed and the rest is untouched; the interpreter preserves this result
rather than rolling back bytes. No userspace generator or entropy fallback is used.
Wall-clock seconds may jump; monotonic clock_read remains the deadline source.

Stop is affine and non-Data. Successful acquisition blocks SIGTERM and owns a
nonblocking, close-on-exec signalfd. It claims the signal for the execution
lifetime: dropping any or the last Stop closes only that descriptor and does not
restore the mask. Failure restores the previous mask and does not claim the
signal. Multiple Stops share the process pending standard-signal queue; delivery
is not broadcast and repeated signals may coalesce. Before its first true,
requested consumes one pending SIGTERM, returning false without blocking if none
is pending; later calls return cached true without consuming another signal.
Readiness reports unread SIGTERM as read bit 1;
after consumption the descriptor need not remain ready despite the cached result.

Native stop_target returns the actual program PID. The interpreter returns the
PID of its owned syscall broker, whose signal mask and queue implement the
interpreted execution's Stop contract. The CLI driver or wrapper PID is not that
endpoint: graceful interpreted stop must address the capability's published
target. The returned integer identifies an endpoint but grants no signal-sending
authority; child_request_stop takes an owned Child, never an arbitrary PID.

On the first successful Stop acquisition, execution records the previous SIGTERM
mask bit. Children and workers spawned after that claim restore exactly this bit before
exec, preserving every other mask bit; executions without a successful claim do not
change it. Thus an originally blocked SIGTERM remains blocked in them. Foreign commands
and sessions do not inherit a mask: they always start with no signal blocked.
This rule still applies after all Stops drop. Child stop requests do not wait or
change reaping ownership; live Child destruction still kills and reaps.

Unary, binary and intrinsic names form closed vocabularies. Unknown spellings
reject with E_IR_TEXT; wrong typed signatures reject at the checker. A type name
or integer constant cannot forge authority. Raw memory operations are available only through
the separately checked and sealed runtime interface.

### Dense slice intrinsics

These operations require the exact reference modes and scalar kinds below.
Each reference targets a shared slice type. Only an exclusive reference
permits writes. All operations use the shortest extent and preserve any
suffix. The [arithmetic contract](language.md#dense-slice-operations)
fixes rounding, NaNs, reduction order and empty inputs on every engine.

| Name | Signature |
| --- | --- |
| `i32_dot_u8_i8` | `(&[u8], &[i8]) -> i32` |
| `i32_dot_i8_i8` | `(&[i8], &[i8]) -> i32` |
| `f32_dot` | `(&[f32], &[f32]) -> f32` |
| `f32_dot_f16` | `(&[u16], &[f32]) -> f32` |
| `f32_to_f16` | `(&[f32], &mut [u16]) -> ()` |
| `f32_scale` | `(&mut [f32], f32) -> ()` |
| `f32_add`, `f32_mul` | `(&mut [f32], &[f32]) -> ()` |
| `f32_axpy` | `(&mut [f32], &[f32], f32) -> ()` |
| `f32_fma` | `(&mut [f32], &[f32], &[f32]) -> ()` |

For either integer dot let `n = min(a.len(), b.len())`. If `n > 65536`,
trap with R0003 before reading any element. Otherwise return the exact
mathematical sum of `a[i] * b[i]` over `0 <= i < n`, including zero for
an empty group. Each partial sum over distinct indices has magnitude at
most `65536 * 255 * 128 = 2139095040`, within signed i32. Reduction order
is free. Both arguments are shared loans and may overlap.

The x86-64 integer dots need only baseline SSE2. Unaligned loads read eight
bytes at a time, then four if available. Widen to signed words with zero
extension for u8 and sign extension for i8. PMADDWD forms signed i32 pair
sums directly. Saturating i16 pair sums would lose information even for two
`255 * 127` products. The last zero to three products use scalar instructions.
Neither a CPU probe nor an extra stack slot is needed.

The x86-64 floating-point selector assumes round to nearest, masked
exceptions and gradual underflow. Linux images whose checked input contains
dense floating-point operations probe once at process entry.
This includes linked units. The probe checks the maximum CPUID leaf, XSAVE,
OSXSAVE, AVX, FMA and F16C, then XCR0 bits 1 and 2 and leaf 7 subleaf 0
AVX2. It records the result in a zero-initialized process context word.
The advertised CPU features and OS state must stay available across CPU
migration for the life of the process. Only an enabled word permits the
unaligned eight-element loop. Short inputs, tails and unsupported CPUs use
scalar SSE2 and integer instructions. No extra stack space or host authority
is required.

## Ownership, loans and control

Parameters start initialized; other locals start absent. Reads require definite
initialization. Moves consume storage. All operands of an instruction move
together. No operand may be the referent of a loan another operand holds.
Reinitialization cannot overwrite a live owner. A function cannot return while
leaking an owned value. Custom destruction requires all fields it may inspect
to remain initialized.

Shared loans prohibit conflicting writes/moves; exclusive loans also prohibit
conflicting reads and loans. Dropping an owner releases the references in its own
fields and uses none of them, so a loan made through such a reference lives on
and keeps its exclusive footprint. This does not hold where a destructor can read
the reference, for a guard, or for a reference behind a box or in a list.
A reborrow keeps each ancestor's original storage
and access restrictions alive until its last descendant ends. A call that
returns a shared view of an exclusive argument is such a reborrow: until the
view and its copies end, other reads of the argument's referent are refused. This
includes the storage of the view itself when it was stored into that referent: only
a path through the exclusive reference reaches it. Moving the
descriptor transfers its ancestry. Dropping or overwriting it gives a later
occupant of the same storage no permission through the old loan. An ended
shared parent restricts a descendant only where their sources overlap; a
descendant reached through a copied shared reference keeps its own loan alone.
A shared `borrow`, `slice-borrow` or `view-range` copies each shared reference
it dereferences, as reading that reference into a local first would. The result
takes the copied loan's sources, parents and permissions. It keeps that loan's
whole footprint while it lives. It does not depend on the reference's holder
or on any holder read before it, so those may end or be written. Where that
holder is one of several places, the result keeps the footprint of the
reference stored in each. An exclusive reference on the path is not copied
and keeps its link; a result reached through a guard stays inside the guard.
The independent interpreter applies the same rule to the loans it tracks.
The checker refuses a shared borrow form with `E_BORROW` where it cannot copy
a shared reference on its path: one that lies inside a recorded source, which
a path that returned to its first holder leaves there, or one whose place is
not a readable `&T`.
A `slice-borrow` whose place has the element type of the result views that one
value. The types alone select this form, so no operand states a length: it is
one, also when the value is itself an array or Vec. The loan bounds the whole
value, and a path through the view never names a part of it. The element must
be sized and may not hold an exclusive reference or a guard. An exclusive view
of a non-Copy value is refused with `E_OBLIGATION` where a must-consume owner
in the program can carry that type.
A `slice-borrow` of a zero-length array covers no storage. The checker first
checks the access to the array. The view's loan then names no part of the
array and keeps no link to the loans that reach it, so the array may end or be
borrowed again while the view lives. The view conflicts with nothing. It may be
returned where a shared view of static storage may, and also as an exclusive
view where the result declares an input. The length in the type decides: a view
of an empty Vec and an empty `view-range` keep their owner's loan. A joined loan
keeps the sources of every path, so a path with an empty view frees nothing that
another path lends. See the [cases](../tests/conformance/empty_view/).
A `read` that copies a shared reference gives the copy the loan stored with
that reference. Where the reference is stored in a local place, the copy takes
that loan alone, also when the place is one of several. It keeps no link to
the holders it was read through, shared or exclusive, so those may end, move
or be written. The read of the path is checked once, at the copy. Where the
reference is outside a container class and behind an inexact call bound, no loan is stored with it
and its referent is named inside the loans of the holders on the path. The
copy then keeps its links to those holders: they excuse its reads, and an
ended holder's footprint still restricts it.

A **class** represents the shared references reachable by one normalized
path under an owner. Class paths follow fields, variants and box dereferences.
`each` represents every element of a vector, array or slice, including
literal slots. The owned type graph stops at references. Within a recursive
strongly connected component, ignore all internal edges and prefix each
exit with `knot TYPE`, where TYPE is the index of the type the edge leaves.
Renumbering a type table renumbers these too: a unit interface and each unit
that imports it have their own type order, and admission compares the contracts
after mapping one onto the other.
Thus embedding a subtree cannot give the same exit a fresh holder.
These two steps occur only in selectors and checker records. Binary projection
tags 4 and 5 encode `each` and `knot TYPE` respectively.

A class holds the union of all possible sources, with the ordinary joined
ancestry links and common permissions. A store loses exactness and partition
precision. Guard-linked references cannot enter a class. An indexed read
copies the class loan, including every compatible class below an inexact
bound. Where the bound also reaches the referent type through a stored
reference, the read keeps the bound itself and its links too, and a write
through such a bound is refused. A push or replacement joins the incoming origins. A pop returns
a copy of the loan. Removal and partial overwrites preserve the record.
Whole-owner moves rebase the holder, and whole-owner destruction ends the
record after cleanup. Classes may be empty. A class result selector allows
only a bounded or static origin.

When checking a shared read, `each` can stand for the very element an
exclusive loan names. The [local reference slot](../tests/conformance/loan_ancestry/tally_view.vva)
or a [parameter's entry referent](../tests/conformance/loan_ancestry/tally_field.vva)
can still be read if the paths separate at two fields of one record or
one variant below that element. Both paths must be exact and use only
inline fields and sequence steps up to the slot and the lent storage.
The stored loan, its possible sources and retained ancestors are checked
as usual. A loan of the [same slot](../tests/conformance/loan_ancestry/reject_tally_slot.vva)
still excludes the read.

A call can select both a shared record parameter and the referent of one
of its shared fields. A complete search for a copied view can account for
a bound with no matching class if it is exactly the inexact entry referent
of a field the search found, including its cut and partitions. The path
from the parameter traverses only fields of nonrecursive records. The
referent must contain no views, including hidden ones. The copy keeps that
bound inexact and joins all other matches and declared stores as usual.
See the [iterator case](../tests/conformance/container_views/bound_entry.vva).

An exclusive record parameter can hold a shared slice whose bound includes
the entry referent of [one field of its elements](../tests/conformance/own_stores/row_argument.vva).
Through nonrecursive record fields, one shared slice and further nonrecursive
fields, the same complete search can account for this entry if it already
found that element class. The field must be shared and its referent free of
views. A [copy of the slice](../tests/conformance/own_stores/row_copy.vva)
keeps the field's entry name as a bound, with the original cut. A store from
another input [still ties its lifetime to the slice](../tests/conformance/own_stores/reject_row_argument.vva).

A shared copy can also have an extra bound on text or on an array, vector
or slice of scalar values. Such storage holds no reference descriptors.
The search must be complete and find only local slots or parameter element
classes, with at least one loan to copy. The copy joins the whole bound
and its links with the matched loans and declared stores. An empty class
alone cannot justify this rule. For an element read through a shared
slice stored in one exact local field, the copy can use that slice's own
links when its inexact source bounds agree in full with the walk. The
path to the slice starts with at most one dereference and then follows
inline fields. The checker verifies read access at the copy and intersects
the permissions of the two loans. An absent alternative, a declared store
or another bound reached through a stored reference disables this rule.
See the [iterator](../tests/conformance/container_views/bound_sequence.vva),
[live bound](../tests/conformance/container_views/bound_sequence_live.vva),
[indexed copy](../tests/conformance/container_views/bound_sequence_field.vva)
and [write to its source](../tests/conformance/container_views/bound_sequence_field_live.vva).

A returned shared slice can have a local sequence and one or more local
integers as bounds. The integers cannot hold its elements. For an
[indexed read](../tests/conformance/container_views/slice_integer.vva),
the checker requires one complete match in the backing array or vector,
with a live shared loan at the same element and field path. All bounds
must name whole live locals without cuts or partitions. The paths to
the slice and within the element traverse only fields. The copy joins
the stored loan with the whole slice bounds and their links. This
[keeps the integer borrowed](../tests/conformance/container_views/reject_slice_integer.vva)
even after the slice descriptor is gone.

A [shared record in a sequence](../tests/conformance/own_stores/repeated_store_old.vva)
can have an extra bound that contains no views. A complete search for a direct
shared field must find a class elsewhere. The record must be nonrecursive and
unsealed with no hidden views. Its holder must resolve to one local element
class with only inexact sources. The extra bound must be one of those sources,
without a partition. Neither it nor the field's referent may contain views,
including hidden ones. The copy joins the whole element loan with the matching
field loans. The [extra owner stays borrowed](../tests/conformance/own_stores/reject_extra_owner.vva).

Direct calls can declare writes behind exclusive parameters. A vector setter
with destination parameter zero and source parameter one uses

```text
store-leaf 0 deref each from 1
```

A destination must be a canonical selector through exclusive parameter storage
to a shared reference. Each destination occurs once. Use `from static` or
`from INPUT [or INPUT ...]`, with the same selectors as a return leaf.
Binary origin tag 4 precedes the parameter index and ordinary leaf origin.
Store selectors participate in the checked interface even on a unit result.
Every external write, including a nested call, must preserve the entry name,
clear the reference or use a permitted source. The body conservatively reads
the entry name and all permitted sources even before the first write.
A view read below a replaced reference comes from what the body has put in that
slot, on any path to the read. An exact source is the new referent, so the read
names the same path below it. A bound shows some part of its storage: the read
names the path below every part that can be the new referent, and nothing if it
has none. A slice or an array lies wherever one of its elements does. Where the
parts have no finite list, the read names the whole source. Around a loop, a name
behind a second reference is widened to the declared source that covers it. A
result or a further store must declare these names
([accepted](../tests/conformance/own_stores/replaced_read.vvair),
[refused](../tests/conformance/own_stores/replaced_read_put_rows_forged.vvair)).
The caller resolves all inputs against one pre-call state, then joins them
into every possible destination. This also applies to a single exact field.
A stored view of an exclusive argument keeps the ended exclusive loan, as a
returned one does. Where the call also returns an exclusive view that covers
that loan and cannot be absent, the stored view is linked to this result
instead, and keeps its footprint when it ends.

From such a write to the end of the body, the view's referent stays lent: the
slot outlives the call, and no local holder records its loan. No later write,
exclusive use or exclusive result may reach the referent, also after the slot is
overwritten. Joins and backedges take the union. A split keeps its identity, so
the other half stays writable. Paths into different variants of one value do not
meet, except behind an element or a recursive step.
[Accepted](../tests/conformance/container_views/lent.vva) and
[refused](../tests/conformance/container_views/lent_grow.vva) cases.
The [container cases](../tests/conformance/container_views/) exercise
the contracts and both engines. Run
`bash tools/container-views-test.sh target/valvalia` to compare exact
diagnostics, round-trip emitted selectors, and test independent interpreter
refusals on unchecked IR.

A `&T` stored behind a parameter has no loan of its own either, but its
referent has a root of its own. The root is named by the path of the reference
and its dereference, the first shared one on the path, and it is not part of
the storage that holds the reference. A loan over that storage does not cover
the referent, and a loan on the referent does not freeze the storage. A copy
of the reference, and a shared borrow form that dereferences it, take the
referent as their source and keep no link to the holders read before it.
Three facts carry this. The caller lent the storage while the stored loan was
live, so no exclusive borrow or write of the storage reaches the referent. A
callee may change the referent only to a part of itself, or under a checked
store contract. The name continues to mean the entry referent and a read
includes every declared source.

When a store can copy a shared reference between variants of an enum behind
a mutable parameter, reading the copied referent can coexist with a mutable
loan of a field of the other variant. The referent lies outside the entire
parameter storage. A write to that field can likewise coexist with a live
copy of the shared reference. Every overlapping source of the copy must
name such an entry referent. Both paths to the fields must traverse only
structs and enums, and the storage path must be exact. The payloads can
reuse bytes, so this rule never separates their slots from each other.
See the [read](../tests/conformance/loan_ancestry/variant_view_read.vva),
[write](../tests/conformance/loan_ancestry/variant_view_write.vva) and
[slot conflict](../tests/conformance/loan_ancestry/variant_view_slot.vvair).

A shared view may replace a stored one without a contract when each of its
sources is static, or is the entry referent or an owned part of it, and it has no
parents. The caller goes on naming the lent referent and reads the views stored
behind it by their classes. So the referent's type, or a slice's element type, must
not reach itself through a reference, a cell or an erased type: the same type there
is another object whose views the caller does not name. An erased type in a box is no
such case: an owning dynamic binding refuses a payload with views, so nothing is
hidden there. A stored exclusive view
follows the rule for [taken views](#taken-views).

An access that reads the stored reference reads its storage, and
conflicts with a loan over that
storage as a read through a local holder does. Only a `&T` leaves the storage
of a parameter, a `&[T]` among them: the referent of an exclusive reference, a
guard's payload and a cell stay inside it. The root names where a referent came from
and separates nothing else. Two stored references overlap exactly where their
paths did before, and guards of one cell reached through both exclude each
other by the borrow word.

The [Lean model](../formal/referent-cut/README.md) transcribes an earlier
conflict test. It does not cover the rule for shared references copied
between enum variants. From the three facts it proves that an access
admitted by the modeled test touches no cell covered by a live exclusive
loan or by the retained footprint of an ended exclusive loan, unless the
accessing reference descends from that loan. It also assumes that
exclusive storage is a tree, which prefix overlap already relied on. That a
proven link names a loan the reference descends from is proved for the loans
borrows record, the ends of holders leave and joins and accepted backedges
keep. A holder with a loan on one path into a join only keeps that loan after
it and holds no reference on the other path; the model lists such a loan with
no reference, and the descent it proves between two references a run holds is
one on the path the run took. Such a holder is not live after the join and is
possibly live, so no access goes through it and it is no destination before it
ended; the model derives both from the liveness the kernel keeps. An
access through a holder that a join left several sources is covered: the walk
joins the links of its paths, and a link proven for the end of the path the
reference came by is a descent. A borrow through such a holder, exclusive or
shared, records a loan with the same property. That a proven link is a descent
is assumed for moves and calls, which the model does not have.
The kernel runs the test only against the loans its root index lists for the
roots of the access; the model proves that every loan the test refuses is
listed there, also where only a crossed storage conflicts, and leaves the
upkeep of the index to the kernel.

A source names a place exactly, or it is a bound over that storage. From an exact
name of local storage a walk goes on through the references stored there and meets
what an exclusive one lent, also behind
[a shared one](../tests/conformance/loan_ancestry/reject_exact_or_bound_shared.vva):
a view lent before the shared borrow stays. From a bound it stops at the storage.
The loan of a view stored in a container names only bounds, so a walk ends there
from either name, and [a cursor over a list](../tests/conformance/loan_ancestry/exact_or_bound_list.vva)
of such views needs no exact name.
A store into a container, and a slice of one value, turns the exact names of
the view into bounds. It therefore uses, as a call does, everything that the named
storage reaches. [A view lent before it](../tests/conformance/container_views/store_lent_box.vva)
through a reference stored there has to [end first](../tests/conformance/container_views/store_after_lent.vva).
Where both names of such storage meet, after a branch, at a loop header or in one walk, the loan
keeps both, and an access through its holder has to pass the checks of each.
[A second exclusive view](../tests/conformance/loan_ancestry/reject_exact_or_bound_view.vva)
is refused while the first lives and accepted
[after it ended](../tests/conformance/loan_ancestry/exact_or_bound_ended.vva). A bound
covers every other exact name of its storage.
A view [copied out through such a holder](../tests/conformance/loan_ancestry/reject_exact_or_bound_copy_sibling.vva)
joins the loans of every place that the holder may name, and keeps both names as well.

A call's result has a bound for its source, which names no field of the
referent. A link to an exclusive holder with such a bound therefore also keeps
the path taken from the holder's referent, where that path passes only fields,
variant fields and boxes and the value at its end contains no view, including
hidden views. A cell or a counted handle can occupy such a field. This separates
the [handle slots](../tests/conformance/loan_ancestry/fields_below_handles.vva)
even if their payload is shared. The path cannot follow a counted handle.
An index ends the recorded path early. Two uses do not conflict where
both have a proven link to the same loan, live or ended, and their paths part at
two fields of one value: `&mut p.x` and `&mut p.y` are apart
[when `p` came from a call](../tests/conformance/loan_ancestry/fields_below_vec_elem.vva).
Joins and loop headers keep the common part of two paths, and none where the holder
has [no loan on one edge](../tests/conformance/loan_ancestry/reject_fields_below_join_without_holder.vva). A holder in a class
records no path. A shared read may end at a stored reference or its direct
referent if that referent carries no views. The path stops at the slot. This
requires the copy rule to find the possible stored loans and prove that none,
including declared stores and retained footprints, overlap the exclusive bound.
Otherwise the slot may [hold a view of its sibling](../tests/conformance/loan_ancestry/reject_fields_below_view_alias.vva).
The read keeps the full bound for conflicts outside this comparison. A write
or an exclusive borrow never gains this proof.
The footprint of any other ended loan still restricts both uses. The Lean model
above does not have these paths.
See the `origin_` [ancestry cases](../tests/conformance/loan_ancestry/);
`tools/origin-rule-test.sh` checks their exact diagnostics.
Provenance tracks each reference leaf, its possible source bounds and its storage
identity. A copied descriptor may outlive the carrier from which it was copied
only while its actual referent and required parents remain valid.

Branches intersect definite initialization and union possible initialization,
moved fields and reference origins. A later operation must be valid for every
possible incoming state. This includes each reference that a path dereferences:
one that may have been moved refuses the access, whatever its referent is. A parent link permits access only to sources that
come from alternatives which proved it. A source that may also come from an
alternative without the link gets no permission from it, unless the linked
holder has no loan on that alternative. Any possible
dependency still restricts changes to reference storage. See the [ancestry cases](../tests/conformance/loan_ancestry/).
Conditional cleanup occurs where `drop-if` appears.
A loop backedge must restore its entry initialization and move state. Its
reference holders join the loop entry as they join after a branch, in four parts:

- **Presence.** An enum leaf may hold a view on one edge and be proven absent on
  the other. The entry then records both, and an access must be valid with the
  view present. A leaf with neither a loan nor evidence of absence on one edge
  refuses, and so does a leaf that is shared on one edge and exclusive on the other.
- **Origins.** The entry takes the union, retaining a bound when both a bound and
  its exact counterpart occur. A subset on a backedge is covered. A part that the
  body split off a view of the entry [takes that view's name](../tests/conformance/taken/nested_next.vva),
  with the splits that made the view. A bound that the header divides
  again takes the header's names, in the entry and on the backedge. Any other origin is kept
  as it is if it has no partition and names static storage, or a local or parameter
  root followed by fields and variant fields, at most one element, and at most one
  dereference: that of a shared reference stored in the parameter. A longer path
  could grow on every iteration. It becomes a bound on the storage before its
  first other step, as in a container class, so a cursor can walk an owned
  [list](../tests/conformance/loan_ancestry/loop_list_walk.vva) or
  [tree](../tests/conformance/loan_ancestry/loop_tree_walk.vva). There are finitely
  many such origins. A path through a guard is not widened. A
  [guarded cursor](../tests/conformance/taken/guarded_loop.vva) can forget
  a suffix of its partitions when that restores a known header source with
  the same origin, cut and exactness. This keeps the guard borrowed
  [until the item dies](../tests/conformance/taken/reject_guarded_loop.vva).
- **Links.** Links to live holders, and footprints of copied references, join as
  after a branch. A link to a loan that ended names its instruction, which would
  mean another loan in the next iteration. Only the entry can supply that
  identity. The joined origins can make the link redundant by covering its
  footprint at least as strongly. A [shared part](#taken-views) can retain a
  stronger exclusive footprint without a path or identity on the same header
  part. Such a link restricts access and grants none.
  An exclusive view reached through a loan that ended takes that loan's origins
  where they cover its own. An [exclusive cursor](../tests/conformance/loan_ancestry/cursor_update.vva)
  therefore replaces the loan it moves on through and claims the same storage:
  [the owner](../tests/conformance/loan_ancestry/cursor_owner_cut.vva) and
  [nodes behind it](../tests/conformance/loan_ancestry/cursor_behind.vva) stay unusable
  while it lives.
- **Permissions.** While a generic definition is verified, a call can retain an
  argument for a named region. A permission to use it survives where each edge
  grants it, has no such call, or retains nothing the loan overlaps.

Whenever the entry changes, the checker discards the loop's previous exits and
rechecks the body, including accesses before the assignment. This applies to
fallthrough and to every continue edge, including a targeted outer loop.
A branch on a variant that the known tag excludes, and whose views are proven
absent, is unreachable in that pass. A test [through a reference](../tests/conformance/loan_ancestry/absent_arm_reference.vva)
has this effect if every place that the reference may name is one exact local path
whose known tag excludes the variant. A loop entry often proves this for the first
iteration only; the recheck then covers the branch.
An ended holder's footprint that the descendant's own sources already cover,
at the same or stronger mutability, adds no restriction and is not kept, so a
loop that advances a view restores its entry loan. When a backedge loan
differs from its entry loan only because exact sources became bounds, the
entry loan widens to those bounds and the body is checked again. An exact name
through which something can be lent stays beside its bound, and a backedge that
would lengthen such a name is refused. Exactness only falls otherwise. Other loan differences still refuse.

A shared container class can also gain sources at a backedge. Its first
store can introduce the class even if the sequence was empty on entry. The
checker repeats the body and checks earlier conflicts against the union.

Copying a shared view from an empty class or extracting an absent enum
payload can leave explicit evidence of absence on a plain local or field.
A transfer from that exact place keeps the evidence when there is no loan.
A missing loan alone proves nothing. A loan arriving on a later iteration
still follows the copy and [prevents a conflicting write](../tests/conformance/container_views/reject_first_after_push.vva).
See [empty iteration](../tests/conformance/container_views/empty_reverse_copy.vva)
and [an absent item](../tests/conformance/container_views/absent_iter_item.vva).

When a local vector of views is provably empty, a direct indexed read has
no normal successor, even if the read selects [fields of the element](../tests/conformance/container_views/index_field_empty.vvair).
The same holds for a [shared element borrow](../tests/conformance/container_views/index_shared_empty.vvair)
through a shared reference to that whole vector. The reference must identify
one exact local. A slice, an inexact bound or a [choice between vectors](../tests/conformance/container_views/index_shared_choice.vvair)
does not establish that fact. The index and access must be valid, and the
ordinary runtime bounds trap remains. Only `vec_new`
establishes this proof. A whole move between locals transfers it. A mutable
borrow, a possible write or a move into a call or aggregate ends it. Every
incoming edge must agree, including loop backedges. A push therefore causes
the loop to be checked again with the sources of the stored views. An empty
class alone proves nothing about the length.

Enum payload access requires a tag witness that still identifies the same
storage. Replacing an enum or its witness invalidates that fact, as does replacing
a pointer that the witness reads on its way, even when the new pointer has the same
possible referents. Moves or writes to an index used by a witness also invalidate
it. An address keeps the element that its index chose when it was made, so an
operation through such an address records no tag. Joins retain only common facts.

A callee follows references to any depth. A call therefore uses every loan it can
reach from its arguments, exclusively only along exclusive references, and
invalidates the facts about all storage reached that way. Dropping a value does the
same for each part that has a custom destructor or an erased type.

A loop entry keeps only the tags and condition predicates that every backedge
still holds; when they shrink, the body is checked again from the smaller set.
Instruction shapes and type indices are validated even on unreachable paths.

### Sealed nominal declarations

A concrete nominal declaration can choose `struct sealed move`, `struct sealed copy`,
`enum sealed move` or `enum sealed copy`. The binary struct and enum tags are
48 and 49. Tag 47 (`struct consume`) also denotes a sealed declaration.
An optional `seal-members TYPE [FUNCTION ...]` row follows the complete type
declaration. Its local definition slots are strictly increasing. An absent or
empty row grants no access. Binary marker 50 precedes the member slot vector
and the ordinary type tag.
The unit binder assigns a local sealed declaration its manifest principal
and original type-table slot. It binds member slots to local function
identities. The authenticated `VVAUNIT7` interface carries this identity and
the member audit set through export sorting, import remapping, reexport and
restoration. The audit set includes private members without exporting them.
A client cannot select its principal with an instruction, source map, symbol
prefix or type name. A standalone IR input describes a single checking unit.

A client can move, pass, return, and borrow an intact value and use the
type's ordinary whole-value operations. Constructing a struct or variant,
borrowing or reading through a field, destructuring, and inspecting a tag
require a member definition of the defining principal. Every field step in a place has its own
enclosing type. The same rule applies inside image initializers and to
intrinsics that synthesize records from data. An indirect call checks the
selected callee's membership. Admission reports `E_SEAL` and the independent
interpreter traps with `M_SEAL` at unauthorized operations.

A returned-view contract is no access. Any function, in the defining unit or a
client, may name a reference leaf behind a sealed field as the origin of a result
or of a store. This names a borrow and reads no value. The borrow check proves the
contract against the body, and without membership the body can only meet it by
calling members. The cost is that a client's signature can name the position of a
provider's private view field, so reordering those fields invalidates the client's
admission.

The checker reports `E_SEAL` even for unexecuted body rows. The interpreter
checks accesses as they execute and reports `M_SEAL`. The following commands
select a closed provider and a separate raw client. The caller selects the
two input files. Bodyless client declarations request matching exports
of the admitted provider. This raw-file convenience treats the provider's
definitions as its exports. Source builds select exports through their
manifest and checked interfaces.

```sh
fixtures=tests/fixtures/sealed-units
target/valvalia check "$fixtures/foreign_construct.vvair" --unit-provider "$fixtures/even.vvair"
target/valvalia run "$fixtures/honest.vvair" --unit-provider "$fixtures/even.vvair" --engine interpreter
target/valvalia run "$fixtures/foreign_construct.vvair" --unit-provider "$fixtures/even.vvair" --engine interpreter --unchecked-ir
```

The honest invocation prints 42. The other two invocations locate the same
construction. Both execution routes share authenticated type and function
bindings. Their access checks are implemented independently.
See [unit boundary proofs](../formal/sealed-owners.md).

### Mutable sealed invariants

The ordinary borrowed witness for `dyn $std::marker::Invariant` selects the
sealed payload and its numeric `holds` member. The checker verifies the
signature and interprets the selected body in a total fragment of typed
comparisons over integer values, immutable slice lengths and the lengths of
vectors that the owner holds. A predicate
selector addresses initialized fields starting at the shared receiver.
The length of an owned vector is `vec_len` of a shared `borrow` of a path of
fields whose place has the checked `Vec { inner }` kind. A name or a layout
admits nothing. That borrow may feed only the length. The predicate reads the
whole field: an exclusive use of the vector, or of one element in it, opens
the owner like a write of a scalar field does. A literal slot of a fixed array
is a field step, as it is for a scalar operand: a predicate may read the vector
in slot 1 of `[Vec<u8>; 2]`. A write to literal slot 0 then
[leaves the owner closed](../tests/conformance/invariants/vector_other_slot.vvair),
and a write through `[j]` [opens it](../tests/conformance/invariants/forged_vector_slot_indexed.vvair).
An open owner closes without a guard only where the facts at that point prove
the predicate. After `at = 0` the predicate `at <= text.len()` holds for every
length, so an exclusive loan of the vector
[may leave that method](../tests/conformance/invariants/vector_any_length_loan.vvair).
Without the write it [may not](../tests/conformance/invariants/forged_vector_loan_returned.vvair).

An owner is *open* from the first exclusive use of a part that its predicate
reads: a write, a move, a drop, or an exclusive `borrow`, `slice-borrow` or
`view-range`. A part that the predicate never reads can be lent and changed
freely. An imported predicate counts as reading every part. Constructing an owner
opens it too, and a static initializer is closed data that the checker evaluates.
A proof or a guard closes the owner. While it is open, an operation may still use
a place inside it, read a tag, or lend the whole owner with a shared `borrow`. That
reference then counts as a name too. It may read a part, end, pass to another
local, or be the operand of the predicate itself. Any other use of it is a boundary.
Every other operation is a boundary, which requires the owner closed first:

- a place operand that is the owner or lies around it. Two index steps may
  select the same element, so they count as equal here;
- a local operand that is the base of the owner's name;
- a change of a local in that name, its base or an index. An assignment, a move, a
  drop, a consuming use or an exclusive borrow of the local is a change. A write
  through it is not;
- an edge to an instruction where such a local no longer holds a value;
- `par`, for each owner that either call would require closed on entry. Both
  calls use the facts from before the fork. A guard in one call cannot establish
  an invariant for the other. An unrelated owner may remain open, as may an
  owner whose field alone is lent to a call;
- `return`, for every owner behind a reference. Storage of the frame ends unseen.

A `drop`, `drop-if` or `assign` that ends exactly the storage of the owner is no
boundary, unless a destructor of the owner or of a value around it would run.

An operation that passes on the storage of an open owner, or of a value around it,
takes the owner along: an exclusive `borrow`, a `read` that moves, an `assign` of a
local to a local, and `replace`. The owner is then named through the new loan, or in
the destination of the move or replacement. It stays open under each name, so an old
value that is only dropped needs no check, and any other use of it does. A predicate
that was known to be false on the way stays so until a write. The end of the loan is
a boundary. An owner behind an index step inside the passed storage is
closed first.

An index step is named by what its local copies: another local, or the literal
that an `int` instruction put there. Statements that use `v[i]` or `v[0]` in turn
therefore name one element, and the end of a temporary index is no boundary. A
change of the copied local is one. At a loop edge the checker forgets the copies.
Different names may still select the same element, so a shared `borrow` of one counts
as a name of every open one it may be. Where
only some edges to an instruction leave an element open, the producer closes it
on those edges, because its index may be out of range on the others.

Apart from these copies, the name of an owner is the place as the instruction
writes it. The checker does not follow the loans that lead out of an owner, so a
write through one needs no attribution. This is enough because opening an owner
takes exclusive access to a part of it. Every other loan around the owner has
ended then, and a later one has to name the owner itself.

Facts follow the same names. A fact about a place comes from a guard, a
construction, or a read or write of that place as written, and any use of a closed
owner may assume its predicate. A fact ends when an instruction writes, moves,
drops or exclusively borrows an overlapping place, or changes a local that the
place mentions. A write through an exclusive loan therefore teaches nothing about
the place the loan came from. A shared reference in a local stands for the place
it lends until either changes. A join keeps the facts of every incoming edge and
the open owners of any, and a loop edge keeps no fact.

A guard evaluates `holds` on this owner and passes the result to an ordinary call
with `requires(Param(0))`. Only the success edge establishes the predicate.
A guard for another owner or a different method supplies no coverage. The
producer inserts a guard at the boundary. Where an exclusive loan into the owner is
still live there, the guard goes just before that loan begins, on every path that
opened the owner. A program is refused when no such point covers the boundary. Raw
IR must prove each boundary or contain a valid guard.

Inferred facts are local to checking. The [authenticated unit
interface](units.md#function-specifications) carries the nominal declaration's
member and predicate identity through remapping and restoration.

### Checked owned-family packages

The unit input extends ordinary Program rows with explicit PackageTemplate and
PackageInstance records. A template supplies stable family/operation keys,
ordered abstract parameter slots, its representation slot and a self-contained
Program.
An instance selects a locally admitted or authenticated imported operation, binds
its ordered actual arguments and representation, maps every template type and
names the concrete function. These descriptors are untrusted checker inputs. Ordinary
.vvair rows without a package descriptor remain concrete code.

The affine package admits one opaque owned type parameter. Its actual must be
sized and free of reference leaves and linear payloads. It may have a
client-defined destructor. The affine sealed family stores one `T`, `Vec<T>`
or prelude `Option<T>` field plus scalar fields. Own-family Drop is excluded.
Operations can borrow the family, index a vector, return a view with a checked
origin, and construct or inspect the selected Option envelope. The permitted
vector intrinsics are new, len, push and pop. Reference and Option auxiliary
types have a maximum nesting depth of five in the package schema.

The two-parameter fragment stores two opaque owned types in two private
direct fields in binder order. Actual bindings may coincide. A result tuple
retains each abstract position through substitution, with Copy derived from
its concrete fields. The ordered arguments participate in seal identity.

An operation can call one distinct helper. The checker binds every call
to the selected concrete body, checks its complete rows, and denies the
abstract helper access to the family representation and the parameter.
The concrete helper must be an ordinary local function. Dynamic dispatch,
callable parameters and recursive package calls are outside this fragment.

One owned parameter may carry an Ord requirement. Its helper may call a
distinguished abstract comparison slot with signature `(&T, &T) -> Ordering`.
The corresponding concrete call row selects an ordinary checked closure.
The checker verifies every reached body and follows its actual typed call
edges. It covers the three relative-order classes for integer input origins
and all pairs of tags for an unsealed fieldless Copy enum of up to three
variants. Only a bounded, acyclic closure of shared-input functions qualifies.
The comparator has no constructor privilege, host operations, mutable loans,
custom cleanup or reached trap. The proof allows at most eight functions,
128 rows and 64 locals per function, and 512 row transfers per input class.

The producer specializes admitted abstract rows directly, preserving moves
and cleanup even for a Copy actual. The checker requires exact correspondence
of signatures, locals, instructions, literals, places, contracts and mapped
types. A name or asserted brand grants no permission. Only the validated
instance frame can manipulate its original owner's family; ordinary client
and destructor frames retain their principals. Distinct family keys do not
unify, including within one owner and through reexports.

The public package contract includes a conservative cleanup bit per binder for
any drop of the parameter, its owning container, result tuple or family shell.
Changing that obligation changes the contract. Every admission also recomputes
concrete cleanup and host effects,
including on a semantic receipt hit. Sized owning capability leaves may be
actuals; references, guards, unsized values and dynamic views remain excluded.

Correspondence is checked afresh before semantic reuse. The consumer receipt
may replace certified instance bodies with their public signatures; native
identity retains concrete code and layout. Complete template bytes remain
authenticated in VVAUNIT7, separately from the public package contract.
The independent unit interpreter consumes validated instance bindings and
still enforces every representation access dynamically. A certified frame is
limited to its concrete family and the Option envelopes selected by its checked
type map. The checker and interpreter share the IR Option classifier, which
recognizes the prelude name prefix and checks the unsealed two-variant shape.
The checker rejects a mapped envelope that aliases the opaque actual.
E_PACKAGE identifies an invalid descriptor or correspondence; E_SEAL/E_MOVE retain their ordinary
access and ownership meanings. See [the bounded judgment](../formal/package-rule.md)
and [unit admission](units.md#checked-generic-families).

The closed `?Drop` package admits one opaque consume type and a sealed struct
with two fields of that type. Its auxiliary owning result may be the exact
two-field tuple `(T, T)`. Its body is checked at the opaque type, may select no
helper, and cannot synthesize or pass the opaque owner to another call. The
authenticated contract binds the linear parameter and the two-field declaration.
Every admission, including receipt restoration, checks the current abstract
body and exact concrete correspondence. Concrete Copy substitutions keep the
abstract moves and use the Copy tuple layout.

### Linear structs and containers

<a id="standalone-must-consume-structs-d5-prototype"></a>

The text type shape `struct consume` is a non-Copy struct with exactly one
scalar or affine payload. It carries an authenticated type flag (binary type
tag 47). The zero-field form represents an opaque owner. IR cannot construct,
call with, or drop a live opaque owner. The checker propagates obligations
through sealed structs, tuples, fixed arrays, affine enums and vectors,
including direct function parameters and results.

For cleanup at a join, a nonempty path of constant fields in a conditionally
live local is absent if every incoming edge proves that the root is dead,
that the path or a parent has moved, or that an earlier join proved the
same absence. Thus [moving the payload](../tests/conformance/linear_loans/join_payload.vvair)
and moving the whole owner on different edges permit `drop-if` of the local.
[Copying the payload](../tests/conformance/linear_loans/join_copy.vvair)
leaves it live. These facts give no permission to read or write storage.
An overlapping [refill](../tests/conformance/linear_loans/join_refill.vva)
clears the fact. A loop retains only facts supported on every backedge.

An array of such values
can be dropped only after every whole slot has left the array on every
incoming path. Only distinct, constant field projections count as evidence.
An empty array needs no moves. The type table may describe an
[unused slice](../tests/conformance/linear_loans/unused_slice.vvair) of such
elements. No other type may name that slice, even in a
[reference](../tests/conformance/linear_loans/borrow_slice.vvair). Unsized
types cannot be locals or direct results. The checker refuses unsupported storage edges,
dynamic erasure, custom Drop and intrinsics other than the checked vector
transfer operations and whole enum exchange. For an affine enum containing
visible owners and no views, `replace` consumes a new enum of exactly the
referent type, installs it and returns the old one. Both values retain their
own obligations. [Repeated exchanges](../tests/conformance/linear_loans/enum_refill.vva)
on a direct parameter share a variant fact only at its exact entry origin.
Rebinding the parameter or a [possible write](../tests/conformance/linear_loans/enum_refill_alias.vva)
to its referent invalidates that fact. The enum loan has the same restrictions on its origin,
storage and return as a direct owner loan. The type table may describe an
[unused reference to such a loan](../tests/conformance/linear_loans/unused_nested_loan.vvair).
No other [type](../tests/conformance/linear_loans/nested_loan_field.vvair),
[parameter](../tests/conformance/linear_loans/nested_loan_parameter.vvair),
local or result may name that description, even in unreachable code.
A direct exchange of a linear owner or a non-Copy owner payload remains forbidden. Indirect signatures and captured environments also
exclude loans that provide access to a linear owner. A reference
to a linear owner with a visible payload may live in a direct local or
parameter. The loan starts from a whole local, or reborrows such a loan. Its
payload can be reborrowed, and `assign` can update a `Copy` part of a payload
that is still present.
At each reachable instruction the
checker resolves descriptor origins and records writes, extraction of the
affine value at a place, removal of storage strictly inside a place, and
escaping aliases. `vec_push` writes and consumes its receiver descriptor.
`vec_fill` and `slice_copy` do the same with their first operand.
`vec_pop` also removes from inside its receiver. Copies and releasing a
descriptor leave the owner live. A protected loan is one whose referent is the
payload of an owner or a part of it. Its aliases may not escape, except that a
function may return a shared loan whose referent type reaches no owner, no
opaque obligation and no other reference, and is neither `dyn` nor a function:
such a loan only reads, and it keeps the owner lent. A slice counts by its
elements. The payload itself may not be extracted. Parts may be extracted or
removed. The checker refuses at the instruction or direct call that performs the
operation.

A loan with a bounded source is treated as a loan of the payload if an owner
lies in or behind the bound and the referent type can occur in an owner's
payload. If the bound is a payload without an owner in it, a referent of
another type is a part, and one of the payload's own type may be the payload.

Each summary is indexed by input reference leaf, with field and variant paths
for affected storage. A path denotes its subtree. Dynamic or unresolved paths
widen to their visible prefix, and paths longer than 16 steps widen to the
first 16. An extraction whose path was widened becomes a removal at the prefix.
A removal that a callee performs behind a loan stored in its input counts as
extraction of that loan's referent, because the row does not name which part. The checker composes reachable calls to a fixed point using the
numeric callee operand and the resolved argument origins at each site.
Optimizer recheck recomposes these calls even when the caller body is reused.
The same write paths support a frame check at a selected call site. Writing a
field and restoring its value still counts as writing it. See
[unit interface restoration](units.md#what-an-interface-proves)
for separate compilation.

The checker follows the payload's declared type graph, including indirect and
recursive edges. It rejects `cell` and `refcell` because
a shared loan can replace their contents, and `rc` because its handles share storage. It also rejects any reachable
`dyn` type: a witness can hide such storage behind a shared receiver method.
This restriction applies even when the current witness is cell-free.

A marked token belongs to its declaring checking unit. A client can receive
and forward it to an exported operation. The exact field move that discharges
the token requires a body in the owner unit. Both unit admission and the
independent interpreter enforce this rule on raw IR.

Normal drop/drop-if requires each possible live owner to have its field
definitely moved. Dropping a live projected payload directly is refused.
A whole-value move transfers the obligation, and a field move explicitly
discharges it. A scalar copy leaves the obligation live. An enum cleanup
considers each variant still possible at the current place. A vector cleanup
requires proven emptiness at that exact origin. `vec_new` establishes the
fact, and a `None` tag on the corresponding `vec_pop` result establishes it
for the resolved local receiver. Writes and possible mutable aliases kill
the fact and its result association. Joins and loop headers intersect facts.
A variant payload stays absent at a join when each incoming edge moves it
or proves that its variant is inactive. For a direct linear enum local with
exactly two variants, the false edge of a still-valid tag test establishes
the other variant. This also covers a conditional with no explicit else arm.
The rule uses existing possible/definite ownership at branch
joins and normal returns, without hidden continuation state. A join may
conservatively refuse when existing facts cannot prove extraction on every
live path. Trap edges are exempt, as with ordinary cleanup. The flag does not
establish a protocol's behavioral law, trap freedom, liveness or cross-process
rollback; those require separate evidence. Backends have no new execution
operation.

The independent interpreter applies these rules to the values it holds and
raises `M_OBLIGATION`. An owner may be dropped only after its payload left it.
The payload may not be dropped in place, restored after it was taken, or, unless
it is `Copy`, replaced. A loan may not move an owner or its payload. Parts of a
payload may change. The [forged cases](../tests/conformance/linear_loans/) run
with the checker off through `tools/linear-owners-test.sh`.

The [ownership proof and runner](../formal/check-obligation.sh) replay the
token-bearing delivery rows and their controls with Lean 4.19.0. Set `LEAN`
to the executable and run `bash formal/check-obligation.sh` after bootstrap.
The [provider-law design](../formal/obligation-provider.md) gives the proposed
authenticated-unit and compensation checks for this specimen.

## Interior mutation

A shared reference freezes only the bytes outside cells. `cell_get` and
`cell_replace` are single steps that never produce a view of the payload, so
no loan can observe the exchange. A cell's payload has no place at all: a place
projection through `cell` or directly through `refcell` is invalid IR.

A refcell's borrow word counts live shared guards, or is -1 while its one
exclusive guard lives. `refcell_try_borrow` yields `Some` and adds a reader
when the word is nonnegative and below the 64-bit signed maximum.
`refcell_try_borrow_mut` yields `Some` and stores -1 when the word is zero.
Both otherwise yield `None` and change nothing. A guard is released by the
ordinary `drop` instruction, directly or through structural destruction of an
aggregate that holds it: a shared guard subtracts one reader, an exclusive
guard stores zero. There is no other way to construct, copy or discard a
guard, so the word is zero whenever no guard exists. The reader bound is
implemented by both engines but cannot be reached: every live guard occupies
distinct storage. Conflict is a value; a trapping acquisition is source code
that matches `None` and executes `trap`.

The guard's sealed leaf carries the shared loan of the consumed reference, also
for an exclusive guard. The existing loan rules therefore reject moving,
dropping, assigning or exclusively borrowing the refcell, or an owner that
contains it, while any guard exists. The leaf has a holder identity for
provenance and returned-view contracts (`field 0` of the guard) but is no
place: it can be neither read nor overwritten. Source-region transport checks
use the same provenance-only leaf type and propagate acquisition origins;
accepting that leaf as region evidence never permits an instruction projection.

`GUARD deref` is the payload. Its origin is the guard's own storage, as for the
payload of a Box held there, never the refcell's origin. A view derived from it
is a loan on the guard: the guard cannot be moved or released while that view
lives, and the view cannot be returned unless the guard itself is behind a
parameter reference under an ordinary returned-view contract. The payload is
read-only through a shared guard. Through an exclusive guard it is writable
only by a writable path to that guard. Moving out of or dropping the payload
through a guard is rejected exactly as through a reference. Exclusion between
guards of one refcell is the borrow word's runtime property; the static rules
above bound every payload view by one guard's lifetime.

Native storage places a cell's payload at offset zero and a refcell's payload
after its eight-byte word at the payload's alignment; unit claims derive the
same layout independently. The interpreter keeps each payload as a separate
storage root and gives each guard a lease on it, so it independently refuses a
guard released under a live view, a refcell consumed or destroyed while
borrowed, and a release that disagrees with the word.

## Shared owners

A value of type `rc T` is a handle: the address of a block that holds two counts
and a payload. Handles are never Copy. `rc_new` makes a block with one handle,
`rc_clone` makes another, and so does `rc_upgrade` from a weak handle. `drop` ends
one, and `rc_take` ends the last one. No other instruction makes, copies or ends a
handle, so the strong count equals the number of initialized handles.
`drop` subtracts first. At zero it runs the payload's complete destruction and
then releases the block, unless weak handles are left. A handle that is live needs a `drop` before it is
overwritten, and `return` refuses a live handle, as for a box.

A `weak T` is a handle of the same block that does not keep the payload. It has
no `deref`: `rc_upgrade` makes an `rc T` while one is left. `rc_downgrade` and
`rc_clone` make weak handles, and `drop` ends one without running any
destructor. The strong count is 0 as soon as the payload's destruction starts, so
a destructor cannot revive it. The block is released when both counts are 0 and
that destruction has finished. A cycle in which one link is weak is freed.

`HANDLE deref` is the payload. Its origin is the storage of the handle it was
read through, as for the payload of a box, so a view of it is a loan on that
handle: the handle cannot be dropped, moved, overwritten or exclusively borrowed
while the view or a refcell guard made from it lives, even if another handle
keeps the block. Nothing below that `deref` is writable or may be moved out or
dropped. Allowed are Copy reads, shared borrows and tag tests. A cell in the
payload changes through its own operations. `rc_unique` is the only exclusive
path to a payload and `rc_take` the only way out of a block. Both need a strong
count of 1 and leave no weak handle that could reach the payload. While two handles live, the payload's bytes outside cells therefore stay
fixed. A payload can be open in the sense of its
[sealed invariant](#mutable-sealed-invariants) after a write through `rc_unique`,
so `rc_clone`, `rc_downgrade` and `rc_take` are boundaries for it.

`dyn-bind` turns an `rc P` into an `rc I` and a `weak P` into a `weak I`, for an
interface I with an empty cleanup ceiling and an owning witness of P. A weak handle
needs that witness too, because an upgrade can make the last owner. Nothing turns
them back. `rc_new` and `rc_take` need a sized payload. `rc_unique` lends an erased
payload, but cannot move one of unknown size, so it traps R0009 while weak handles
are left.

Every other payload is a sized value. At any depth it holds no reference, guard,
must-consume owner or visible capability, and an owning `dyn` in it must have an
empty cleanup ceiling. Such a `dyn` may hide a capability whose end does nothing;
its slots still declare their authority. The same holds for the T of `weak T`.
A must-consume payload holds no `rc` or `weak`. Every drop of an `rc` is
charged with the payload's complete cleanup, because it may be the last. The
counts are not atomic: `par` refuses an `rc` or `weak` at any depth of an input or a result,
and a unit's [admission key](units.md) records for each foreign sealed type
whether `par` accepts it. Image data and package actuals refuse both.

A cycle needs a cell, because every handle in a payload is otherwise older than
its block. The blocks of a cycle are never freed.

Native storage holds the strong count at offset 0 and the payload at 16, or at
its own alignment if that is larger. The word at 8 is twice the weak count, plus
1 until the payload has been destroyed or taken, and the block is released when
it becomes 0. A handle of an erased payload has a second word, the table address
that an owning Box has. No alignment exceeds 16, so its payload is always at 16. A load inside a cell of a block must be repeated
after any call, drop or cell operation: another handle may have changed it. The
interpreter keeps the counts and the payload as separate storage roots. It refuses a
handle that outlived its block, and any write, move, drop or exclusive borrow of
a payload whose strong count is not zero, except through a loan that `rc_unique` made.

[Accepted handles](../tests/conformance/rc/ir_handles.vvair),
[weak handles](../tests/conformance/rc/ir_weak.vvair) and
[forged programs](../tests/conformance/rc/).

## Paired calls

A `par` and its next two `call` records form one instruction for scheduling
and rewriting. Each call retains its own source site, signature, contract,
argument consumption, result and cleanup rules. A producer may assemble
the results with an ordinary `struct`. A malformed pair is invalid even in
unreachable text. Control cannot enter the second record separately.

Check all arguments in the same incoming state before consuming any. All
argument and destination locals are distinct. The combined loan set must
permit every move and every access. Compare the resolved origins of each
exclusive loan with the other arm, including reborrows and partition evidence.
An input may be an exclusive view. Inputs and results may hold shared views at
any depth. Each result takes the origins its call's
[return contract](#returned-views) names, and the callee's body proves them. Walk the complete type graph, including unused variants
and the referent of every view: it consists of scalars, text, slices, arrays,
structs, enums, boxes, vectors and shared views. This excludes a stored
exclusive view, interior mutation, shared owners, capabilities and erased interfaces.
Every loan an input reaches joins the simultaneous set: the leaves it holds,
then the leaves in the storage each of those addresses.

The checker independently verifies the direct call and destructor closure
against empty host authority and rejects arena incarnation, opaque bodies
and erased dispatch or construction within it. A declared empty host ceiling
cannot conceal arena use. Recheck these properties after body reuse. The
interpreter and serial lowering execute both call records in order, stopping
on a trap. [Control cases](../tests/conformance/par/) include otherwise
valid serial IR with an owner and its loan, a parent and its reborrow, a
dependent call, a missing call, a RefCell and a nonempty authority contract.
Each `view_*` control stores a refused view one level below a direct input
or in a result.

## Borrowed calls

A shared function reference is a two-word descriptor: the environment address
and the target address. It owns neither the environment nor an allocation. Bind
preserves the actual environment loan, nested reference dependencies and parent
loans; erasure does not assert equality of the concrete and function referents.
Copy, aggregate storage, reborrowing and ordinary returned-view contracts retain
those dependencies. The environment must remain live through every invocation.
Function referents are unsized and non-Data, and have no mutable reference,
by-value constructor or container representation. Source formatting keeps its
implementation marker and descriptor fields private.

Binding requires a non-destructor target with the exact signature. Its effective
host authority, using its declared ceiling when present and otherwise its derived
closure, must fit the function type's advertised set. This obligation applies to
every Bind, including constructions in unused functions. Construction does not
execute the target. Invoke contributes the advertised set independently of which
concrete target is visible, and checks the descriptor's borrow with all arguments.
Imported signatures and summaries must match authenticated producer interfaces.

The independent interpreter derives concrete body effects and validates every
function declaration before trusting its ceiling. It checks each selected type
contract separately, so success with a broader type cannot authorize a narrower
one. It also validates descriptor metadata, environment cells and signatures.
Native emission and unit linkage retain the existing target relocation and ABI.

An empty interface still permits allocation, mutation through existing cell
access, traps and nontermination. Contracts never supply capabilities. Results
cannot return views; the descriptor's own returned-view contracts remain ordinary
loan contracts. The source form is a shared borrowed closure coerced to
`&fn[OP,...](Args) -> Result`; omitting the list means empty authority. Generic
Fn/FnMut/FnOnce calls keep their concrete specialization route.

## Trait interfaces

An interface is a `type NAME dyn [drop-authority OP ...]` block containing ordered
`slot NAME shared|mut RESULT PARAM ... [authority OP ...]` declarations, followed
by `endtype`. Omitted sets are empty. These canonical operation vectors belong
to type identity and contain no diagnostic locations.
The receiver is implicit input zero; explicit parameters start at one. Each slot
has exact monomorphic parameter/result types and a unique nonempty diagnostic
name. Its return contract follows the slot as `slot-from static`,
`slot-from INPUT [PROJECTION ...]`, or one `slot-return-leaf 0 ...` per
result reference leaf, using the ordinary `bound`, `exact` and `static`
syntax. A contract is present exactly when the result contains views.
Receiver-derived origins must select input zero without projections and remain
bounded: erased and concrete pointees never acquire an exact type identity.

A top-level `witness owned|borrowed INTERFACE PAYLOAD none|DROP_FUNCTION METHOD ...` binds
one exact interface and sized concrete payload to one exact checked function
per slot. Witness indices follow declaration order. The optional drop entry
must equal the payload's registered custom destructor. Its explicit ownership
mode must match the binding destination. An owning binding must
consume a completely initialized `box PAYLOAD` and produce `box INTERFACE`.
The exact concrete box type proves the allocation layout. The allocation's
sealed allocator header supplied by `box_new` remains intact across erasure.
The IR exposes one owner drop, which runs the complete cleanup before release.
Projecting a `dyn` place out of an owner permits borrowing; a standalone drop
of that payload refuses.

The checker validates every witness, including unused records, after validating
the shared type/function graph. Receivers substitute precisely `&Payload`
or `&mut Payload`; every other parameter and result type must match the
slot. Returned-reference leaves may narrow their declared source alternatives,
but cannot widen them, claim exact erased identity or obtain exclusive access
from static/shared storage. A concrete stored-reference origin under the
receiver is shortened to the outer borrowed-object lifetime. All bodies still
obey the ordinary external-view-write restriction. A target with a
`store-leaf` contract refuses at witness admission and at callable binding.
Dynamic result contracts support inline leaves only. A class selector on
a slot or its concrete target requires a direct call. A recursive selector
requires access to every seal within the component it crosses.
An owning dynamic binding cannot erase a concrete payload containing views.

Capabilities in payloads, parameters and results retain ordinary ownership and
returned-origin checks. Each method target's effective host authority must fit
its slot. Every owning witness, including unused ones, separately proves that
custom destruction plus complete structural payload cleanup fits the interface's
drop set. Nested owning dyn values consume their own drop promises; references
stop cleanup traversal. Borrowed witnesses acquire no owning cleanup obligation.
DynCall consumes the selected slot promise; constructing a descriptor charges
no latent methods. Owning cleanup consumes the type's drop promise even in a
unit with no visible concrete witness. Bare `dyn` has no owned value layout. Ordinary `borrow` reborrows a reference or the payload of
an erased box, preserving its immutable witness and full loan ancestry. Its
receiver mode must exactly match the selected slot at `dyn-call`.

Native dyn references and boxes contain a payload address and an immutable
table address. An erased `rc` or `weak` holds its block address instead. Tables reside in the read-only code segment and contain checked
relative code entries. The owning table's drop entry runs the usual concrete
cleanup before the allocator releases that same address. Indirect method
dispatch uses the ordinary thin receiver, argument and scalar/aggregate result
ABI. The interpreter independently validates signatures, effects and returned
origins before entry execution, then checks witness IDs, concrete cells and
loans during binding, reborrowing, dispatch and drop. Unit interfaces retain public
slot contracts; serialized implementations, proof reuse and native fragment
identities retain all slot/drop sets, witness ownership modes and linkage.
Canonical source/text set order and diagnostic movement do not change meaning.
A changed witness cannot reuse
an old body proof or table.

## Dynamic disjoint element loans

`intrinsic DST disjoint_mut SLICE_REF FIRST SECOND` is one checked operation.
It consumes an exclusive slice reference and two usize locals. Its result is a
non-Copy struct with exactly two fields of the same exclusive element-reference
type. Slice, str, callable and dyn elements are unsized and refuse this signature.
Both engines check inequality and both bounds before exposing either reference;
zero-sized elements are distinguished by logical indices, not pointer bits.

`intrinsic DST split_at_mut SLICE_REF MID` consumes an exclusive slice
reference and one usize local. Both fields of the non-Copy result must have
the exact input reference type ID. The same element sizing rules apply.
For input address `p`, element stride `s`, length `n` and cut `k`, both engines
trap R0003 if `k > n` before issuing either loan. Otherwise the left descriptor
is `(p, k)` and the right descriptor is `(p + k*s, n - k)`. Neither empty
half permits an element access. Both still borrow the owner.

For either operation the checker first proves that the consumed slice has exclusive access to its
actual owner footprint. It gives both result leaves that same conservative
footprint, parent ancestry and scoped permissions, then appends opposite sides
of one checker-private partition to their source bounds. Partition identity is
an instruction position within the checked function, that of the intrinsic, of a call
that returns separate parts or of a join (below), never a source
coordinate, scalar comparison fact, type name or producer annotation. Two bounds
are separated only when their first different partition edges are siblings of
the same operation. Each bound's nested path is conjunctive. Alternative bounds
remain separate at joins, except that a bound covers the parts that later splits
took from it, so [a split after a branch](../tests/conformance/taken/conditional_next.vva)
divides the whole. Before a call splits a holder, alternatives of the same
origin and cut whose paths first differ at different sites widen to their common
partition prefix. The call can then divide [what both branches left](../tests/conformance/taken/both_arms_advance.vva).
Different sides of the same split stay separate. A parent proved for only some
alternatives prevents widening.
Ordinary owner/index access has no such partition and
continues to overlap both leaves.

Moves, reborrows, aggregates and parameter-derived lending retain this metadata.
A static split site cannot execute again while its partition remains in a loan
or retained source-region effect; a loop
backedge may only widen their exactness or divide them again. Neither result nor any
descendant may outlive its owner. Push, pop, replacement, movement and
destruction of overlapping collection storage refuse
while either result remains live. Ending both loans permits relocation, but a
later operation must check fresh indices against its new exclusive input.
There is no detached witness that can survive owner replacement.

A partition is a claim of one state: the parts of a bound with different sides are
disjoint there. Where a plain join would make two holders overlap that overlap in
neither incoming state, a join or a backedge may drop the names below one bound in both
states and give each holder a side of one new division, identified by the join
instruction. Holders that overlap in either state share a side; the storage of ended
loans that they are linked to counts as well. The names below the bound change
together. If one cannot follow, nothing changes, except that live holders that lend to
others may keep theirs, which overlap every side: a `&mut` parameter beside the halves
of what it points to. So a loop may keep [an item](../tests/conformance/taken/kept_item.vva)
or [a part](../tests/conformance/taken/kept_split.vva) beside the rest,
[one arm may advance](../tests/conformance/taken/one_arm_advances.vva) an iterator, and
holders may exchange [parts of two owners](../tests/conformance/taken/two_owners.vva).
A holder in a local takes part only if it may name, in either state, a local, parameter
or static of which some part is already divided, or of which two holders exchange a
place: one has it in the first state and the other in the second, and at least one of
them is exclusive. Then the place itself is the bound, so the two arms of
`if f { (&mut p.l, &mut p.r) } else { (&mut p.r, &mut p.l) }` leave
[two separate references](../tests/conformance/exchanged_places/arms.vva), and a loop may
exchange them in turn. `p.l` by its own name has no side and overlaps both. An exact
place stays exact, so a view stored in it is still found by its path. The places
must be equal: `p.l` in one arm and `p.l.x` or all of `p` in the other are not divided
([refusal](../tests/conformance/exchanged_places/reject_uneven.vva), which rustc accepts).
The content of a slot behind an
exclusive input takes part whenever either state has changed it. A slot that neither
has changed holds its whole entry view, which no other live holder can name. The new
division may then be of any storage that
two of them share.
A [reborrow in one arm](../tests/conformance/taken/reject_joined_reborrow.vva) keeps
its side with its lender.

The independent interpreter checks actual element cells, occupant identities
and parent loan tags. It compares half-open intervals in the backing sequence.
For a descendant, the index of the first child below that sequence determines
membership. Whole-owner access still overlaps an empty interval.
Native lowering uses guarded slice addresses
and the existing element stride. Neither engine consumes checker partition data.
Ordinary return contracts preserve a caller's existing partition through a
single-input lending helper. The explicit disjoint return mode below transports
a proved relation using a fresh caller-local partition; it never exports the
callee's private site identity. Opaque contracts without that mode remain
conservative. Indexed affine moves and consuming fixed arrays remain separate
from this borrowing rule.

Qualification: `bash tools/disjoint-loans-test.sh target/valvalia` covers source
and raw IR through admission, publication, both engines and unchecked independent
interpretation, with exact payload identity/drop traces and conservative boundary
controls. This is executable qualification, not a formal machine-code proof.

## Returned owners

```text
owner-leaf 0 [RESULT_PROJECTION ...] from PARAMETER [INPUT_PROJECTION ...]
```

The root of the result place is zero. Each step is `field N` or
`variant TAG N`. Parameter indices and field ordinals are zero-based.
Binary return-source tag 4 carries the leaf count and, for each entry,
its result projections and input place. A map cannot coexist with a view
or store contract, a callable binding or dynamic dispatch. Unit admission
compares the ordered map, and the checked interface and link identity
include it. The operation has no runtime representation.

For a linear product result, descend through structs (including tuples)
to each `struct consume` atom. Require a bijection between these output
and input atoms with identical types. Alternatively, a single sealed
move-only struct result without linear contents can select one such
input place inside a sole sealed move-only receiver which also has no
linear contents. An enum step can select a receiver payload.
View parameters and results are excluded.

A nonempty result path on a sealed move-only struct without linear
contents declares a constructor map. Each non-Copy input must occur
once, whole, at a distinct nonempty result path with the same type.
Copy inputs cannot appear. For example,
`owner-leaf 0 field 1 variant 1 0 field 0 from 1` guarantees that
field 1 holds variant 1 and its first payload field contains input 1
in field 0. Every named variant must be present on normal return.

For these forms, on every normal return each owner must be the one
moved from the declared place at entry. After ordinary move and cleanup
checks, the [checker](../src/check/kernel/owner_origins.vva) follows a
single return through fresh local definitions. Ordinary checking rejects
fallthrough. A body with no `return`, such as an empty loop in a projected
declaration, has no normal exit to prove. Import admission still requires
the provider's checked signature. A moving read prepends its source
projection, an assignment forwards its operand, and a constructor
selects the corresponding field operand. A variant constructor must
also match the requested tag. Constructing the atom
itself fails. At a direct call, substitute the argument at the specified
input index of the callee's proved map. Reject missing maps and cycles.

A single consuming slot exchange may borrow a parameter place exclusively,
construct an empty variant, call `replace`, then test and branch on the
old variant. The return must trace through the old value. Other paths may
trap. Refuse other writes, loans, joins and additional returns for these
unconditional maps.

For an enum result the sole leaf has one `variant TAG N` projection.
Across all variants exactly one field can contain linear owners. It
must be the selected field and have a `struct consume` type. The input
is a parameter or a path of struct fields with that type. For example,
`owner-leaf 0 variant 1 0 from 0 field 1` promises the original second
field of parameter 0 in the first payload field whenever the result
has tag 1. Other tags carry no such promise. Other input owners still
have their ordinary discharge obligations.

No parameter may have the result type. After ordinary initialization
and move checks, require the promise at every definition of a local
of that type. A constructor of the selected variant must trace the
named operand to the declared input. A direct call producing the result
must prove the same relation after argument substitution. Whole moves
between these locals preserve the promise, including every incoming
assignment at a join. A joined result cannot serve as evidence of a
particular input in a later reconstruction. Other destinations must be
fresh. Allow early returns, branches, borrows rooted in non-linear locals
and calls such as spending a ticket that supply no origin evidence.
Refuse projected writes, borrows of linear storage and loops.

Owner maps do not establish termination, failure behavior, payload
equality or drop order. No caller gains access to private fields or a
new loan.

Run `bash tools/transport-test.sh target/valvalia` for the
[source and raw IR cases](../tests/conformance/transport/), independent
unchecked execution, serialization, stale imports and changes behind an
unchanged contract.

## Returned views

A view result declares its allowed origins, and the checker verifies the body:

```text
fn NAME PARAMETER_COUNT RESULT_TYPE from PARAMETER [PROJECTION ...]
fn NAME PARAMETER_COUNT RESULT_TYPE from static
return-leaf 0 [RESULT_PROJECTION ...] exact INPUT [or INPUT ...]
return-leaf 0 [RESULT_PROJECTION ...] bound INPUT [or INPUT ...]
return-leaf 0 [RESULT_PROJECTION ...] disjoint INPUT
return-leaf 0 [RESULT_PROJECTION ...] static
return-leaf 0 [RESULT_PROJECTION ...] taken INPUT
```

An INPUT is a parameter index followed by projections selecting its stored
reference leaf. Per-leaf contracts cover every result reference leaf exactly
once. `exact` preserves the selected referent; `bound` permits a descendant.
`static` permits immutable module-lifetime storage. A call transports the
actual arguments' provenance through the declared contract. A local owner or
temporary reference carrier cannot become an escaping view's origin.

### Taken views

`taken` says that a result leaf is part of the exclusive view that its input
selected on entry, and that the input no longer holds that part. The
caller can then use the result beside the input:

```text
fn next 1 Option<&mut T>
return-leaf 0 variant 1 0 taken 0 deref field 0 variant 1 0
```

The input is one slot: a path from an exclusive parameter to a `&mut` leaf,
through exclusive references, struct fields and enum fields only. No type on the
path contains itself. The slot's referent, or its element type, must not reach
itself through a reference, a cell or an erased type. An erased type in a box hides
no view, as above. A referent that is not a
slice must not contain its own type at all: a slot may move on without a taken
result, and the caller would then use the name of the whole for that part. An erased
type in a box counts here too: its payload may own such a part. The elements of a slice may
[own boxed `dyn` values](../tests/conformance/taken/dynamic_items.vva). Two
selected slots are equal, or neither is a prefix of the other. The leaf is no store and no
`disjoint` leaf. Binary origin tag 5 precedes the parameter index and selector.

Taken leaves are exclusive except in a [pair](../tests/conformance/taken/mixed_taken.vvair)
from one slot. A shared leaf may accompany an exclusive sibling at the same
struct or the same enum variant. Their common path contains only struct and
variant fields. There are no further leaves or declared stores. A shared leaf
[alone](../tests/conformance/taken/shared_leaf_forged.vvair), a
[second shared leaf](../tests/conformance/taken/mixed_taken_pair_forged.vvair),
[different variants](../tests/conformance/taken/mixed_taken_variants_forged.vvair)
and [different slots](../tests/conformance/taken/mixed_taken_slots_forged.vvair)
all fail contract validation. A body returning a [different origin](../tests/conformance/taken/mixed_taken_input_forged.vvair)
fails at its return.

The slot has no holder in the body, so the checker records its content. At entry
this is the referent named by the slot, with the cut after its last dereference.

- **Leave.** `replace` moves the content of a slot into its result. The result
  no longer belongs to the storage that holds the slot.
- **Enter.** An assignment or `replace` is the only way for an exclusive view
  into storage behind a parameter. The target must be a slot, and the view must be
  part of that slot's entry referent. The view must also be free: it has no live
  parent, and no live loan descends from it or overlaps it. The slot keeps no
  loan that a later use of such a view would meet.
- **Return.** Each taken leaf is part of its slot's entry referent, has no live
  parent, and is separate from the slot's content and from other taken leaves.
  The checker requires a loan or proof of absence. With no declared stores,
  [writing the key through the value](../tests/conformance/taken/mixed_store_key.vvair)
  fails at the write. The body can [store `None`](../tests/conformance/taken/mixed_clear_value.vvair) through the same value.
- **Call.** The input must resolve to one exact holder: a local leaf or a slot of
  the caller. The holder's loan is divided at the call's instruction position.
  The holder keeps side zero, and each taken leaf gets a side of its own. For
  a shared leaf the checker retires the exclusive loan of that side and gives
  the caller only shared access. Copies keep the retired loan. If a loop
  [keeps one such item](../tests/conformance/taken/mixed_best.vva) and both
  edges rename the shared side and its entire exclusive footprint to the same
  header part, the checker may keep the footprint without identifying the
  retiring call. It grants no access through that link, even on a later
  iteration of the same call. A link that names a path cannot lose its
  identity this way. The split
  happens before any other leaf of the contract is resolved. A holder that names a
  whole view and an earlier part of it, as after a loop, first drops the part: what
  overlaps the part overlaps the whole.

A signature can leave the slot open. The view of `Option<I::Item>` lies below `I`
itself when `I = &mut J`, and a pair of iterators has two slots. Contract refinement
then names the slot that the body takes from, only among the places of the type family
that the signature shows: a leaf with a
[named region](../tests/conformance/taken/reject_wrong_slot.vva) keeps its declared
slot. The refined contract is a claim like any other. Refinement also makes the contract
of `&mut T -> &mut T` exact when the body returns the whole view.

A destructor may advance a slot behind a reference of its value. It declares
nothing: what the slot keeps is part of what it held, which the caller's record
still covers ([case](../tests/conformance/taken/drop_advance.vva),
[refusal](../tests/conformance/taken/reject_drop_store.vva)).

A path through a slot keeps its name without a cut and overlaps every view that
left the slot. The cut is part of the identity of a source, so no join merges the
two names. The contract needs a direct call: dynamic slots, witnesses and callable
binding refuse it. [Accepted, refused and forged cases](../tests/conformance/taken/).

### Disjoint returned references

A function may declare a group of `disjoint` leaves, for example the pair in an
`Option`:

```text
return-leaf 0 variant 1 0 field 0 disjoint 0
return-leaf 0 variant 1 0 field 1 disjoint 0
```

The group covers every reference leaf of the result. At most one may be shared.
The paths go only through struct fields and enum payloads. At least
two of them must be able to exist together: leaves of different variants of one
enum place cannot. All must select the same single exclusive input reference
leaf. Each origin is a bound. Duplicate or missing leaves, mixed modes,
shared inputs, multiple shared outputs and incompatible owners refuse `E_SEPARATION` or the
ordinary origin/type diagnostic.

`ReturnLeaf.separated` is untrusted interface data. At each reachable `return`,
the checker requires the actual loan of every leaf, or the fact that the payload
which holds it is absent. For every two leaves that can exist together it
verifies that each cross-product of their possible source bounds is disjoint
under the same comparison used when assembling a view. Distinct fields,
including [fields below one proven exclusive loan](../tests/conformance/loan_ancestry/fields_below_return.vva),
and different private partition edges of one operation can establish that fact.
The field paths stay local to this proof. Ordinary return-origin checks independently bind all leaves to the
same selected input. The checker does not infer this relation from a union of observations
across returns. Missing branch correlation can therefore cause a conservative
refusal, while distinct return instructions are checked separately.

At a direct or dynamic call, mapped input provenance keeps its existing partition
prefixes, owner, parent loans and scoped permissions. The checker appends one
edge per leaf at the caller's instruction position. A shared leaf retains the
exclusive footprint of its own part. This excludes access through the original
owner while permitting access through a sibling from that call.
That position cannot be reused while a live loan or retained source-region
effect still contains it. Whole-input exclusivity and loop-state checks remain
mandatory. Recursive calls cannot refresh an owner borrowed by an earlier pair.

Text and binary IR retain the claim; binary return-leaf origin tags 2 and 3 add
the separation bit without changing existing unmarked encodings. Checked unit
headers, canonical interface identity and reuse equality include the complete
return-source value. An imported header must match the authenticated current
interface. An implementation edit may reuse a caller only if the checked relation
is unchanged. A changed body must prove its advertised contract again. A
dynamic slot must declare a [complete group](../tests/conformance/transport/raw_slot_partial.vvair)
on the erased signature. Every witness must provide the promised separation
at the same result paths. A [weaker witness](../tests/conformance/transport/raw_slot_unproved.vvair)
refuses `E_DYN` even if its body reads distinct fields.

This adds a static checker rule and no new execution operation. The independent
interpreter continues to enforce actual cells and loan ancestry; native code
executes the existing guarded split and ordinary calls. Qualification:
`bash tools/transport-test.sh target/valvalia`.

`text` produces a shared loan of immutable UTF-8 text or an exact-length byte
array. `image-ref DST NAME HEX` produces a shared loan of named image storage.
The destination's shared-reference type determines the object's type. Every
occurrence of a name in one program must declare the same type and initializer,
including occurrences in unreachable instructions.

An initializer contains only data. Scalars carry one little-endian 64-bit word,
or two low-word-first words for 128-bit integers. Narrow signed integers are sign
extended. Unit, fixed arrays and structs begin with a zero byte. Arrays contain
exactly their declared number of elements and structs contain fields in declaration
order. A shared text reference carries a 64-bit byte length and UTF-8 bytes. A
shared byte-array reference carries the array encoding. A shared slice of bytes
or shared text references carries a 64-bit element count and its encoded elements.
The checker validates scalar representations, exact decoding, storage types and
layout. Callable, mutable, destructible and capability-bearing storage rejects.
The producer supplies neither native addresses nor instructions to run at startup.

Native image objects and their literal backing storage occupy the read-only
segment. Fixed-image addresses for embedded literals are filled by the emitter.
The interpreter independently materializes immutable cells with the same named
object identity. General references from one image declaration to another
require checked relocations. Source-unit native linking currently requires
pointer-free image data.

An opaque source callable returning argument-derived views lowers to ordinary
closure storage and calls with these same leaf contracts. The frontend checks
that concrete closure origins fit the advertised source signature. The
independent checker verifies the emitted contract and body through this same
returned-view mechanism.

Unix send/receive leaves use one ordinary socket byte stream, never Channel's private framing. Send consumes its Vec<File> and every contained local owner on all results; a positive short write conveys rights exactly once. Receive requires an affine Result whose Ok payload is an affine two-field aggregate (usize, Vec<File>); integer vectors, borrowed owners, Copy result/aggregate substitutions and wrong buffer mutability fail independent checking. Linux may return descriptor-bearing SCM_PIDFD on a previously configured socket; it is handled as an owned File alongside SCM_RIGHTS. Received kernel descriptor kinds are not assumed. Before sendmsg/recvmsg, both hosts independently require SO_DOMAIN=AF_UNIX and SO_TYPE=SOCK_STREAM; incompatible domains/types return EAFNOSUPPORT/EPROTOTYPE and ordinary files return ENOTSOCK. This prevents a different socket family from silently dropping rights. Empty byte buffers fail EINVAL, oversized descriptor-array arithmetic fails EOVERFLOW, and ancillary/data truncation fails EMSGSIZE after closing all delivered rights. Bytes remain unchanged on all receive errors. One nonblocking sendmsg/recvmsg is attempted before waiting, so ready work may succeed even with an expired deadline. EINTR/EAGAIN retry after monotonic deadline recomputation; positive prefixes are never silently retried. Both native sealed leaves and the independent interpreter broker implement acquisition, message transfer, cleanup and errno preservation without importing each other's lowering.

## Host entry and authority reports

A host entry returns unit or a scalar. It may take no parameters, a sole World,
or owned Arguments, Environment, ExitStatus, Stdout/Stdin/Stderr, Unix-connected File, Directory,
ReadDirectory, ForeignCommand, NullDevice, Listener, Connector, Readiness, Process,
Clock, Entropy, Stop, Threads, TemporaryFiles, TcpPort (nonzero) and Image (resolved
before the entry) parameters.
The sole World entry declares implicit full authority. A single `threads`
parameter permits a positive `usize` scheduling width (`--grant NAME=N`),
defaulting to one. The guest receives an opaque affine token with no width
accessor. Both executors check the provisioned kind and nonzero width.
No other capability implies parallel scheduling. Every other parameter
requires an explicit invocation grant selected by its distinct, nonempty local
name. ASCII whitespace, control bytes and equals signs cannot occur in grant names.
ReadFile, Child, reference and aggregate parameters cannot be provisioned as entries.
File entry grants connect one explicit Unix pathname; ordinary File paths remain refused.
Use a Directory entry to acquire other files through ordinary checked operations.

Grants are invocation data outside the IR. Directory/ReadDirectory descriptors contain the
NUL-terminated root path; UnixStream File grants contain an absolute NUL-terminated socket path of at most 108 bytes (including NUL); Listener and Connector descriptors contain the sixteen-byte address
above. Environment descriptors contain one exact NUL-terminated variable name; names are nonempty and exclude ASCII whitespace/control bytes and equals signs. ForeignCommand supplies an absolute executable path for immutable snapshot acquisition. NullDevice, Arguments and ExitStatus need no payload.
CLI File grants use NAME=unix:/absolute/path or NAME=unix:env:VARIABLE; the latter resolves only that variable at invocation/startup, with no ambient default. These are connected File owners, never caller-supplied descriptor integers. Both executors reject malformed grant bytes independently.
CLI Environment grants use NAME=VARIABLE. The bound value preserves arbitrary non-NUL bytes; absence is valid and differs from an empty value.
Directory/ReadDirectory also accept NAME=env:VARIABLE, resolving only that variable to its root at invocation/startup. Absence or an empty value fails with errno 2; there is no default or implicit creation. This selector supplies the declared directory kind, not an Environment value. Program-directory relative paths resolve against that program directory for both kinds.
Acquisition starts at the invocation's working directory for relative paths and
at its filesystem root for absolute paths. Both executors use the Linux
4096-byte pathname limit, including NUL, and refuse symlinks in every component
of a directory grant. Each component is acquired as a directory descriptor.
The retained final descriptor determines the granted identity. The invoker
supplies the working directory and trusts the directory entries in the path.
Build retains names for startup resolution. Native run binds only the named environment values and directory selectors before its empty-environment launch; Unix socket environment selectors follow the same rule. Authority queries retain the named grant specification.
Both executors independently validate the complete parameter/grant correspondence
before acquiring handles.
Raw scalar arguments cannot manufacture an address or derived capability.
Missing, duplicate, unknown or malformed CLI grants reject before publication or
execution. Build embeds validated descriptors; acquisition occurs at startup.
Acquisition failure reports R0007 at entry with the grant kind/value, actual failed operation and symbolic/numeric errno, then releases acquired resources. Listener enables SO_REUSEADDR for restart after TIME_WAIT; another active listener still refuses the grant.


Runtime diagnostics use source paths and lines in every execution route. Native
standalone output is bounded to one 2048-byte line built without allocation after
failure, through an already granted output. An entry without World/Stdout/Stderr
exits unsuccessfully without printing. If both output streams are granted and
stderr refuses the diagnostic, stdout receives it. Path/message controls are
escaped; long fields end in `...`. Missing roots, occupied listeners, denied
readiness/signal descriptors and stream failures preserve the original syscall
and errno even when cleanup issues more syscalls. Token-only grants have no
fallible kernel acquisition; ordinary Result-returning calls keep their errors.
Malformed interpreter-host replies are M_INVALID_HOST, not a program R0007.

A private supervisor trap record begins with 32 bytes: `VVATRAP2`, then little-
endian u64 code, file index and line, followed by the complete bounded line.
The decoder validates the same selected main/runtime source and message table,
rejects incomplete/invalid records, and reconstructs the full static identity.
Batch, mutation and authenticated test records preserve that full identity;
only user delivery truncates. Equal visible prefixes cannot merge different
long static messages. The compiler's tooling-only unchecked `--observe` route
emits the existing JSON observation record for independent IR subprocesses.

The authority query starts from a checked entry. It lists all declared grants,
then conservatively follows reachable structured branches, calls and owning
cleanup, including custom destructors and capabilities nested in owned values.
Unreachable instructions after return, trap or a loop transfer do not contribute.
Borrowed values do not cause destruction of their referents. Recursive functions
are listed once. This query reads checked IR alone and does not infer a smaller
grant set from source spelling or a particular runtime branch. Stop ownership
cleanup contributes stop_close; merely borrowing Stop does not close it.

### Foreign execution profile

ForeignCommand provisioning requires one absolute NUL-terminated executable path,
with no environment selector; NullDevice takes no payload and verifies the opened
/dev/null device identity. Neither kind derives from World or a raw scalar.
The initial image is snapshotted immutably; its ELF interpreter path is transformed
to the fixed retained-root descriptor before sealing. Its readable identity is not
an authenticated valvalia entry-authority manifest.
ForeignRun retains the exclusive root and null-device loans until reap. Its kernel
profile permits read/execute access beneath that root, including preexisting
special files and mutable runtime code, and verified null-device read/write without
ioctl. Private readable/writable/seekable stdout/stderr capture memfds are also
explicit handles; their anonymous contents can be reexecuted within the same
confinement. The child may create anonymous memfds and ftruncate them (scratch
and capture memory such as the compiler's interpreter test route needs); they name
no path, so they add no filesystem write. It denies socket syscalls, descendants,
fchmod and the other filesystem metadata mutation syscalls, and credential changes; reexec retains confinement. Zero duration returns EINVAL before a child starts. An absolute monotonic deadline begins before
setup, and parent death kills the attached child. Output/exit/deadline arrive in an
owned readable result only after kill/reap. Outside metadata, clocks and entropy
remain observable; this profile does not claim isolation of all IPC or information
channels or immutability of runtime dependencies.
The environment is exactly LD_LIBRARY_PATH=/proc/self/fd/5/.runtime,
HOME=/proc/self/fd/5, GIT_CONFIG_GLOBAL=/proc/self/fd/5/.no-global-config,
GIT_CONFIG_NOSYSTEM=1, GIT_OPTIONAL_LOCKS=0, GIT_TERMINAL_PROMPT=0 and LC_ALL=C.
There is no PATH lookup or inherited environment; fd5 retains the granted root.
The authority report names each capability and this fixed profile. It is an
invocation template; the checked consumer hashes ForeignImage when it needs an
exact image identity. Optional Rust witness methods return ENOSYS rather than
running an unconfined substitute.

## Backend contract and trust

A backend may assume valid indices and operation shapes, matched types,
initialized reads, legal moves/destruction, checked loans, valid return origins,
and authority values supplied through verified capability operations. It may
not assume that storage behind a shared reference is unchanged across a call
or a cell operation: every read of a place is a load.
It must preserve value, destruction, trap and effect behavior. Admission does
not remove language-defined runtime checks: bounds, arithmetic/division, UTF-8
boundaries, required tag tests and allocation/stack failure remain.

The trusted implementation comprises the IR checker, native selection/encoding,
sealed allocator/runtime and capability bindings, plus the operating system and
hardware they use. The frontend and future IR optimizers are untrusted producers.
The independent interpreter checks behavior without sharing checker or lowering
logic; it is a differential oracle. Optimization output is rechecked and rejected
output discarded, then native behavior is compared with interpretation of the
original IR.

Independent item diagnostics use the same checker on replayed source closures.
Declaration footprints from refused macro transcriptions affect source lookup
and coherence during replay. They contribute no IR or checked declarations.
The report gives no authority to publish the resulting IR or use it for an
executable, interpreter run or checked edit of the refused source root.

## Native paired calls

On Linux x86-64 the emitter pins both direct calls' arguments, destinations
and separate ownership flags in the caller's frame. Both input moves commit
before launch. The [guarded stacks](native-stack.md) and runtime contexts
are private to each thread. The entry width includes the caller and is split
between the two subtrees. No grant, profiling, a refused heap or stack
reservation, or a failed `clone` selects execution in order. Other targets
can execute the calls in order without a sibling.

The sealed runtime publishes the frame, heap split and continuations before
`clone` using x86-64 store ordering. The sibling shares the address space,
files, filesystem state, signal dispositions and thread group. Linux writes
the aligned parent TID word before return and clears the same word on thread
exit. The caller waits with shared `FUTEX_WAIT` and rechecks after every
return. Only a zero load acquires the outcome and releases the loans, heap
range and stack. A trap records code, file and line in the arm's context.
Nested joins propagate after both outcomes, choosing the left trap first.
Only the root reports it. No arm unwinds user destructors on a trap.

The allocator owns a contiguous range of 536-byte states. Each state's word
63 holds the exclusive range end when active, or zero for a solitary static
state. The two disjoint ranges have private free lists and region cursors.
Pooled blocks record their source state while live. Releasing a moved input
whose source is outside the active range recycles it locally, without reading
another thread's state. After join the parent owns both ranges, so it can
reuse child free lists and release returned owners. Dedicated mappings still
move with their unique owners. The [runtime tests](../tools/parallel-test.sh)
exercise joins, fallback, ownership transfer and trap selection.

## Native CPU profiles and selected IR

CPU profiling is an explicit build option:

```text
valvalia build SOURCE --profile --profile-ir PROGRAM.native.vvair -o PROGRAM
valvalia profile PROGRAM.samples.PID
valvalia profile PROGRAM.samples.PID --copy-sites \
  --profile-ir PROGRAM.native.vvair --limit 100 --bytes 65536
```

`--profile` adds the existing CPU sampler and its output path to the executable.
Each process writes its own `OUTPUT.samples.PID` file. The default `profile`
report shows function self/inclusive counts and instruction-kind counts.

`--profile-ir PATH` on a profiled build writes the exact IR selected for native
emission. Emission and serialization use the same checked selection. If the final
selection is the original program, because [every candidate was refused](#rechecked-optimization-and-prior-proofs),
both outputs hold the original.
Ordinary `ir` output continues to describe the original admitted program.

A companion request bypasses the early whole-image memo return. Frontend,
checker and native-fragment reuse may still operate. An image-only cache hit
does not supply the requested companion. Ordinary builds do not collect
copy-site metadata or serialize/hash selected IR for this feature.

### Output publication

The driver retains both output directories and rejects destinations with the
same held parent identity and basename, including aliases for the parent.
It stages both contents, publishes the companion, then publishes the image.

These two publications are not an atomic transaction. A failure can leave one
destination replaced. The command returns nonzero and publishes no new image
memo after a partial publication; it does not promise rollback of both paths.
Successful publication requires both renames.

The profile binds the exact companion bytes by SHA-256. A missing or different
companion is refused by the detail reader. Identical companion bytes retained
from an earlier build still satisfy this correspondence. The digest establishes
neither freshness nor a common publication event.

### Copy-site detail and bounds

`--copy-sites` is accepted only by `profile`. It requires `--profile-ir` and
explicit positive `--limit` and `--bytes` values. On this route,
`--profile-ir` names the companion to read.

Each detail row identifies a native copy interval, sample count, selected-IR
function, instruction, subsite and type, fixed byte width, and source/destination
roles. These numeric coordinates belong to the exact companion bytes. They
are not stable source identities. Source locations survive inlining, but the
profile does not reconstruct an inline-call chain.

Rows sort by descending samples, then the complete
`(function, instruction, subsite, start, end)` tuple. Names are quoted
deterministically. The byte bound covers the complete encoded reply, including
both header lines and its continuation. A bound too small for a complete next
row and continuation is refused; rows are never cut in the middle.

A continuation has the form
`4:PROFILE_SHA256:COMPANION_SHA256:NEXT`. Supply it with `--cursor` to resume the
same ordering. Both exact byte digests are part of the selector. Bounds may
change between pages; changed profile or companion bytes invalidate the
continuation. `cursor=none` marks the end. A continuation is a content selector,
not an authenticated store token.

The reader validates the complete profile and companion before returning any
detail output. Parsing, independent IR checking and sorting follow artifact
size; the output bounds do not make this an answer-size-bounded semantic-store
query.

### VVAPROF4 representation

The reader requires `VVAPROF4`; older headers are rejected. Numeric fields are
little-endian u64. Encoded sections are contiguous and appear in this order:

1. The 160-byte header.
2. The 64-byte symbol rows and their UTF-8 name bytes.
3. The 16-byte instruction-kind rows.
4. Sixteen u64 instruction-kind counters.
5. The 72-byte copy-site rows.
6. The 16-byte selected-function map rows, ending exactly at EOF.

The header contains:

| Offset | Bytes | Field |
| ---: | ---: | --- |
| 0 | 8 | `VVAPROF4` |
| 8 | 8 | Symbol-row count |
| 16 | 8 | Requested sample period, 1,000,000 ns |
| 24 | 8 | Handler serial |
| 32 / 40 | 8 each | Kind-table offset / row count |
| 48 | 8 | Kind-counter offset |
| 56 / 64 | 8 each | Code interval start / end |
| 72 | 8 | Reserved zero |
| 80 | 32 | Exact selected-IR companion SHA-256 |
| 112 / 120 | 8 each | Copy-table offset / row count |
| 128 / 136 | 8 each | Function-map offset / row count |
| 144 | 8 | Unmapped-copy sample count |
| 152 | 8 | Reserved zero |

A symbol row contains eight words: native start/end, self count, inclusive
count, last included serial, name offset/length, and frame position.
A kind row contains its native interval start and kind; its end is the next
row's start or the code end.

A copy row contains nine words:

| Offset | Field |
| ---: | --- |
| 0 / 8 | Nonempty half-open native interval start / end |
| 16 | Sample count |
| 24 | Selected-program function index |
| 32 | Selected-IR instruction index |
| 40 | Subsite index |
| 48 | Copied-payload type index |
| 56 | Positive fixed copied byte width |
| 64 | Origin, roles and place flags |

An incoming parameter copy uses the all-ones instruction sentinel and its
parameter index as the subsite. Body copies use the actual selected-IR
instruction index. Constructor subsites retain the original field or element
index, including gaps for elements that emit no copy. Other transfers use
subsite zero.

Each function-map row contains a selected-program function index and the final
symbol-row index. Every selected function has one map row. Unemitted functions
use the all-ones symbol sentinel; a copy site's owner cannot use that sentinel.
The symbol table also includes runtime and profiler helpers, so selected
function indices and symbol-row indices are distinct.

Tag bits are:

| Bits | Meaning |
| --- | --- |
| 0–7 | Origin: 1 body instruction, 2 incoming parameter |
| 8–15 | Source role |
| 16–23 | Destination role |
| 24–26 | Source-place flags |
| 32–34 | Destination-place flags |
| All others | Reserved zero |

Role values are 1 Local, 2 TypedPlace, 3 ConstructorField, 4 ArrayElement,
5 ABIIncoming, 6 ParamLocal, 7 ABIResult, 8 VecElement, 9 ResultVariantField,
10 RepeatedArrayElement, 11 BoxPayload, 12 Referent and 13 ViewHeader.
Place flags may combine: 1 local projection, 2 dereference and 4 collection
projection. Nonzero place flags apply only to TypedPlace.

The parser checks section sizes and arithmetic before indexed access. It
requires valid symbol/function mappings, reserved fields and tags, and ordered
nonoverlapping copy intervals contained within their owner and copy-kind
interval. The detail reader additionally checks instruction, subsite, type,
roles and width against the independently checked companion and native layout.

### Sampling scope and trust

Only intervals classified as the existing copy instruction kind receive
copy-site attribution. Runtime/allocator overrides, variable-width runtime
copy, Replace's byte-swap, and scalar/frame/address work outside those intervals
remain excluded. Zero-size and storage-coalesced transfers emit no copy site.
Unknown copy attribution increments the explicit unmapped counter.

The signal handler increments a site or the unmapped counter before incrementing
the copy-kind counter. Let D be all site counts plus unmapped, K the copy-kind
count, T all completed kind counts and S the handler serial. Valid captures
require `S - T` to be zero or one. Normally `D = K`; `D = K + 1` is accepted
only when `S - T = 1` and is reported as one possibly in-flight detail sample.
Larger differences, reverse differences and sum overflow reject. The reader
does not decrement an arbitrary row to make the totals equal.

The companion is diagnostic IR text. Neither it nor the sample file is an
admission certificate, authenticated store snapshot or proof that a particular
execution occurred. The detail reader independently checks the companion's IR
before validating coordinates and layout. Profile counts remain observations
supplied by the sample file.

A machine copy interval does not prove a Copy type, freshness, nonescape or
removable work. Multiplying samples by width does not measure dynamic byte
traffic or recoverable execution time.

## Structural questions and snapshot identity

`build SOURCE --index --store DIRECTORY --store-key KEY` publishes an immutable
source/checked-IR snapshot and prints `VALVALIA_SNAPSHOT ID`. `query SOURCE`
uses the same source/library selection and store, with `--kind`, `--id`,
`--snapshot ID`, `--depth`, `--limit`, `--bytes` and `--cursor`.
Kinds are outline, item/text, slice, uses, callers, callees, impls, instances,
type, layout, authority and dependents; meta/signature/references expose detail.
Every fact starts with its quoted identity and declares source-claim, checked-ir
or protocol. Layout uses the native target's actual checked-IR layout; reachable
effects include destruction and work for ordinary functions with scalar inputs.
Function authority facts use the checker's all-instruction conservative closure,
including structurally unreachable text and the declared contracts of callees
(which can exceed their current bodies), and include `declared-bound=unbounded`
or a quoted canonical set (empty quotes mean no host operations). This function
fact is distinct from the entry traversal described above.

A captured source signature exceeding 1,024 bytes is split at UTF-8 boundaries.
Its facts carry zero-based fixed-width hexadecimal `chunk`, decimal `chunks`
and total `bytes`; only the last fragment has `complete=true`. Concatenating
`text` fragments in order reconstructs the trimmed declaration header without
its body. Bounded continuation carries all remaining fragments, including across
stored pages. Short signatures retain their single-fact form. Historical pins
retain their original producer's claims; rebuild to publish newly complete facts.

Source identities use semantic paths, independent of physical files and whitespace.
Fields, variants, named parameters, generic parameters and implementations have
named identities. An anonymous `_` parameter uses `OWNER::param:POSITION`, its
zero-based position in the complete signature, including any receiver; named
parameters retain `OWNER::param:NAME`. Anonymous IDs remain stable until signature
positions change, then clients query a fresh outline. Numeric positions cannot
collide with legal names, and there is no `param:_` alias. A semantic rename/move
changes its path; physical reorganization does not. Bindings and calls are scoped
by the token-normalized body digest and a local
ordinal; only an unchanged token body preserves that epoch. Comments/formatting do
not change it. Source byte ranges and file/item hashes are exact stale-edit inputs.
These producer identities never replace the checker's exact proof identities.

Source declaration/signature facts are resolved frontend claims. Solved generic
definition constraints supply binding and expression types, exact lexical binding
targets and nominal field targets. Method selections come from elaboration.
Associated-call member facts use a declared trait-selection contract or a source
choice whose calling function and enclosing implementation have no type or const
parameters and whose owner is not a trait; lifetime parameters do not vary it.
The trait contract can cover an undemanded generic definition. Every accepted
member has an exact terminal-token span, separate from owner-alias qualifications.
Agreeing generic inherent instances, builtin or conflicting choices and missing
terminal-token evidence remain explicit gaps. These source references do not
replace checked monomorphic calls or their authority facts.
Constructor/pattern paths and member labels carry resolved identities and exact
spans; shorthand labels are distinct from the coincident lexical binding use.
Resolved module/type qualifications are separate sites, including grouped/glob
imports and constructor patterns. Alias provenance is retained through lexical
imports, reexports and globs, even when an explicit `as` repeats the original
spelling; alias-value/type/constructor/pattern/qualification/import rows do not
rename the underlying declaration's spelling. Associated suffixes are not guessed
to be references to their owner. Generic/intrinsic qualifications, ancestor-only
visibility paths, unresolved projected/closure types, or-pattern binding joins
and unsampled member choices remain explicit gaps.

The full in-memory catalog also retains solved expression types keyed by exact
file/start/end; an absent value or conflicting same-span expansion is unavailable,
never an inferred default. Refactoring uses this source claim to retain original
numeric/type context before independently checking the candidate. Nominal type
labels use the resolver's already qualified declaration name exactly once.

Source-reference recording is selected before inference and retained by both
the concrete and generic-verification compilers. Ordinary and declaration-only
requests omit only the local-path and binding-export vectors; lexical origins,
constraints, closure capture, method selection and checked IR remain unchanged.
Initial, demanded, fallback and resumed inference obey the retained mode. Asking
for full export after capture-off inference, or mixing compiler/verifier modes,
returns `E_SEMANTIC_CAPTURE` before taking or publishing either catalog.

The current frontend checkpoint omits this evidence, so full reference/type
capture re-infers definitions with recording enabled. An ordinary image or
checkpoint alone cannot satisfy a full index; unchanged indexed image/snapshot
reuse still requires the separately authenticated full semantic snapshot. Declaration-only capture retains item/body/file byte identities and
digests, omits body binding/call-site/reference discovery, and explicitly marks
`references_recorded=false` and every item's reference completeness false.
It may resume the frontend checkpoint and serves whole-item/body operations;
it cannot authorize rename, refactoring, absence-of-uses claims or a full index.
Indexing remains explicit while its measured construction cost is high.

Checked instances name their source mapping and expanded type arguments; source
mappings remain claims. Native sizes are producer measurements of emitted function
instructions, excluding shared runtime, cleanup and literal data; zero means that
instance is absent from this image. IR operation counts refer to the original
checked program; native counts include the selected rechecked optimization.
Generic queries cover current instances, not all future substitutions. Dependents
are conservative recorded signature dependencies; remaining evidence gaps prevent
exhaustive rename proofs.

Version-three snapshots use one immutable-by-publication container. Its fixed
400-byte manifest encodes word 3, five length-framed 64-digit hexadecimal fields
(producing executable digest, source digest, exact checked IR, root-node digest,
selector), fact count, root offset, root envelope length and total container
length. Numeric words are little-endian u64 with checked host conversion.
The snapshot identity is SHA-256 of those exact manifest bytes. A 90-byte reuse
envelope authenticates them under the raw producing compiler, namespace
`semantic-container-v3` and snapshot identity; the fixed front is 490 bytes.

Nodes follow in deterministic postorder. Each is separately authenticated in
`semantic-node-v3` under its payload digest and producing compiler. A reference
contains that digest, physical offset and complete envelope length. Node payloads
are 32–32,768 bytes; offsets begin at 490 and checked ends fit both the signed
total and nonnegative i64. The root ends exactly at the authenticated total.
Every branch descriptor, including an unselected child, must end before or at
its parent's offset. Ordered radix digits, depth, leaf key hashes/prefixes,
framing and fact continuations are checked on the requested path. No whole-file
payload scan or validation of every unselected node is required for a query.

Open an existing regular container and retain its descriptor. Read/authenticate
the fixed manifest and require exact physical EOF before seeking to requested
node extents. Authenticate each fixed node header before allocating its bounded
owned payload, require exact reference-length agreement and verify its digest.
The reader's per-read capacity bounds manifest/node buffers, not the signed
container total; a larger valid container remains queryable with smaller read
settings. Already verified owned bytes may be cached even if another writer
later changes the inode; no filesystem freshness is inferred from that cache.

An explicit pin uses a separately authenticated version-three locator and a
narrow query reader; it does not read or hash the current executable. The locator
binds raw producer, selector and root digest in 104 bytes, under the snapshot key
and protocol producer SHA-256(`valvalia-semantic-locator-3`). The answer reports
the producing digest and `validation=authenticated-producing-compiler`.
These are historical facts admitted by that producer, not an assertion that
the current checker would admit them. This reader cannot create general store
records, return `CheckedProgram`, or supply admission, image authority or gate
reuse. Ordinary builds, current authority and unpinned lookup retain exact
current-producer checks; latest selection must match the actual container front.

The writer exclusively borrows its Store while streaming a newly owned temporary
file. Before each write it reserves the full prospective staged extent, entry/
generation metadata and the larger current/prospective signed index. It seals
nodes, backpatches the fixed front, checks EOF and renames through the held parent
directories. Budget accounting charges the whole physical file, including gaps,
not just its front. Container reconciliation authenticates that bounded front
and requires its total to agree with both physical EOF and signed accounting;
an unindexed container remains an orphan, not an adoptable proof.

Publication orders the container, locator and latest before semantic/input memo
writes. After the final memo writes, a healthy writer, retained full-container
accounting, newly authenticated front/EOF and authenticated locator are required.
Eviction there refuses `E_QUERY_STORE` before printing a snapshot identity.
Later eviction/corruption remains a disposable miss. Each distinct snapshot owns
a complete stream, so physical page deduplication across snapshots is lost.

Under the writer lock, migration retires only canonical old semantic-page,
semantic-root, semantic-latest and old locator names. Old locator recognition
remains for signed budget decoding/retirement; it does not permit old queries.
Unrelated signed entries survive a valid mixed-store migration. The first
migration still visits the old population; subsequent discovery has no trusted
clean marker. Version-two pins/cursors and concurrent old-format writers are
unsupported. Historical producer queries remain supported within version three.

A query reader fixes one snapshot for its lifetime. Raw node cache keys include
digest, offset and length, with extent bounds checked before cache lookup.
Fully validated decoded fact pages and authenticated absence may be cached by
exact kind, identity and page number. Every cache miss traverses authenticated
bytes and performs range, framing and continuation checks; errors invalidate the
snapshot and stay uncached. Unlocked pinned invalidation does not delete latest;
locked invalidation preserves a newer selection.

Cursor state uses query protocol version three and authenticates the exact
snapshot/question/depth under the selected producer. It carries a bounded
depth-first traversal stack; cycles on that path are skipped. A malformed or
missing locator/manifest/node refuses before any answer is written. There is no
fallback from an explicit pin to latest, another producer or an older format.
Invalidation makes the next indexed build repair a damaged selection.

Every answer states `freshness=not-asserted`. A mutable latest pointer cannot prove
freshness against valid old-record replay, and an explicit historical pin makes
no claim about current source bytes. Editing source files does not retarget an
existing snapshot. Text remains the stored repository projection.

## Rechecked optimization and prior proofs

The inliner consumes admitted original IR and produces an untrusted candidate.
The checker validates that candidate before native emission. A refused function
keeps its original body and stays a call, and a new candidate is checked from the
start. The [fourth refusal](../src/check/driver.vva) selects the whole original.
Interpretation, authority reports and IR output retain the original. Differential
cases compare optimized native behavior with that original.
Copied instructions retain their original file, line and column, including traps.
A sealed type's member is expanded only into members of the same sealed types;
elsewhere its call stays, because the copied body would need representation access.

A recheck may retain an original body's admission only when its exact body and
shared type/destructor/signature/ownership-contract graph retain their proof
identity. Changed bodies are checked. Stored prior proofs additionally bind
the exact producer and authenticated input/output domain; a decoded payload
or a structural-review digest is not admission authority.

Identity-addressed source transactions, bounded checked comparisons, type
representation identities and diagnostic-preserving gate closures are specified
in [structural operations](structure.md). They preserve the single checked-IR
boundary. Whole-program review equality erases diagnostic labels/positions;
execution reuse still binds exact image, runner and closed input/output contract.
Authenticated transfer-only child entry, stable capability slots and the sealed executable identity contract are specified in [child images](child-image.md). Their manifest is derived from CheckedProgram, never from producer annotations.

## Isolated workers and immutable regions

`image`, `channel`, `worker` and `read_region` are opaque affine IR kinds,
not integer/aggregate aliases, Copy or Data. Their owners can inhabit owned
containers; views of them obey the ordinary checker loan rules. There is no
cross-thread Send/Sync rule or shared mutable address space. Parallel execution
uses separate processes and heaps; the only shared mapping is immutable.

An ordinary Image grant is `--grant name=CHILD_ELF --image-key KEY`. The driver
authenticates the exact compiler producer, ELF bytes and canonical child
manifest, snapshots/seals the admitted descriptor, then embeds those exact bytes
and identities in the parent. Only a manifest with one owned Channel slot is
accepted by this runtime form. No World, root, listener, clock or ambient stream
is silently granted to the worker. Normal entry acquisition cannot construct
Channel, Worker or ReadRegion, and arbitrary File bytes cannot become Image.
The producer key must remain outside every read grant, including hardlink aliases;
runtime-grant overlap exclusion is a documented pending provisioning check.

The parent's report names each image digest and manifest identity, its exact
entry slot and attached lifetime. Entry authority is distinct from later moved
File messages. A Channel permits byte messages and explicitly received File
values; it does not prove that the worker forever holds only its initial slot.
Both IR bodies and implicit drops contribute reachable operations to the report.

All deadlines below are unsigned 64-bit absolute monotonic nanoseconds. The
caller supplies them; progress never extends them. These are separate from
ForeignSession's duration arguments. In this table `R<T>` means structural
`Result<T,i64>`; errors are positive Linux errno.

| Intrinsic | Checked signature |
| --- | --- |
| `image_spawn` | `(&mut image, usize deadline) -> R<worker>` |
| `image_buffer` | `(&mut image, &[u8]) -> R<file>` |
| `channel_send worker_send` | `(&mut channel/worker, &[u8], usize deadline) -> R<usize>` |
| `channel_receive worker_receive` | `(&mut channel/worker, &mut [u8], usize deadline) -> R<usize>` |
| `channel_send_file worker_send_file` | `(&mut channel/worker, file, usize deadline) -> R<()>` |
| `channel_receive_file worker_receive_file` | `(&mut channel/worker, usize deadline) -> R<file>` |
| `worker_wait` | `(&mut worker, usize deadline) -> R<i64>` |
| `worker_terminate` | `(&mut worker) -> R<()>` |
| `worker_result` | `(&mut worker) -> R<read_file>` |
| `file_map_readonly` | `(&mut file) -> R<read_region>` |
| `read_region_bytes read_region_len` | `(&read_region) -> &[u8]` or `usize` |

Spawn creates a private message endpoint and result channel and executes the
same sealed image descriptor. Its deadline covers the pre-exec handshake.
Parent-death SIGKILL plus a post-install parent identity check close the startup
race; unrelated descriptors are closed at exec. Worker drop kills, reaps and
closes its resources. There is no detached operation. Wait retains the actual
exit code or 128+signal for repeat queries; a wait timeout kills/reaps and returns
ETIMEDOUT while retaining that status. Terminate kills/reaps and retains the
actual status. Result returns a fresh readonly result-file view after wait or
terminate has reaped the child (EBUSY until then, even if the OS child exited). A trap ends that worker; interpretation/location of its
private result record is a caller/library decision bound to its admitted image.

Messages are nonempty kernel packets. Send preserves a packet boundary; receive
returns the packet length and changes only that prefix on success. An empty
buffer is EINVAL, oversized packets or unexpected ancillary data reject, and any error leaves
the caller's buffer unchanged. EOF is zero. Descriptor messages accept exactly
one File and reject malformed, extra or truncated ancillary data while closing
received descriptors. A sent File is consumed even when the operation fails;
the sender cannot reuse that value. Explicit duplicates made beforehand remain
separate owners of the same kernel object. No Directory, Listener, Image or
other capability kind can currently travel in a message.

Image.buffer copies bytes once into anonymous storage and permanently seals
write/grow/shrink/seal changes. File.map_readonly requires all four seals, retains
its own descriptor and maps PROT_READ; an unsealed file returns EINVAL without
consuming it. Empty regions are valid. Mapping lifetime does not depend on the
original File or another map. ReadRegion.bytes derives a shared view tied to
that region owner, including the exact interpreter extent; mutable conversion,
owner drop/move while viewed and false static-return metadata reject from IR
alone. Region drop unmaps/closes once. Existing writable File aliases cannot
write or resize sealed storage. The typed view here is a byte slice, not an
unchecked cast to a foreign object layout.

Byte framing is still a library convention. A common std::workers codec avoids
duplicated encoding in its specimens, but does not supply semantic message
identity or generated arbitrary typed codecs. The pending compiler handoff is
`tests/diagnostics/programs_semantic_message_identity.vva`. General capability
messages, structured typed shared views and in-process mutable threads remain
unsupported. The process pool handoff is
`tests/diagnostics/programs_compiler_pool_adoption.vva`; checked-unit serialization
and separate heaps are real adoption costs.

std::workers::ordered_map uses one in-flight job per owned worker, returns input
order only after all replies and successful joins, and drops workers on error.
Its explicit event history is checked by std::process_model; deterministic
seeded histories explore protocol interleavings, not native scheduling or
thread races. Durable publication belongs to the sole parent storage owner:
write a private file, sync it, rename, then sync the directory. The retained
pool publication specimen checks complete old/new results under parent kills;
that is process-kill atomicity, not a sudden-power-loss experiment.


## Residual instruction report

`valvalia residual SOURCE_OR_IR --entry FUNCTION` lists instruction traps and
function specification guards in
any checked function's call and owned-cleanup closure. The report extends
`authority::relations` locally. An invocation can reach every checked binding
of its callable signature or of its interface and selected slot. This includes
bindings outside the entry's direct calls, since arguments are already supplied.
The report follows the bodies from the invocation, including when a different
function made the binding. An owning binding can also reach the concrete
payload's cleanup. A borrowed binding carries no cleanup edge.
When the entry drops a supplied erased owner such as `Box<dyn Score>`, the
report can miss traps in the payload's destructor or owned fields if the
binding lies outside the entry's call graph.

Executable entries
start after grant acquisition, before the first user instruction. Grant failures,
including an explicitly granted native profiling prefix, belong to a separate
pre-entry execution phase. They are not synthetic IR sites.

Contract sites use `requires:N` or `ensures:N`, with separate clause origins and
their own source coordinates. They never masquerade as instruction indices.
The witness matches their exact code, location and fixed message.

The report is untrusted metadata. It changes no IR or native code and confers no
checked judgment of trap freedom or functional correctness. The raw inventory
follows both branches and all loop edges. The residual inventory marks a raw row
discharged when the checker's control flow excludes its exact instruction.
Branch refinement requires a matching Boolean literal at the sole predecessor
of the consuming branch. No source exhaustiveness or diagnostic message enters
this decision. A postcondition row is discharged when every normal return is
excluded. Calls and owned cleanup retain the original conservative closure.
The checker also supplies bounds evidence for an exact single-index read or
shared borrow through a slice descriptor that is never replaced. A checked guard relates
the current index to a length observed on that descriptor. Writes and
consumption clear affected facts. A join retains facts common to its
incoming states. A loop boundary retains only order between exact slice
parameter extents whose descriptors can never be overwritten or addressed.
Equality of observed lengths supplies both weak orders. An index below one
extent is also below a second extent at least as long as the first.
A projected copy of an immutable slice descriptor starts with its own extent.
The report uses the same arithmetic bounds for `usize` and `u64` because
both are unsigned 64-bit integers. Binary operands still require identical
checked types. A strict upper bound from another value of the same type
proves a checked increment by one. A `usize` bound can also come from a live
slice length. Slice indexing still requires a `usize` index and
the extent of its own descriptor.
A guard can establish ordering or a literal bound on the current operand.
Subtraction needs an ordered pair. Addition and multiplication need
representable results at both operand maxima. Division and remainder need
a positive divisor. A shift needs an amount below the operand width.
These facts apply to one instruction in the original checked
body and follow the same write, transfer and join rules as the slice facts.
The normal edge of checked unsigned addition, subtraction or multiplication
can supply a result interval for the destination. A direct assignment carries
that numerical bound to its destination after clearing old facts. The proof
interprets an admitted 64-bit unsigned integer literal using its entire bit
pattern.
For a half-open view of a slice, shared or mutable, the checker can prove
that the endpoints are ordered and the end is at most the exact slice
length. A live exact reborrow or shared copy retains that length. Creating
a narrower view gives the result a different extent. Writing an element
through a mutable view keeps its length. Replacing the view, or borrowing the
variable that holds it, does not.

For a closed sealed byte cursor, the checker replays the constructor and every
function that can construct or write its exact two-field representation. The
input is an already supplied immutable byte slice. Construction starts at zero.
Every normal exit from a transition preserves the original input loan and a
position between zero and its length, inclusive. Replay follows the checked
instruction edges and checks arithmetic, shifts and byte or subrange access.
An unmodeled write, call, escape or custom cleanup prevents discharge. Replay
refusal or exhausted proof fuel leaves the obligations in the report.
`cursor-invariant` gives the checked representation's type index. Its
`cursor-site` rows give the same type index and the exact function and
instruction indices where the representation can be produced or changed.

The table below comes from the language-trap paths in `interpreter.vva`,
`interpreter/scalar.vva` and `interpreter/io.vva`. Invariant errors from malformed
unchecked IR are outside this checked-program contract. Allocation and stack
exhaustion are named exclusions; allocation includes allocation/borrow identity
representation exhaustion in the interpreter.

| Instruction or kind | Report class | Trap condition |
| --- | --- | --- |
| `requires` clause | `precondition` | False predicate before body instructions (R0009). |
| `ensures` clause | `postcondition` | False predicate on a reachable normal return (R0010). |
| `trap` | `explicit-trap` | Every explicit message, including producer fallback messages; text grants no authority. |
| Integer `unary -` | `checked-arithmetic` | Negation overflow. |
| Integer `binary +`, `-`, `*` | `checked-arithmetic` | Checked integer result is unrepresentable. |
| Integer `binary /`, `%` | `division-remainder` | Zero divisor, or signed minimum divided/reduced by -1. |
| Integer `binary <<`, `>>` | `shift` | Amount outside the type width, including a negative signed amount. |
| Indexed `read`, `borrow`, `slice-borrow`, `view-range`, `assign`, `drop`, `drop-if`, `tag-test-place` | `index-bounds` | Any index projection fails during place resolution. |
| `view-range` | `range-bounds` | Reversed/out-of-bounds range or unrepresentable inclusive endpoint. |
| `view-range` on text | `utf8-boundary` | An endpoint is not a UTF-8 character boundary. |
| Intrinsic `split_at_mut` | `index-bounds` | Cut beyond the slice length (R0003). |
| Intrinsic `disjoint_mut` | `index-bounds` | Equal or out-of-bounds element indices (R0003). |
| Intrinsic `assert` | `assert` | False condition. |
| Intrinsics `world_arg_len`, `world_arg_copy` | `argument-bounds` | Invocation argument index is out of bounds. |
| Intrinsics `stdout_write`, `stderr_write` | `host-write` | A strict output write fails. Other fallible host operations return error values. |
| `invoke`, `dyn-call` | `borrowed-call` and possible concrete bodies | The indirect instruction retains its conservative row. Actual traps in a body require their own sites and coordinates. |
| `call`; owned `drop` and `drop-if` | Follow callee/destructor instructions | The authority graph supplies edges; do not count a call again as a trap site. Structural host-handle cleanup itself returns no language trap. |
| `text`, `int`, `float`, `unit`, `array`, `struct`, `variant`, `discriminant`; non-indexed place operations; remaining unary/binary operations; `if`, `else`, `end`, `loop`, `break`, `continue`, depth-selecting transfers, `return`; remaining intrinsics | None outside resource exclusions and followed cleanup/calls | Wrapping, bitwise and floating arithmetic, comparisons and casts add no language trap. Invalid UTF-8/character construction, empty-vector pop and a refused refcell acquisition return values. |

Rows count instruction/class pairs: one instruction may contribute several
classes, but multiple index projections contribute one index class. `kind` rows
give raw and residual counts. `function` rows give the current index, quoted name
and whether its closure is nonempty before/after the discount. `site` rows give
function/instruction indices, class, disposition, file index, line, column,
quoted path and, for explicit traps, the message. Coordinates describe this
input only and are not persistent site identities.

The tag discount marks an explicit trap `discharged` only when false branches
of direct tag tests on one unchanged enum place exclude every variant. An
immediately preceding tag test with an immutable Boolean result supplies the
fact. Writes, moves, borrows, calls, intrinsics, joins and loop boundaries forget
facts, even when unrelated. False branches use the state from before their
condition, never the true arm's mutations. The trap remains in IR and native code.

In a program with [sealed invariants](#mutable-sealed-invariants), the report can
also discount a single shared-slice index and an integer increment by one. The
checker records these proofs at exact instructions after joining the incoming
states. The index must be strictly below the length of the same resolved slice
descriptor. The increment needs a strict upper bound at its integer width.
Writes to a dependency invalidate the corresponding fact. Both engines retain
their runtime checks. The [Reader control](../tests/fixtures/invariant_reader.vva)
exercises the successful read, the end-of-input exit and the residual index
without a strict bound. Run `bash tools/invariant-reader-test.sh COMPILER`.

The ordinary test batch matches observed trap diagnostics to residual instructions
in each engine's exact checked selection, including rechecked inlining. Its
`--stats` reports instruction matches, pre-entry cases and excluded resources.
Matching uses file/line plus class and complete explicit-trap message; several
instructions may share a line. Fresh execution is needed: reused observations do
not rerun this witness. These finite checks falsify errors; they prove no universal
property.
