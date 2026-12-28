# Field-path contracts and unit owner opacity

Design note for the first proposed IR change. The note itself changed no IR; [what was built](#what-was-built) lists the part that now exists. A path to a value in an entry snapshot and a path describing the referent of a returned loan answer different questions. Keep their typing and operational rules distinct.

## Snapshot rule

Start with a parameter or its permitted shared dereference, followed by declaration-order fields of plain structs, ending at a scalar already admitted by the predicate language. The checker can derive every intermediate type and the terminal scalar width and signedness from the checked interface. Reject an invalid field before interpreting a predicate. Exclude cells, heap traversal, dynamic indexing, union or variant selection, methods and side effects from this first rule. Each needs its own observation rule. Preserve the existing arithmetic, overflow and trap behavior of scalar predicates.

Evaluate the path against the function's entry snapshot before the body can mutate storage. Store the scalar result with its type for use in a postcondition. The first proof should commute projecting that path with binding the actual arguments to the callee frame. A second proof should show that later legal mutations cannot change the saved observation. A numeric equality between two snapshots gives no storage identity, reference origin, alias exclusion or permission to read either location later.

The first field-path delta is entry-only. An old/new contract such as a push growing a length by one also needs an exit observation for an exclusive referent. Observe through the exclusive loan as it returns to the caller, after the callee's last write. Prove that both observations concern the caller's same allocation incarnation. The storage-identity obligation in `Scope.scoped_origin` supplies the shape of that link; the write, exclusive reborrow and exit observation still need semantics.

## Owner rule

At a separately checked unit boundary, identify the declaring unit through the authenticated interface and its checked type/member identity. Check privilege at every path segment and every operation the proposed abstraction reserves, including construction or replacement if either can break its invariant. A visible outer field containing another unit's type gives no privilege to traverse that type's opaque members. An exported predicate on an opaque type needs an explicit public observation whose implementation the owning unit verifies, or a refusal. A source name, numeric type index, raw IR annotation or nominally identical type from a different unit cannot supply the authority. Monolithic IR with no authenticated owner context cannot establish an owner-only claim.

Monomorphization must preserve the declaring unit of each specialized type and member in both the IR and its authenticated interface. A consumer that instantiates an imported generic opaque type keeps the provider as its owner, including for nested specialized members.

For separate checking, state both obligations. The provider's checked body establishes its exported observation or invariant on the applicable exits. The consumer uses only that authenticated contract, with an explicit precondition at each call or privileged operation. A changed provider body can preserve the caller proof when the new body still establishes the same contract. A changed field identity, type, visibility, owner or contract semantics can invalidate the proof even if a predicate's spelling and final scalar type stay identical.

## Small acceptance test for the delta

| Change one thing | Required observation |
| --- | --- |
| Make a legal mutation after taking the entry snapshot | Postcondition still sees the entry value on both engines. |
| Swap two adjacent same-typed fields with different meanings, including inside an imported nested type | Interface/evidence comparison binds the declaration identities and typed path through every segment. Stale evidence is refused or rechecked. |
| Replace the authorized owner with an unrelated unit declaring the same visible names | The imported owner-only operation or nested inspection refuses. |
| Return an unrelated loan with an equal scalar at the same path | Value equality does not discharge the existing returned-origin check. |
| Change only an internal provider body | Recheck that body. The caller may reuse its proof when the provider still establishes the identical imported facts. |
| Instantiate a provider’s generic opaque type in a consumer, then attempt an owner-only field read there | The consumer-side read refuses. Specialization preserves the provider’s declaring-unit identity in the IR and authenticated interface. |

Before landing, specify the text, binary and authenticated unit changes together, give the independent interpreter rule and show a passing twin and hand-edited whole-IR refusal. Bind cached evidence to the contract semantics and the participating interface identities. No change to the compiler, caches or runtime is proposed in this branch.

## What was built

The entry-only snapshot rule and the refusal half of the owner rule exist. Nothing here is proved in Lean.

**IR.** Two clause leaves, `param_field:P:F1.F2…` and `result_field:F1.F2…` (binary node tags 11 and 12). The root is a struct or one shared reference to a struct, every step is a field of a struct that is neither sealed nor must-consume, and the end is a bool or a 64-bit integer. The checker derives each intermediate type from the checked type table and refuses the clause otherwise (`src/check/kernel/spec_contracts.vva`, `field`). The raw interpreter repeats the rule on types and again on the value it reads (`src/interpreter/spec_contracts.vva`). [docs/ir.md](../docs/ir.md#function-specifications) states both.

**What the checker now trusts.** That a clause with such a leaf is total: each engine can read one word at entry, or at a normal return, without a trap, a call or a write. That holds because the path enters nothing that can be absent or shared mutably: no enum payload, index, box, vector, cell or second reference, and the one reference at the root is a live shared loan of an initialized parameter. The checker holds **no fact** about a field leaf. It proves no clause from one, discharges no call with one and removes no guard. A wrong leaf rule could therefore admit a clause whose read is not total. It could not make a refused call pass or change a value the body computes.

**What stays untrusted.** Which calls the source refuses. Source admission (`src/elaborate/spec_discharge.vva`) tracks field values of locals, lets a shared reference stand for the struct it lends, learns fields from postconditions of the call that returned a struct, and forgets all fields of a local at a write it cannot follow, a drop and an exclusive loan. An error there refuses a valid call or misses a refusal. A missed refusal leaves the guard, which both engines always run (`R0009`, `R0010`).

**Entry-only.** A parameter behind `&mut` is refused in both kinds of clause, so no clause reads a referent that the body may have written. The old/new form through an exclusive loan described above is not built.

**Owner rule.** Only by refusal. A sealed struct cannot be on a path, including a generic one that a consumer instantiates, because the instance keeps the sealed kind. The source also requires that the declaring function may name each field (`E_PRIVACY`). There is no public observation of an opaque type, and the unit-owner half of this note is not built.

**Evidence.** No evidence about a field leaf is cached or serialized, so none can go stale. A unit header carries the leaves in its predicate graph, and a consumer checks the path against its own type table. The implication checker and the counterexample search model one value per signature position and decline a clause with a field leaf.

| Row of the acceptance table | State |
| --- | --- |
| Legal mutation after the entry snapshot | Covered on both engines: `bump` in `tests/fixtures/spec_contracts_fields.vva` passes only with the entry value, and `spec_contracts_fields_entry_post.vva` stops with `R0010`. |
| Swapped same-typed fields | The graph holds ordinals, so a swap changes the header's graph or the struct it is checked against. No cached evidence exists to recheck. The `field-exchange` case of `tools/spec-contracts-units-test.sh` exchanges two fields of a provider and requires that nothing of the old header is reused. |
| Unrelated owner with the same visible names | Not applicable yet: no owner-only observation is admitted. |
| Unrelated loan with an equal scalar | A field leaf gives no origin fact. The returned-origin check is unchanged. |
| Internal provider body change | Unchanged unit rule. |
| Generic opaque type instantiated in a consumer | Refused: the path cannot enter a sealed struct. |

Run `bash tools/spec-contracts-test.sh COMPILER fixtures` for the source cases and `COMPILER test tests/conformance/ir` for the hand-edited IR.
