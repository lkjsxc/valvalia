# Direction

valvalia is an AI-native general-purpose language. Agents query and change
semantic structure at Chromium scale. One self-reproducing binary, checked
IR and capabilities for every effect make this independently verifiable.
Applications are specimens. Text is the mergeable projection. The owner decides
whether to change representation.

## Semantic boundary

Guard policy selects admitted graphs for [implication certificates](proof.md).
An independent kernel checks supplied refutations. Keep proof search outside
the kernel and guard preservation separate from caller compatibility.

Checked valvalia IR defines program identity and is the single trust boundary.
Keep elaboration untrusted and the checker independent. The interpreter shares
only the IR data module with the checker and backend. Native emission consumes
checked IR and the sealed runtime interface. Direct IR mutation and independent
interpretation test that boundary.
Derive scalar-fact invalidation and the Lean decoder from one opcode table.
Choose surface forms for the concepts they express. The optional Rust witness
checks shared behavior. Prefer existing IR and library contracts. Evaluate new
trusted semantics against an explicit model and real programs.

Keep [owner origins](ir.md#returned-owners) explicit in direct signatures.
Check moves independently and bind the map into link identity. Equal
payloads alone cannot establish that the same owner came back. A sealed
constructor can promise a particular variant and input at a field.
A top-level enum result can instead promise which owner a particular
variant carries whenever that variant is returned. Keep the choice of
variant and the number of predicate calls separate from owner identity.

Total scalar predicates and captured lengths belong in checked function interfaces;
both engines enforce preconditions and normal-return postconditions.
Diagnose direct-call overflow using exact operands and existing scalar semantics.
Infer brands for arena handles before publication. Keep runtime incarnation checks.
Authority is explicit. Declared promises cover function calls, trait and erased
dispatch, and owned dynamic cleanup. Prove each promise independently and retain
it in interfaces and checked meaning. Track shared references in containers
by the [union of origins per leaf class](ir.md#ownership-loans-and-control).
Require direct calls to declare every possible new source stored behind a
mutable parameter. Parallel processes use separate heaps and immutable
transfers. Scoped parallel calls share ordinary storage under one checked
loan set and empty host authority, with deterministic serial semantics.
[Scoped tasks](language.md#scoped-tasks) keep the wait inside the fork
and require the owner to consume the result. For a [batch](language.md#joining-a-batch),
one linear join covers every worker, including the empty case.
Two jobs can propose changes to one value. Its owner applies them after
both shared loans end.
For a [fallible batch](../tests/conformance/task/proposals.vva), finish
all proposals before choosing the first error or committing in input order.
[Message batches](language.md#ordered-message-batches) give each producer
one private output. Publish messages at the join in producer and send
order so that no task can wait for a peer or observe scheduling.
[Worker pools](language.md#worker-pools) carry owned state across joins.
Keep shutdown linear, check replies against the issuing pool and its
latest version, and let the owner drain a stream between steps.
Foreign code runs in confined processes. Evaluate mutable views in
containers, in-image foreign calls,
unwinding and compile-time evaluation with the formal stream as needs arise.
Specify ownership, effects, failures, execution refinement and trust boundaries.

## Equality under partial information

[Finite families](language.md#finite-families) preserve the correlation
between observations. Equal sets of possible times can hide disagreement
in every individual reconstruction. Intern an anonymous type by its
resolved family and exact nonempty column of world and value pairs.
Keep a unanimous value separate from a single choice valid in every
world. Evaluate with existing checked const functions. The IR checker
continues to enforce concrete type identity and ownership. The source
model supplies the premises about the observations.

## Levels for compile-time records

A [compile-time record](language.md#compile-time-records) can choose
an index and its sentinel together. The caller needs the element type
for storage and the matching value for encoding. This
[executable example](../tests/conformance/universes/format.vva) yields 511.

```rust
comptime struct Format { element: type, sentinel: usize }
const fn format(n: usize) -> Format {
    if n <= 255 { Format { element: u8, sentinel: 255 } }
    else { Format { element: usize, sentinel: n } }
}
comptime fn empty(comptime f: Format) -> f.element {
    f.sentinel as f.element
}
fn example() -> usize {
    let a: format(255).element = empty(format(255));
    let b: format(256).element = empty(format(256));
    (a as usize) + b
}
```

Assign order zero to runtime types. Write `U(k)` for the classifier
of order-k types, with `type` denoting `U(0)`. The classifier `U(k)`
has order k + 1. Infer the least order satisfying every field and
every function input and result after resolving aliases. Storing a type
of order k requires at least k + 1. Storing an ordinary value requires
at least the order of its declared type. Use the maximum of these
requirements. Thus `Format` and the signature of `format` require order
one. A registry storing the type `Format` itself requires order two.
A registry storing just a `Format` value can remain at order one.

A compile-time function has the maximum order of its domain, result
and captured environment. In the example, `empty` returns a runtime
value but needs an order-one input to select its return type. A record
containing the function `format` needs order one. Storing the type of
that function in a field requires order two. Classifiers are exact.
There is no implicit conversion from `U(k)` to `U(k + 1)`. Resolve
projections such as `f.element` only after substituting a checked
compile-time value. Reject a runtime-dependent choice of layout.

Solve equalities before strict inequalities. Reject any cycle containing
a strict increase at the offending field or alias. In particular,
`U(k) : U(k)` requires k ≥ k + 1. Reject unsolved orders at public
boundaries. Only order-zero layouts reach valvalia IR. Evaluation may
select types and construct ordinary expressions, and the independent
checker still verifies each concrete result. The
[focused cases](../tests/conformance/universes/) cover direct, aliased,
function-signature and mutually recursive failures.

The implemented slice uses `type(k)` for an exact classifier and `type(_)`
for inference. It constructs records of named types and `usize` values.
A [two-level registry](../tests/conformance/universes/registry.vva)
stores a record type and a function type. Storing whole record values,
capturing environments and general function bodies remain future work.

## Interface-sufficient checking

Check interface types, ownership, views, destruction, authority, target, producer
and linkage. Check units independently at the active frontier. Prove ceilings from
bodies. Verify finite owners, exported operations and write exclusion on failure.
Before publication, replay authored client models with the entry's exact checked imports.
Check sealed Reader call closures against the model for loan origin, interval and frame on each exit.
Keep whole-program checks and graph packs. Measure units and ranges.
Add an IR seed or target on demand.

Sealed representation belongs to its defining unit. Linear owners must transfer
or be discharged on normal return. Vector facts track an empty queue or a pop
witness from that vector.

Label source claims and checked instances. Bound queries and check edit transactions.
Compare checked identities and publish through checked operations. Authenticated
history supports inspection. Current admission requires current proof.
Statement insertion binds a unique complete authored statement to its function
and checks the full candidate in the ordinary transaction.
An edit can require exact identity of checked predicate graphs across its
selected instances. Source coordinates can move without changing that identity.

## Evidence that advances the language

Use complete programs on both engines, checked guarantees Rust cannot express,
and changes a fresh agent can complete through commands to assess progress.
Keep exact refusal and differential controls. Prioritize complete real-program
language refusals before optimizer work. Use the unchanged-source census when
integration needs it. Revisit diagnostic recovery, query and help growth, predicate
syntax, checkpoint scope and large-body edits when concrete workloads expose a
gap. Separate diagnostic observations from admission. Use generational arena handles
for long-lived graphs. [Independent programs](real-programs.md)
lead Programs. The [runtime demand table](runtime-demands.md) maps its needs.

Use ordinary source forms and check for large performance regressions.
Function items use the resolved declaration and concrete type and const
arguments. A function item may choose a fresh input lifetime on each call
when its definition proves the named lifetime independently of callers and
the concrete signature preserves that proof. Checked calls carry authority
and lending contracts. Owned `Fn` and `FnMut` objects and generic authority
promises follow. Agree on field paths and unit opacity with the formal
stream before extending checked IR.

## Build optimizer passes, then measure

Keep optimization untrusted and recheck its output. Compare native behavior
against interpretation of the original IR on the same source and output oracle.
For optimization work, weigh repeatable improvement on representative workloads
against costs and regressions. Record the attempt and verdict in the
[optimization ledger](optimization-ledger.md). Check other changes for material
performance regressions in proportion to their impact. The compiler producer
currently uses an inline limit of 64. An ordinary `build` defaults to 48, and
`run`, `test` and other commands default to zero.

## Delivery

The published compiler and seed are static x86-64 Linux executables with an
embedded source library and runtime. Use [Linux AArch64](native-targets.md)
as a second native target to exercise the same checked valvalia IR and
sealed runtime across instruction sets. Reuse that encoder for
[Apple silicon objects](macos-arm64.md) with an explicit libSystem
interface. Select the target for source
configuration and emission. Keep the checker and interpreter independent
of machine selection. Evaluate new targets and hosts against their ABI,
reproducibility and execution guarantees. Maintain one active implementation.
Plan concrete migrations for affected users, saved artifacts or published consumers.
Require byte-identical consecutive current-emitter generations. Port gate
contracts to checked source and preserve the independent witness. Match landing
checks to the change, verify the stored-seed fixed point and watch exact hosted CI.
Use local gates only to reproduce hosted failures.
Releases require the native and real-program host-tool gates on the same commit
and attempt. Keep representation limits explicit, adapt to resource refusals and
report measured costs in the owning topic.

See [compiler rules](compiler-rules.md) for subsystem changes and [status](status.md)
for current results and next work. The [IR](ir.md) and [language](language.md)
references own their respective contracts.
