# Structural operations and checked review

Text is the stored Git projection. The compiler addresses resolved source items,
checks a complete candidate, then publishes that projection through an
authenticated recovery protocol. These operations do not introduce a second
trusted program representation.

## Asking the source as it is

`valvalia query SOURCE --kind KIND --id ID` with no `--store` reads the source
now. It needs no earlier build, store setup or supplied key. `SOURCE` is the
program's entry file, with the same `--source-dir`, `--library-dir` and
`--no-library` as a check of it. The first line of the answer says
`validation=compiled-in-this-run`, `freshness=read-in-this-run` and
`selection=live`.

For programs with a library, the compiler keeps a [disposable catalog](../bench/live-query-catalog.md)
under `$XDG_CACHE_HOME/valvalia/live-query`, defaulting to
`$HOME/.cache/valvalia/live-query`. The compiler ignores a relative
`XDG_CACHE_HOME` and skips reuse without an absolute cache or home path.
It requests mode 0700 for new directories and 0600 for the catalog files
and key, subject to the process umask. Existing directory modes stay unchanged.
The catalog can contain source text and diagnostics. A private file beside it,
`live-query.key`, authenticates this data alone. Removing both resets reuse.
Pass `--no-store` to avoid reading or writing the cache. `--store-bytes` bounds
its managed contents. An unavailable cache simply leaves the source route.

The compiler checks the executable identity, source selection, configuration,
and contents of every file that contributed, including includes and absent
module candidates. On a match it rechecks the original valvalia IR before
answering any question about a checked program. A refusal can supply source
claims and diagnostics only. This cache never publishes a snapshot. Use a
published index to ask questions about a particular earlier build.

A plain `valvalia check SOURCE` may read a successful live query's original
valvalia IR. It authenticates the current compiler and request, checks
the input contents and runs the independent checker again. A changed input,
an earlier refusal or an unusable record leaves the ordinary source check
in charge of diagnostics. This lookup writes nothing. Batch checks,
explicit stores, `--items` and `--blocker-sets` use their own routes.
Pass `--no-store` to skip the lookup.

Three kinds find a place without a known identity. `find --id NAME` lists the
declarations whose own name is `NAME`, the impl blocks of a type named `NAME`
and the files that end in `NAME.vva`; the match ignores case and takes the
last name of a longer path, so `--id std::vec::Vec` asks for `Vec`, and the
answer then says so in a `fact=name-only` line: the path selects nothing. A type
that the compiler builds in, such as `Vec`, is declared in no file: its impl
blocks are where the library gives it methods, and the first line of the
answer says so (`built-in=`). Locals, call sites and parameters are not
listed: ask their function. `files` lists every indexed file. `problems` lists
what the compiler refused, all of it or under one `--id`.

A program that the compiler refuses is still answered when it parses and its
modules and imports resolve. A method the library lacks, a type error, a
borrow conflict and a name that does not resolve inside a body are all such
refusals. Then the first line says `current-check=refused`,
`checked-ir=unavailable`, the number of problems and the first one. The source
claims are there: outlines, text, signatures, types as written and the
references that name resolution settles
(`source-reference-coverage=resolved-names-only`: a method call that needs a
type to find its target is not recorded, so an empty `uses` answer says
`claim=resolved-names-only
not-recorded=uses-that-need-a-type-such-as-method-calls` and proves no
absence). Each refusal is a
`level=compiler fact=refused` line with file, line, column, code and message.
It stands under `crate`, in the metadata of the innermost declaration that
holds its place, in the outline of that declaration's parent, and in the
outline of its file. No checked fact exists: `callers`, `callees`,
`instances`, `layout`, `authority` and `contracts` answer
`fact=unavailable reason=the-compiler-refused-this-source`, and a
neighborhood says `users-coverage=resolved-names-only
checked-instance-coverage=none`. The compiler stops at its first refusing
stage, so a declaration without a refusal line is not thereby checked:
`problems` under such a declaration answers
`claim=no-refusal-is-placed-in-this-declaration checked=no`. A
refused program is never published as a snapshot: `build --index` refuses it as
before and names the query that reads the source instead.

A program that does not parse, or one of whose modules or imports does not
resolve, has no identities to index. The query then reads once more with an
empty entry file, which leaves the library the program would have used, and
answers from that: the first line adds `indexed=library-only
reason=the-program-does-not-parse-or-resolve`, `problems` lists the program's
refusals under `crate`, and a question about the program's own declarations is
refused with that reason. An import that the library lacks is the usual cause,
and `find` in the library is the usual next question. With `--no-library`
nothing is left to index: the query prints the compiler's located refusals and
`E_QUERY_SOURCE`, and writes nothing to stdout. No command answers before the
source is corrected, so this refusal names no next command. It ends with
`fix: correct FILE:LINE:COLUMN, then ask again`, the place of the first
refusal.

A query whose entry file does not exist, or that names no entry file and
asks about no file, also ends with `fix:`: the entry is not known, so no
command can be printed whole.

Every other refusal ends with `next:` and a command that can be typed as
printed; the command is the last thing on its line. A query without `SOURCE`
that asks about a file takes that file as the entry. A missed identity lists
the declarations of its last name. A name is found whatever its case, but the
next command asks only a declaration written as typed, and only one under the
owner that was typed (`Ledger::total` finds `ledger::total`). When the typed
owner is a type (it has impl blocks, or the compiler builds it in) and holds
none of them, a member of that type was asked and no declaration is chosen:
the next command is `find` on the owner, which lists that type and its impl
blocks. When the owner is a path that holds none, a single declaration of the
name is asked wherever it is declared (`std::vec::VecDeque` finds
`type@std::vec_deque::VecDeque`), and of several the next command is `find` on
the name. When the name differs in case the next command is `find` on the name. A type that the compiler builds in is named as
declared in no file. A stale impl block identity is answered with the `impls`
of its type: the hash it ends in is of the names of the block's members and
changes when one is added, removed or renamed. A missed path lists the indexed
files of that name and asks the first of them. When no file has the name but
a declaration or an impl block does (a module written inside another file, a
built-in type), the next command is `find` on the name; otherwise it lists
every indexed file in one answer. For `DIR/mod.vva` the name is `DIR`. A kind
that does not exist is answered with the kinds and a command that answers for
what was typed. A byte bound that is too small for the first fact names the
usual bound, or twice what that fact takes. A stored question that finds no
index names both the build that publishes one and the same question without a
store.

A cursor of a live answer is bound to the digest of the source read and to the
question, not to a key. After the source changes it is refused, and the next
command is the question from its start.

## Asking without reopening source

Build with `--index --store DIRECTORY --store-key KEY` and retain the printed
snapshot identity. Query with the same source/library selector and explicit
`--snapshot ID`. The selector identifies the build context; query never opens
the source tree. The version-three snapshot identity includes its producing
compiler's exact executable digest and authenticated container manifest. An
explicit pin authenticates a locator, the fixed manifest and requested node
extents without reading the current executable or the whole container. The answer
reports `producer=HEX`, `validation=authenticated-producing-compiler` and
`current-check=not-performed`: the facts were admitted by that producing compiler.
The query reader cannot turn historical evidence into a current checker proof,
image admission or gate reuse. Unpinned lookup and ordinary compilation keep
the existing current-producer authentication path.

Every answer says `freshness=not-asserted`. Without a pin, a valid old
latest-pointer record is possible; a historical explicit pin also does not
claim that the current source tree still matches it. Missing, incompatible or
corrupt pinned data refuses without falling back to another snapshot or producer.

Every fact begins with an identity and a level. Generic declarations, resolved
references and inferred definition types are `source-claim`. Monomorphic
operations, reachable effects, ownership cleanup and layouts are `checked-ir`.
An instance's source association is still a labelled producer claim. Native code
sizes are measurements of the selected emitter output, not a checker theorem.

`outline` returns signatures to a chosen depth. `item`/`text` returns one
authored item's exact source; `slice` adds the signatures it directly mentions and can
expand to a specified depth. `uses`, `references`, `callers`, `callees`,
`impls`, `instances`, `type`, `layout`, `authority` and `dependents`
have explicit identities, bounds and continuations. The entire reply, including
protocol and cursor, is subject to `--bytes`. A bound that cannot contain a
valid reply refuses before writing stdout. See the authenticated snapshot
contract in [IR](ir.md).

`neighborhood` combines the existing authenticated file-outline, declaration,
reference and checked-instance facts into one bounded direct-neighborhood query.
Use `--kind neighborhood --id src/math.vva` to start with a source file, or
`--kind neighborhood --id math::increment` for a canonical declaration. It
returns the root's authored definition and location, direct dependency/user
identities with their metadata and source signatures, and independently checked
instance signatures when demanded. Neighbor bodies are **not** expanded and
`--depth` must be 1. A missing checked instance, unknown referenced identity,
or partial source-reference coverage is explicitly labelled unavailable.
References and inverse users are recorded-site claims, not a proof of global
completeness. The query reads the existing immutable authenticated index, not
the filesystem; stale pointers retain `freshness=not-asserted`. Its bounds,
cursor authentication and cross-producer checks are identical to other queries.
For a snapshot built before the file-membership fact existed, a file-neighborhood
request refuses; a new indexed build is required.

`file-outline` bridges a source path to authored declaration identities. Use
`--kind file-outline --id src/math.vva` with the same snapshot selectors as
other queries. The path is relative to `--source-dir` when selected. An
absolute indexed path or a quoted `$std/` library path also works. The reply
lists signatures for declarations at the top level of that file. An external
module declaration belongs to the file containing `mod`; the loaded file's
outline lists its own declarations. Copy a returned identity into `neighborhood` for its definition and direct
dependencies/users; use `outline` for its children. Navigation replies include
a short reader hint in the protocol header (not an authenticated source fact). File outlines use the same bounds and
authenticated continuations as item queries. A missing outline refuses,
including for a historical index that predates this fact.
An item query that misses a `.vva` path points to `neighborhood` and file-outline.

Signature text is trimmed at its ASCII whitespace edges and split at UTF-8
boundaries into fragments of at most 1,024 bytes. One-fragment signatures retain
their original fact spelling. Longer signatures add `chunk=` (zero-based,
16-digit hexadecimal) and `chunks=` (decimal total); `bytes=` is the full
signature byte count, and only the last fragment has `complete=true`.
Both signature and parent-outline queries include every fragment and continue
through the usual authenticated cursor. Fragment indices determine their order,
including when multiple fragments contain identical text.

A supported pinned snapshot retains the facts its producing compiler published.
Reading a historical pin does not replace or upgrade those facts. Version-three
readers support historical producers using the same page format, now four; other
pins and version-two cursors refuse and require rebuilding the index.

Each snapshot owns one immutable-by-publication container. Its fixed authenticated
manifest binds the source/IR identities, root extent and complete physical length;
a query checks exact EOF, then reads and authenticates only the bounded node
extents its answer needs. The total file may exceed the reader's per-read limit:
that limit applies to individual manifest/node allocations. A retained readonly
descriptor does not seal the inode against another writer; already verified owned
bytes remain valid historical evidence, without a freshness claim.

A page stores each fact once. A line that opens with the identity of its own key
omits it, and the reader restores it. Two lines follow from an item's metadata
and are not stored: its direct-neighborhood line, and the line that says no
checked instance was demanded.

Every new snapshot charges its full container to the store budget. It can
duplicate payloads retained by an earlier snapshot; unchanged reuse keeps the
same identity. The first writable opening retires exact old semantic page/root/
latest/locator names under the existing lock, while preserving unrelated signed
entries. This first migration still visits the old population. Old-format writers
must not share the directory with the new format.

## Semantic identities and selection

The application root is `crate`; the external standard-library root is
`type@std`. Module-scope declaration IDs preserve their resolver crate and
namespace. External paths use `std::…`; an application's own `std` module
uses `crate::std::…`, even when no external library is loaded. Other application
paths omit the initial `crate::`. An authored module named `crate` receives a
located `E_IDENTITY` refusal during catalog construction.
Modules, structs, enums, traits and aliases use `type@PATH`; free functions
and constants use `value@PATH`. A legal module/function pair is therefore
`type@shared` and `value@shared`. The marker qualifies the final path
segment. A function inside that module is `value@shared::value`, with
parent `type@shared`.

Descendants retain their owner's complete identity: `value@f::param:x`,
`value@f::body:EPOCH::call:0`, `type@Pair::field:a`,
`type@E::variant:A` and `type@Tr::type:Item`. Associated methods keep
their existing identities, such as `S::new`, `Tr::f` and `<S as Tr>::f`.
Implementation, use and macro identities also keep their existing forms; query
the outline for their exact spelling. Checked-IR instance and type IDs retain
`ir:PATH` and `ir:type:NAME`; their source associations name canonical
source identities. Crate provenance is retained inside associated-method,
implementation, use and IR stems too. Declared and inferred type values,
signatures and outline text retain source display spellings. These displays
are not selectors and are not used to reconstruct identity joins. Refactors
retain separate canonical type evidence, including crate provenance; equal
displayed names can belong to distinct source identities. Copy a printed
identity when selecting an item.

Types without a source declaration use `builtin@NAME`, including families
(`builtin@Vec`), concrete types (`builtin@Vec<i64>`) and primitives
(`builtin@i64`). An authored `Vec` is `type@Vec`. Bare `Vec` refuses when
both exist; each printed key selects its own evidence. `builtin@Vec` collects
implementation facts across its concrete instantiations. Existing `ir:type:NAME`
keys identify the checked type records. A builtin and an authored type whose
associated or implementation stems still coincide receive a duplicate
`E_IDENTITY` refusal; no colliding stem is silently selected.

A unit, tuple or fieldless braced struct occupies both resolver namespaces but
has one authored identity, `type@S`. It reserves `value@S` against a second
declaration. Constructor references target `type@S`; an explicit
`value@S` selector refuses and identifies that owner. Bare `S` uniquely
selects the struct. Same-namespace duplicate declarations remain invalid.

Edit identity selectors, including `id`, `parent` and `before`, and query
`--id` use the same selection rule. A selector containing `@` must have
exactly one `type@`, `value@` or `builtin@` prefix and a nonempty remainder;
it selects only that canonical key. An absent or malformed explicit key refuses.
A bare selector is checked as its exact spelling, `type@SPELLING`,
`value@SPELLING` and `builtin@SPELLING`, with equal precedence. These candidates
are literal concatenations: `std::x` addresses the external root,
`crate::std::x` addresses the application's module, and `$std::x` is absent.
Exactly one match selects that identity. Multiple matches refuse with
`E_EDIT_AMBIGUOUS` or `E_QUERY_AMBIGUOUS`, listing canonical candidates and kinds.
Candidate lookup includes the complete metadata set: source items and roots,
builtin families, concrete type instances and checked-IR identities.
Applicability is checked only after selection. An edit requires an editable
source item or source module root; a uniquely selected builtin or concrete
type metadata record does not supply an edit target. For example,
`builtin@Vec` and `type@Vec<i64>` can select query evidence while refusing as
edit targets. The operation or query kind never chooses a namespace, and an
exact-text `expect` does not disambiguate a selector.

Detailed comparison applies the same candidate rule to the union of identities
recorded before and after the change. It resolves ambiguity before checking
whether the selected identity supports source or checked-IR detail. Newly
published query metadata must contain exactly the candidate keys used by the
edit catalog.

Query selection uses authenticated snapshot metadata without reopening source.
When a bare spelling selects a canonical identity, the report includes
`selected=CANONICAL`. Query cursors bind that canonical selection, so the
unique bare spelling and canonical spelling resume the same cursor. Historical
pins retain their producer's stored facts and exact bare keys; reading one
does not rewrite its identities or assert current freshness.

Physical file moves, whitespace and neighboring items do not determine
canonical identities. Adding an opposite-namespace sibling leaves existing IDs
unchanged, while making their shared bare selector ambiguous. A semantic path
rename or move changes the addressed path.

An anonymous `_` parameter uses `::param:POSITION`, where POSITION is its
zero-based position in the complete signature, including a receiver. For example,
`fn f(_: u8, named: i64, _: bool)` has `value@f::param:0`,
`value@f::param:named` and `value@f::param:2`. Numeric positions cannot
collide with legal parameter names. Anonymous IDs remain stable until signature positions
change; after adding, removing or reordering parameters, query the new outline.
`::param:_` is not an alias. Signature changes and inlining refuse a referenced
wildcard until it has an explicit named-parameter decision.

A binding or call site belongs to the token-normalized body epoch plus its local
ordinal. Reformatting and comments preserve that epoch. After a token change
there is no promise that a prior body-local identity still denotes anything.
Use the enclosing function identity for a whole-body replacement, or query the
new body first.

Default and Debug derives have semantic function and implementation identities, but their
expansion is not an independently authored source item. The catalog validates
the complete parser Item relation for functions and implementations, then
recognizes the exact resolved Default expansion of a defining struct and Debug expansions of structs or enums. Debug validation checks the canonical trait, copied generic contracts, field labels/order, borrows, exhaustive variant patterns, builder calls and fresh generated nodes. Unknown
orphan functions or implementations refuse with `E_IDENTITY_ORIGIN`; the loader's
injected module declarations are outside this narrower authorship rule.

An object type implements its trait and every supertrait. Name resolution declares
these implementations again from the traits each time, with `expansion=object` and
the object's trait as `definition`. The catalog checks each method against the
signature of its slot and the one slot call in its body. They leave no generated
reference: renaming such a trait or method is an ordinary edit.

Generated facts carry `origin=generated`, the `definition` identity and
`source-projection=false`. Their spans are labelled definition anchors.
Signatures describe the generated callable or implementation; `text` returns
`text-unavailable` instead of the defining declaration's bytes. Generated calls use
`FUNCTION::derived:EPOCH::call:N`; the epoch hashes the defining identity and
token-normalized declaration under `valvalia-derived-default-body-1` for Default or `valvalia-derive-debug-body-1` for Debug. The `expansion` fact names the producer. It is
distinct from a source-body epoch. Changing that declaration invalidates these
call IDs; whitespace and comments do not. There are no aliases for the old
erroneous source-span call IDs.

Generated reference edges retain their actual expansion owner and defining
identity in a separate uneditable collection. Shared authored field type nodes
and generic bounds remain ordinary editable references. Direct edits of a
generated item, including use as an insertion parent, refuse with
`E_EDIT_GENERATED_SOURCE`. A rename, move, signature change, inline or
removal that would rewrite a proven generated reference refuses with
`E_EDIT_GENERATED_REFERENCE`. Edit the defining declaration instead; candidate
elaboration regenerates and checks the expansion. Replay selects authored
declarations. Existing historical snapshots retain the producing compiler's
facts, including an older incorrect projection; rebuilding publishes the
repaired origin contract.

Debug-generated local bindings and enum patterns also remain outside authored spelling references. Explicit-argument formatting participates in ordinary function rename and body replacement. Implicit format captures retain a located `E_EDIT_REFERENCES` refusal when their decoded literal has no independently recorded editable byte span; the compiler does not guess an edit inside that string. [Debug query and mutation controls](../tools/debug-format-test.sh) cover both engines, unchanged source on refused transactions, and ten malformed generated-origin cases.

Declarative macros also expose source definitions, invocations and expansion
identities. A definition is named `macro-definition:N:PATH`, an invocation
`macro-invocation:N`, and its expansion `macro-expansion:N`. Definition and
authored-invocation queries retain their real text. Expanded declarations,
parameters, fields, patterns and call sites have `expansion=macro-rules`,
`source-projection=false` and an invocation anchor; they never present
transcribed bytes as writable source. Expansion references name both the
definition and invocation. Only reachable expanded expressions become reference
or call-site facts; unused arena copies are still classified as generated.

This classification is validated by reparsing the authenticated input byte map
into the exact original source program, then replaying token matching,
transcription, fresh opaque-capture materialization, immutable include reads and
name resolution. The complete resolved AST and topology receipts must agree.
The proof covers source scopes, export attributes, literal spelling, capture
contexts, parent expansions, selected rules, statement positions and splices,
identifier roles, allocation ranges and alias replacement. Replay
uses no ambient filesystem reads. These checks run while constructing an index;
bounded queries read the authenticated published facts. Missing or inconsistent
origin evidence refuses with `E_IDENTITY_ORIGIN`.

Macro expansion epochs hash the definition and invocation token streams along
the parent chain and the immutable included bytes. A same-length include change
therefore invalidates expanded call identities. A Default or Debug derive
created by a macro keeps its strict derive validator and identity, with the
macro's authenticated inputs added to its epoch. Authored Default and Debug
declarations retain their previous epoch construction exactly.

Generated local bindings use
`macro-expansion:N::derived:MACRO_EPOCH::binding:NAME:ORD`, with a separate ordinal
per expansion and name. Authored binding ordinals still count authored patterns
only. Template edits change generated epochs without changing the authored body
identity. Generated bindings have no source projection and refuse edits with
`E_EDIT_GENERATED_SOURCE`; ordinary references can still name them.

Authored captured local tokens become editable references only with complete
evidence that every emitted role is a value reference to the same local or
parameter. Rename replays the full candidate and compares chosen matcher rules,
capture topology and all caller reference targets. Mixed transactions also prove
the preserving subset separately. Rule flips refuse even when checked IR is
identical. Refusals use `E_EDIT_REFERENCES` at the captured token, with a capture
role, target or rule reason, and leave source, generation and pending state intact.
An item built from macro arguments in another order than they were written has no
span of its own; its place is the [whole call](../tools/macro-argument-place-test.sh).
[Statement controls](../tools/macro-statement-test.sh) cover pure and mixed
transactions, parameter captures, generated binding epochs and hand-expanded IR twins.

Checked authored function-body changes re-expand and recheck macro calls.
Direct generated-item changes refuse with `E_EDIT_GENERATED_SOURCE`;
renaming a helper or field with a proven generated reference refuses with
`E_EDIT_GENERATED_REFERENCE`. Unavailable targets remain partial claims.
[Macro origin controls](../tools/macro-origin-test.sh) cover indexed item,
expression and nested expansions, both engines, source-preserving refusals,
template/include epoch changes and 49 malformed-origin cases.

The gate starts five workers for macro origins. One runs source queries and
the aggregate native contract, and one runs the raw identifier edits
(`--native-edits`). The interpreter uses one worker for expression
origins, one for statement origins, and one for type, fragment token and lexical
origins. The native jobs and each interpreter scope have a 1,800-second
watchdog with a 10-second kill grace. Shard records include the fixture path
and entry, engine, exit status and elapsed nanoseconds. The `setup`,
`source-queries`, `contract-build`, `contracts-native` and
`contracts-interpreter` phase records include the entry on split runs. A
direct invocation of `tools/macro-origin-test.sh` runs the full suite on both
engines and retains the aggregate phase records.

`references-complete=false` and unresolved-reference facts are explicit limits,
not evidence that an item has no uses. Declaration-only capture deliberately
omits body references and never permits a rename proof from their absence.
Compiler checkpoints can reuse this smaller capture. Ordinary and declaration-only
inference omit the two reference-export recording vectors while retaining binding
origins, constraints and closure capture. Full recording must be chosen before
inference; it cannot be promoted from empty vectors or a warm ordinary checkpoint.
A full typed index re-infers the missing evidence unless a separate authenticated
full snapshot can be reused. The frontend rejects a late full-export request with
`E_SEMANTIC_CAPTURE` before changing the caller's catalogs.

Associated calls such as `Widget::make()` and `Self::make()` publish an
`associated-call` source reference only from a successful frontend selector.
A declared trait contract can identify its member throughout an unused generic
definition. An inherent source selection is exported only when the calling
function has no type or const parameters, its enclosing implementation has none,
and it is not a trait-owned function; lifetime parameters do not vary selection.
Classification uses the declared function owner rather than an enclosing source
span. Agreeing observed generic instances do not establish a definition-wide
inherent target.

The member's exact terminal token is separate from its type/module/alias prefix.
Rename and signature operations can therefore use a proven member reference
without renaming an owner alias. Builtin, conflicting and unavailable selections
remain explicit gaps. A type argument list before the member, as in
`Boxed::<T>::make()`, currently prevents the terminal-token proof and refuses
refactoring. A trait default calling `Self::make()` also retains the existing
frontend constructor-routing refusal; this evidence extension does not change
language admission. `uses` and `references` include the source claims, while
`callers` and `callees` continue to describe checked monomorphic calls only.

## Type-outlives source identities

Named type-outlives bounds on admitted free functions and inherent methods retain
the type parameter and lifetime declaration identities. Function type summaries
show `where T: 'a`; signature queries retain the written inline or where form and
the ordinary trait bounds beside it. A `type-outlives-bound` reference selects
only the exact lifetime token. An enclosing implementation lifetime points to its
implementation binder, independently of a method's own lifetime parameters.

Checked body edits and function renames preserve those predicates. Replacing an
item to remove a bound needed by an opaque result fails complete candidate
checking, including for an otherwise unused generic body. A transaction containing
that invalid replacement publishes none of its operations. The original source
and authenticated snapshot remain reusable. These source claims do not add a
region opcode or change the independent checked-IR contract.
`tools/type-outlives-test.sh` exercises the scoped references, both execution
engines, rename/body edits, atomic bound-removal refusal and warm snapshots.

## Core facade source identities

Primitive `usize::MAX` and the other admitted integer limits resolve to ordinary
source constants. Their reference facts select the exact written `MAX/MIN`
token and use `alias-value` to retain that stable spelling. A lexically
shadowing module or alias selects its own declaration and ordinary reference
kind. Renaming that authored constant updates only its resolved references.

A named source type that uses existing array storage keeps its declared nominal
name in query keys and type identities. Structural array spellings still display
as arrays. Thus `PhantomData<u8>` and `PhantomData<String>` remain separate
source and checked-type names even though each has zero bytes and alignment one.
The representation ID continues to bind the actual checked type and layout;
the label does not establish an ownership, region or transfer proof.

Checked edits reconstruct the complete candidate and reject an array literal
where a marker is required. A changed library marker declaration invalidates
its prior authenticated source input. Cold/warm unit builds preserve the
nominal argument in admitted headers, reject mismatched arguments and recheck
a changed marker application. `tools/core-facade-test.sh` exercises these
facts together with source-signature queries, shadow renames, body edits and
atomic refusal.

## One checked request

After a successful dry run, remove `--dry-run` and any `--plan-only` flag to
check and publish the same edit. Run the next check on the published source.

```sh
valvalia edit src/main.vva --source-dir . --library-dir library \
  --request changes.json --store-key /private/compiler.key --dry-run
valvalia edit src/main.vva --source-dir . --library-dir library \
  --request changes.json --store-key /private/compiler.key
```

```json
{
  "version": 1,
  "operations": [
    {"op": "replace-body", "id": "math::increment", "source": "{ value + 2 }"},
    {"op": "add-item", "id": "math", "before": "math::next",
     "source": "pub fn twice(value: i64) -> i64 { value * 2 }"}
  ]
}
```

All operations name the same original snapshot. They are planned together;
later operations do not look up a partially renamed or moved tree. Nonoverlapping
edits and independent insertions share one candidate. Distinct overlapping
writes refuse; insertions at the same boundary retain request order. Untouched
item bytes are copied exactly. Removing an item also removes its otherwise
empty indentation and trailing line break; detached comments remain text.

The optional request `snapshot` is the source-input digest printed as
`source=`, not the immutable query snapshot ID. Each operation can carry
`expect`, the exact item's text digest from its metadata. Stale bytes, ambiguous
scope, incomplete required references and overlapping writes produce
identity-addressed `E_EDIT_*` refusals.

The optional `require` field states contracts the edit must keep, for example
`"require": [{"predicate": "same-effect-summary", "id": "math::increment"}]`.
`same-signature` compares parameter and result type representation IDs.
`same-return-origins` compares the checked returned-view contract. Types that
such a contract names compare by representation ID, not by number, and
`same-effect-summary` compares reachable effects including ownership cleanup.
`contracts-unchanged` compares the ordered checked `requires` and `ensures`
graphs and ignores their diagnostic locations. Pair it with `same-signature`
to protect the full signature as well. Each predicate compares every checked
instance mapped to the selected declaration in the original and checked candidate.
Each prints one `require` row. `PROVEN` needs equal contracts for an identical,
nonempty instance set. `VIOLATED` names the first unequal instance. `UNKNOWN`
covers no checked instance, a changed instance set, origins across a changed
signature, and otherwise identical predicate graphs whose observed parameter or
result types changed. `VIOLATED` and `UNKNOWN` refuse with `E_EDIT_REQUIRE`
before publication and preserve source and writer state.
See [the require test](../tools/structure-require-test.sh).

### Preservation claims in JSON

In a version 1 request, add `"claims": {}` to keep the same claims as a
[written change](#a-written-change-and-its-claims). Omitting the field
leaves the request subject to its explicit `require` predicates and the usual
transaction checks. When both are present, `require` runs first. A waiver
cannot override a failed predicate.

For example, this request changes the graph of a precondition and explicitly
gives up graph identity for one function. The function must still serve its
old callers and keep its authority.

```json
{
  "version": 1,
  "claims": {"waive": [{"claim": "contracts", "id": "planner::effort_days"}]},
  "operations": [{
    "op": "replace-item",
    "id": "planner::effort_days",
    "source": "#[authority()]\n#[requires(capacity > 0usize)]\n#[requires(effort >= 1usize)]\n#[ensures(result >= 1usize)]\npub fn effort_days(effort: usize, capacity: usize) -> usize {\n    (effort - 1usize) / capacity + 1usize\n}"
  }]
}
```

Use `replace-body`, `replace-item`, `insert-statements`, `add-item` without
`projection`, or `remove-item`. Other operations and `--join-evidence-v1`
refuse in this mode. Each optional `waive` entry names a claim and selects
one altered function in the parent. Unknown claims, repeated waivers
(including aliases) and waivers for unaltered functions refuse.

Each text claim is followed by a line starting with `claim-json`, a space
and one JSON object. Read stdout on success and stderr on `E_EDIT_CLAIM`.
Version 1 includes `subject` (parent identity), `claim`, `before` and `after`
(checked instance IDs), `obligation` (`keeps`, `gives-up` or `advises`),
`verdict`, `detail` and a Boolean `blocks` for that claim alone. A caller row
includes `asks` and, when found, `lost-input` or `lost-promise` with slot values.
Check the command status for the transaction outcome. An earlier failure,
such as an invalid candidate, can prevent the comparison altogether.

### A written change and its claims

`--change FILE` takes the same operations as text. Source stands in braces as
it will stand in the file, so nothing is escaped, and the change says in
writing what it gives up.

```
change "widest line counts ties"
replace body report::longest {
    let mut best = 0usize;
    for line in &report.lines { if line.len() >= best { best = line.len(); } }
    best
}
```

The first line is `change "TITLE"`. The operations are `replace body ID {…}`
(the braces are the body), `replace item ID {…}`, `add to MODULE {…}`,
`add to MODULE before ID {…}`, `insert in ID after {…} {…}` and `remove ID`.
An identity is bare up to white space or quoted as the compiler prints it.
`//` comments may stand between operations. Each operation lowers to the
request operation of the same name and goes through the same transaction.
The end of a braced block is checked against the language's own tokens, so a
brace in a string, a character or a comment closes nothing.

Where `add-item` or `add to` wants a module, the path of the module's source
file names it too (`library/sequence.vva`). The path is the compiler's own
spelling of the file or ends it at a directory boundary, and must select one
loaded module. One `add-item` may hold several items.

**Written changes and JSON requests with `claims` keep the contracts,
authority and callers of every function whose text changes and which has a
body on both sides. The writers claim is advice and refuses nothing.**
Plain JSON requests and `--against` make no automatic claims.
A function that a `macro_rules!` invocation generates counts when its generated
body or signature differs; a derived function does not. A function is paired by its identity. A function declared
inside a block is not, because its identity counts the blocks above it: it is
paired by the item it stands in, its name and its place among the functions
of that name there, and only when the account below finds it in that place.
Otherwise its claims are `UNDECIDED` (`reason=inner-function-not-paired`).

Before any claim, the reply accounts for what the change touched:

```
account level=source-claim paired=2 not-matched=1 excluded=2
account "value@$block0::helper" not-matched reason=place-differs place="value@$block1::helper" rule="value@$block0::helper"
account "value@longest" paired="value@longest" place=same
account "value@planner::effort_days" paired="value@planner::effort_days" place=same
account "value@planner::spare" excluded reason=removed place=none
account "type@planner::Plan" excluded reason=no-claim kind=struct change=altered
```

Every function with a body that the change touched has one line, and so has
every function that the pairing sees altered. `paired` functions have their
four rows. `not-matched` functions have four `UNDECIDED` rows: which function
of the candidate to compare is not known with confidence. `excluded` items
carry no claim and the line says why: `removed`, `added`, `no-body` (a body on
one side only), `same-text` (the function of that identity has the same text
elsewhere) and `no-claim` (a struct, enum, alias, constant, trait heading or
function declaration that the change altered, added or removed, told by its
identity). A function that the change did not touch, and whose paired function
has the same text, has no line: its text is as it was, though what it calls
may have changed.

What a change touched does not come from the pairing. The files of both trees
are compared as text, by lines and then by words inside the lines that differ,
and a function is touched when that comparison did not keep its text whole.
`place` says where its name went: `same` when the name of the paired function
stands where its name stood, another identity when that function's name does,
`none` when the change replaced the name, `generated` for a function that a
macro generates, which has no text of its own. For a function paired by
identity, `place` is information. A function declared in a block is paired
only with `place=same`, or, when the change replaced its name, when its item
holds no other function of that name before or after. Otherwise it is not
matched: `reason=place-differs` when its name stands elsewhere,
`reason=no-place` when the name is gone and the item holds several, and
`reason=count-changed` when the item holds another number of functions of
that name. A text comparison is one reading of a change: it can refuse a
pairing, and pairs nothing itself. Past 16,777,216 line or word pairs in one changed run, the run
is compared by its ends alone, and fewer names are found again.

| claim | meaning, for every checked instance of the function |
| --- | --- |
| `contracts` | The ordered `requires` and `ensures` graphs are identical and observe the same slot types (`contracts-unchanged`). |
| `authority` | The candidate reaches no host operation that the parent did not reach, cleanup included, and the declared ceiling is identical. What a function reaches includes every closure, every erased value and every value of a type with a destructor that it, or a function it calls, constructs: what it can hand to someone else to run or to end. A call through an erased value or a callable may be a call of any function that the program puts behind one of that type. A lost operation is shown and allowed. |
| `callers` | The signature and return origins are the same, or the signature is the same as written, the contracts are identical, no clause observes a slot whose type changed and nothing is returned by reference (`signature=as-written`: a type it names changed under its name); the parent's `requires` imply the candidate's; the parent's `requires` and the candidate's `ensures` imply the parent's `ensures`. Every row says so: `asks=allowed-before=>allowed-now,promised-before=>promised-now`. `certificate --policy` asks the opposite about a precondition, whether every input allowed now was allowed before, so a stricter guard passes there and is refused here. |
| `writers` (advice) | For every local name, at least as many of its writes may feed what the function hands on as in the parent, in its own body and in the body of each closure it makes. |

A *writer* of a named local is an instruction that assigns it whole, assigns a
part of it, or may change its own storage through a mutable borrow (a call
that is passed `&mut total`, `values.push(x)`). A reference, a host handle and
a callable hold nothing themselves, so writing through one is a write of the
local it was borrowed from, if that local is in this body. A struct that
keeps one of them beside fields of its own is a local like any other. One
instruction is one write of a name, however many locals of that name it may
write. A write through a borrow taken straight from a local that holds no
reference, handle, callable or shared pointer, and made for that one use
(`bump(&mut n)`), is a write of that local alone, as is an assignment to a
part of it and the end of its value. The body of a
closure has the locals it captured, under their names: `n = n + d` in a
closure that captured `n` is a write of `n` in that body. Two captures share
storage in that body when they do in the body that makes the closure: a
captured reference to a captured local writes that local. Being captured by
one closure does not make two locals share storage. A plain parameter
of a function arrives written and has no writer; a parameter that a pattern
takes apart, and every parameter of a closure, is bound by an instruction and
has one. A writer *feeds*
when something the function hands on may be computed from it over some path,
the path that skips a loop included. The function hands on the value it
returns, what its parameters reach when a holder can change that (a mutable
reference, a `Cell`, a `RefCell`, a host handle, a callable), what the locals
it captured hold when it is the body of a closure, and every argument of a
call that is passed a host handle, or an erased value or callable, which may
hold one. What was written through a parameter stays
handed on when the parameter itself is assigned anew. Only data counts: a
value that only decides a branch does not feed.

An assignment to a whole local replaces what it was computed from. A write to
a part, or through a reference, adds and replaces nothing, and reaches every
local that may share the storage, so a read through any of them may be
computed from it: locals are grouped when one is borrowed from
the other, a value that a holder can write through moves between them, or one
call is passed both in arguments that can be written through, without regard
to the order of instructions. A call is taken to write everything it is passed
through each argument that can be written through, and to keep any such
argument in any other. Dropping a value is such a call, passed that value,
when its type or a part it owns has a destructor or is an erased value.
A struct, tuple, array or vector is one local: `p.a` is computed from every
write of `p`. The closures of the two bodies are paired in the order they are
made; a different number of them is `UNDECIDED` (`reason=closures-changed`).

Each prints one row, in the order above. A kept claim reads `keeps=`, the
advice reads `advises=`:

```
claim "value@planner::effort_days" keeps=callers verdict=REFUTED level=checked-ir asks=allowed-before=>allowed-now,promised-before=>promised-now instance="ir:planner::effort_days" changed=requires lost-input="effort=1 capacity=1"
claim "value@longest" advises=writers verdict=REFUTED level=checked-ir instance="ir:longest" lost-update="best" parent-writers=9:1,11:32 candidate-writers=9:1 new-binding-never-read=11:9
```

`PROVEN` needs every checked instance of the program SOURCE selects; a
library function that SOURCE never calls is compared with every library body
(see the promotion rule below). `REFUTED` carries evidence: the kind
of contract that differs, the gained operations, slot values on which the
parent's `requires` hold and the candidate's do not (`lost-input`), values with
a result that the candidate's `ensures` allow and the parent's forbid
(`lost-promise`), or a name with its feeding writes on both sides
(`lost-update`). Writes are `line:column` of the checked instruction; a `let`
carries the place of its statement. `new-binding-never-read` is a write of
that name to a local that no instruction reads. `UNDECIDED` covers no checked
instance (a generic function that nothing instantiates), a changed instance set, a changed
signature, an implication with neither proof nor refuting values, an inner
function that cannot be paired, and a changed number of closures.

A kept claim that is anything but `PROVEN` refuses with `E_EDIT_CLAIM` before
publication and keeps source and writer state. For a written change, the
refusal prints the line that gives the claim up.

```
changes callers of value@planner::effort_days
```

Written in the change, that line gives up one claim for one function. The
claim is still decided and its row reads `gives-up=callers`. A line that names
a function the change does not alter refuses with `E_EDIT_CHANGE`.

The `writers` row refuses nothing and asks for no line. When it is `REFUTED`
or `UNDECIDED` the change is published like any other, the row stands in the
reply with its evidence, and one line after the rows counts such rows:

```
advice claim=writers not-proven=1 refuses=nothing
```

It is advice because the analysis behind it is not sound. Every attack made
on it found changes that take a feeding write away and read `PROVEN`, and it
calls a renamed local or two writes merged into one a lost update. A refusal
would promise more than that holds. `writers` becomes a kept claim when a
generated attack runs in the gate and finds no such change. Until then a
`REFUTED` row names writes worth reading, and a `PROVEN` row proves nothing.
`changes writers of ID` is still accepted, and the row then reads
`gives-up=writers`; nothing needs that line.

The claims compare two programs that the checker already admitted whole, and
admit nothing themselves. Local names and the map from instance to item are the
producer's. `callers` is about declared contracts, which stay runtime guards:
it does not say that the lost input is reachable or that results are equal.
`writers` counts writes and compares no values. It does not tell the fields of
one local apart, takes every call to write through whatever it could, and
follows nothing into a callee, so a write may count as feeding when it does
not. Only the number of writes of a name is compared: a change that takes one
write away and adds another of the same name keeps the count, and the claim.
A closure that captured a reference and not the local behind it writes no
name in its own body; calling it is a write in the body that makes it. A
parameter of a closure that refers to a local the closure also captured is a
name of its own there: a write through it is no write of that local.
A rewrite that merges two writes into one, or renames a local, is `REFUTED`
though nothing is lost. See [the change test](../tools/structure-change-test.sh).

`valvalia compare CANDIDATE --against PARENT --claims` prints the same account and rows for
two source trees, and the lines a written change between them would need: none
for `writers`. It refuses nothing.

The basic operations are `replace-body`, `replace-item`, `replace-call`,
`insert-statements`, `add-item`, `remove-item`, `rename` and `move`. Replacement source must parse as exactly
one body, one item or one expression as the operation requires, and is elaborated
in its real surrounding scope, including
visibility, generics and imports. `add-item` names a module, by identity or by
the path of its source file, and takes one or more items; `before` is an
optional existing child identity. The basic move planner only changes position
within the same module. Refactor planners extend these forms; their supported
cases, evaluation order and explicit decision sites are in
[refactors](structure-refactors.md).

Use `insert-statements` to add statements inside an authored function without
copying its body into the request.

```json
{"op":"insert-statements","id":"math::increment","after":"let next = value + 1;",
 "source":"let next = next + 1;"}
```

`after` is the exact text of a single semicolon-terminated let or expression
statement. The compiler reparses the authenticated function body and requires
one matching statement, including in ordinary nested blocks. An absent,
ambiguous, disabled or generated anchor refuses. A statement inside a block-local
item belongs to that item. `source` is a nonempty sequence ending in a semicolon
and containing no inner attributes. The complete candidate goes through ordinary
expansion, elaboration and independent IR checking before publication.

An `add-item` operation can also supply the complete source of one new external
module in a `projection`:

```json
{
  "version": 1,
  "operations": [
    {"op": "add-item", "id": "crate", "source": "pub mod added;",
     "projection": {"path": "src/added.vva",
                    "source": "pub fn value() -> i64 { 42 }"}}
  ]
}
```

Here the entry is `src/main.vva` and `--source-dir` selects the project root.
The path is normalized, relative to that root, and must be the loader's actual
`added.vva` or `added/mod.vva` candidate. The selected semantic parent and
physical parent directory must already exist. An empty module source is valid;
absence is distinct from an existing empty file. The declaration must contain
exactly one enabled external module. Creating directories, deleting source
files, adding a new parent module in the same request and spanning separately
checked roots remain explicit gaps.

The frontend records each successfully loaded module's identity, selected file
and alternate candidate. Inline modules use their nearest loaded ancestor.
Insertion into an empty external module uses that provenance rather than a
child-item guess. Both candidates become captured negative dependencies before
checking; the candidate must load the proposed file under the intended identity
and parent. An occupied alternate or a later change to either captured candidate
refuses. Creating an explicit library module promotes the transaction to full
library validation just as changing an existing library body does.

Renames and moves rewrite exact resolved declaration/use spans in the selected
namespace, leaving an opposite-namespace sibling intact. Import aliases retain
their local spelling. A single import spelling that binds both namespaces
refuses a one-namespace rewrite with `E_EDIT_REFERENCES`; the planner does not
infer a split. These operations must also preserve the checked-meaning digest.
In a mixed request, the rename/move subset is separately elaborated and checked for that postcondition before the complete candidate is
accepted. This conservative condition can reject a request whose relocations
would only become valid after other operations; split or restate it explicitly.
Moves require the full reference catalog, including outgoing references in the
relocated item; declaration-only capture cannot establish that proof.

A transaction that touches an explicit library file promotes validation to all
library definitions, including bodies the selected program never calls. The
candidate is admitted with every library body, in a pass of its own, and the
two programs are compared as SOURCE demands them: the report then ends
`library-validation=all library-comparison=demanded`, and its identities,
authority rows and claims speak of the instances SOURCE uses. The original is
not elaborated a second time, so an unused library body that was already
invalid is refused as part of the candidate (`E_EDIT_CHECK`).

Where the comparison must reach what SOURCE never calls, the original, the
rename/move subset, the candidate and any replay target all use every library
body, and the report states `library-validation=all` alone. That is the case
for a rename or move, `--against`, `--evidence`, a `require` entry, an
operation on a function with a body and no checked instance in the original,
and an edit with claims whose altered function lacks the same nonempty set
of checked instances on both sides. Either way the writer lock, the parsed
request and the pinned source read sets are retained, and a changed file is
read only through the names the original pinned. A program transaction states
`library-validation=demanded`. The whole-library pass adds checking cost until
definition-level validation is available.

The plan names changed identities/files and sites, authority gained/lost per
entry, original/candidate checked meaning, fresh/reused instance counts and
frontend resumption. Dry run performs candidate elaboration and checking, but
does not publish source. Body/item replacement may intentionally change
behavior; successful type/ownership checking is not a claim of behavioral
equivalence.

In the plan's `program level=checked-ir` row, `fresh-checked` and
`proof-reused` count candidate function bodies and sum to `checked-instances`.
Even with `--no-store`, the checker can reuse a body it admitted in the
original program during this edit attempt. It validates the candidate's
structure first. Any change in the shared tables or function signatures
requires a full check. Otherwise each complete IR function must match
exactly to reuse its proof. The checker still verifies purity, recomputes
mutation summaries and checks invariants across the program.
The counts exclude the original check, any separate library validation
or preservation replay, and the fresh check that `--roundtrip` runs to
verify the verdict. `frontend-resumed` reports a separate stage.

After the `changed=` lines, `edit --dry-run` reports each added or changed
item's recorded direct reference targets in the candidate. Removed items have no
candidate row. For example, adding `extra` with the body `{ a::norm(5) }` yields

```text
"value@extra" level=source-claim changed=added
"value@extra" level=source-claim reference-coverage=complete targets=["type@a","value@a::norm"]
```

Rows and their JSON arrays of distinct identities are sorted by identity.
Targets include qualifications and local bindings. Aliases name their resolved
target. Generated references stay with the recorded owner, which can be a
macro expansion. A generic method call can identify the trait member even
when different instances run different implementations.

`complete` means the catalog recorded references for this owner and all its
recorded direct sites have targets. An unresolved site or a lexical type
parameter without a recorded binder target makes the owner
`partial-unavailable`. For example, `fn id<T>(x: T) -> T { x }` lists the
binding for `x` and leaves the references to `T` unknown. Unresolved spellings
add no target. Neither label proves absence of dependencies. The rows exclude
descendant owners, transitive effects and implicit or builtin selections with
no source target. Unchanged callers can bind differently, and a replacement
can keep `value@a::norm` while changing its result.

Use `edit --dry-run --plan-only` when the file plan suffices. This omits the
target rows and lets candidate checking use the smaller declaration catalog
unless a macro capture rename needs full reference replay. Both modes check
the complete candidate and retain the file digests, requirements, checked IR
identities and transaction report. Reuse counts can differ. The flag requires
`edit --dry-run`.

### Join evidence

`edit SOURCE --source-dir ROOT --request FILE --dry-run --join-evidence-v1`
writes one binary envelope to stdout after the normal independent checks,
rename proofs, requirements, preparation and input freshness checks. It
requires full catalogs on both sides and excludes `--plan-only`, desired
source replay, external libraries, macro providers and file projections.
See the [history consumer](../examples/history/join.md#binding-guard) for the
narrower admission policy. The evidence is a live compiler projection.
It grants no checker, cache or emission authority.

All lengths, counts and offsets are unsigned 64-bit little endian. Strings
are length-prefixed UTF-8. Digests are 32 raw SHA-256 bytes except checked
meaning, which uses 64 lowercase hex digits. The order is fixed.

* Magic `VVAJOIN1`, raw request digest, relative source selector, four
  boolean bytes for debug assertions, doctest, doc and no-library.
* Two snapshots in before/after order. Each begins with the digest of the
  following input block, a counted sorted list of relative paths and file
  hashes followed by an embedded input digest. Checked meaning follows.
  Counted declarations are sorted by canonical key. Each carries key, kind
  byte (1 function, 2 module, 3 parameter), parent, relative file, start
  and exclusive end, exact text, canonical type and signature digests,
  a completeness byte and a counted list of sites. Each site carries
  relative start and exclusive end, kind byte (1 value, 2 qualification,
  3 local value) and target key into this declaration table. Partial rows
  retain recognized sites for diagnostics.
* Counted operations in request order with kind, resolved identity and
  selected JSON digest. Counted patches in original file and span order
  with path, start, exclusive end, replacement length and digest.
* SHA-256 over all preceding bytes, then EOF.

Recorded signature dependents are conservative source relations, not yet a
complete per-definition interface reuse boundary. Scale costs and the first
resource refusal are in [the ladder](../bench/scale.md).

### Replacing one authored call

`replace-call` selects the existing `call-site` identity returned by a function's
outline, including its token-normalized body epoch and call ordinal. It replaces
that one authored call or method-call expression. It does not require the agent
to reproduce the enclosing function, and two identically spelled calls retain
distinct addresses.

```json
{"version":1,"operations":[
  {"op":"replace-call","id":"value@main::body:BODY_DIGEST::call:0",
   "source":"value + 2","expect":"CALL_ITEM_TEXT_DIGEST"}
]}
```

The optional `expect` is the selected call's `item-sha256` from `meta`, with the
same meaning as other operations. The request's optional `snapshot` still pins
the complete original input digest. A token-changing body edit invalidates its
old call IDs; a trivia-only edit retains them, but exact-text expectations remain
exact. All operations in a request address the original catalog, so two disjoint
calls can change together. Nested overlapping selections refuse before publication.

Replacement source must be one value expression. The raw source is parsed with
the existing expression grammar to the end of input, with no recovered errors,
before adding projection delimiters. Block-, `if`- and `match`-led arithmetic,
block casts and explicitly written tuples retain their value-expression meaning;
a bare comma list cannot acquire tuple syntax from the projection.
The projected bytes are an opening parenthesis, newline, supplied source, newline
and closing parenthesis. Parentheses preserve expression precedence and the
newlines isolate trailing line comments. Shape validation retains macro
invocations; the complete candidate expands and independently checks them in the
actual source scope. Replacement may intentionally change behavior and authority;
the ordinary plan reports both. It does not claim equivalence to the old program.

The current catalog must prove an authored call within an authored function body.
Generated macro/derive anchors remain uneditable. Some grouped callees or
receivers have an incomplete recorded written span, such as `helper)(x)` from
`(helper)(x)`; these refuse with `E_EDIT_CALL_SITE` rather than guessing surrounding
bytes. Replace the authored owning body in that case. This slice changes neither
parser span provenance nor snapshot identities.

Call IDs require full catalog capture. Checking still covers the whole original
and candidate program, with existing authenticated instance reuse and explicit
library promotion. The existing source validation, writer, intent, recovery and
precommit refusal rules apply unchanged. [Focused controls](../tools/structure-call-test.sh)
prove exact source bytes, checked-meaning agreement with an independent desired
tree, both execution engines and multi-file refusal atomicity.

## Replaying a checked target

`edit SOURCE --source-dir ROOT --against DESIRED_SOURCE` derives one request
from two independently checked source catalogs. `--against-source-dir` selects
the target's source Directory independently of the editable `--source-dir`;
its `--against` entry is resolved beneath that grant. `--against-library-dir`
selects the target's library; `--dry-run` prints the same plan without publication.
The source option requires `--against`; an unavailable explicit Directory refuses
without falling back to the working directory. Use explicit source/library roots
for both trees and keep the private key outside every one of those grants.
Without the option, the existing entry-based source selection still applies:
a relative desired entry uses the current directory, an absolute entry uses `/`.
Different include-path spellings can still make the conservative file pairing
refuse; the option does not infer aliases or broaden the correspondence rule.
A request file and `--against` are mutually exclusive. Existing declarations are
paired by stable source identity and source files by an unambiguous bijection.
Include-only inputs inherit the longest directory correspondence proved by
those item pairs; ambiguous mappings refuse.

The planner chooses body/item replacement, addition or removal. It preserves
untouched source bytes. A scoped replay can introduce a separately selected new
external-module declaration beneath an existing loaded parent, supplying its
complete body as the same explicit projection form. Empty existing modules are
paired from loader provenance. Other new files, changed imports or unsupported
module framing, existing declaration reordering, splits/joins and changed
include-only data still refuse. A new physical directory or new semantic parent
is not inferred. Repeated reads of one path must contain identical bytes.
Unchanged binary data is compared as bytes, never tokenized as source.

Before publication the candidate's checked-meaning digest must equal the
desired program's digest. The report prints both and `verified=true`; both
input read sets are validated again. This proves equality under the same
current checker and selected libraries. It does not claim to reproduce the
output of a historical compiler producer. The history harness freezes its
revision population and compiler bytes, records compatibility environments
and refusals, and applies explicit external memory/time limits.

In the retained pre-call-edit adoption cohort, checked operations produced all
1,012 changed language lines and 12,197 of 18,060 compiler lines (67.536%),
excluding Programs imports. The original 3,199 handwritten checking-unit
implementation lines received no operation credit. The combined production
replay checked 13,824 fresh instances across 11 operations and reproduced the
desired checked-meaning digest `f01ae908…c739e`.

## Publication and recovery

Apply/recovery requires a private 32-byte authentication key outside every
source/library read grant. The same private-key source-digest exclusion used
for child images applies during elaboration. Embedded library text can be
queried, but editing it requires an explicit editable `--library-dir`.
The loader records embedded origin before assigning diagnostic paths. A physical
`include_bytes!` input with the same displayed path cannot turn embedded code
into editable source, even when its length and all later spans match.

One writer holds `.valvalia-edit.lock`. Preparation retains the project root
and each existing output parent as Directory capabilities. A changed slot is the
parent's observed device/inode pair plus its basename; two path spellings of the
same slot refuse before any intent. Equal basenames in distinct parents are valid.
These identities describe held kernel objects, not semantic or image identities.

The compiler validates original and newly discovered candidate dependencies
against those retained parents. A differently spelled input alias of a changed
slot refuses, including a previously absent library probe. Exact physical input
spelling is required for the byte overlay; normalization does not manufacture
that correspondence. Final input leaves are opened with `open_regular`, so a
symlink, FIFO, socket or directory cannot substitute for a regular source input.
`edit`, `compare` and `certificate` also read every input this way from the
start: the SOURCE or raw IR, `--against`, modules and `--library-dir` files on
both sides, and for `certificate --unit-builds` or `--units` each unit's
source, modules and library files, including the reads that revalidate a warmed
receipt and the final source check, resolve their directories beneath the held
root and open the leaf with `open_regular`, before any data is read. A suffix-shaped directory, a
final symlink or a FIFO is refused instead of followed or blocked on.
Ordinary build/query source loading is unchanged by this rule.
Expected-present reads are bounded by the captured length and require exact EOF.

Source inputs cannot occupy a changed leaf `NAME`'s staging basename
`.NAME.valvalia-next`, or the root `.valvalia-edit.lock`,
`.valvalia-edit.pending`, `.valvalia-edit.generation`,
`..valvalia-edit.pending.valvalia-next` and
`..valvalia-edit.generation.valvalia-next` slots.
`E_EDIT_RESERVED_INPUT` identifies that refusal; differently spelled aliases of
changed source slots use `E_EDIT_PARENT_ALIAS`. Checks use parent identity as
well as basename, including inputs discovered only while checking the candidate.

The authenticated version-two intent encodes old state as explicit `null`
(absent) or text (present, including empty text); missing or malformed old state
refuses. Version-one intents are unsupported and have no migration path.
Recovery authenticates the fixed envelope before allocating or decoding its
payload. It then validates every affected leaf as absent, exact old bytes or
exact new bytes, as applicable, before writing any projected source. Only
`ENOENT` beneath an already-held existing parent establishes creation absence.

After checking all source and dependency preconditions, the writer syncs the
authenticated `.valvalia-edit.pending` intent. That durable intent is the
commit point. Source staging starts only after it. Each output uses a private
same-parent temporary and file fsync; the generation stamp is published and
synced before the first source leaf. Replacements use atomic rename. Creations
use `rename_new`, which refuses an occupied destination without overwriting it
and has no fallback when the host lacks the atomic operation. Each affected
parent is synced. Once all new files are durable, stages and intent are removed
and the root is synced.

Pending/generation reads open existing regular leaves without creating them or
opening special leaves for data. Recovery without an intent cleans only the two
known root metadata staging names; it does not delete arbitrary per-source
stages. The generation stamp is a reader fence, not an authentication proof.
Participating compiler reads reject a pending transaction and bracket compilation
with the relevant generation stamps; stored-image publication uses that fence too.

```sh
valvalia edit src/main.vva --source-dir . --recover \
  --store-key /private/compiler.key
```

After a killed writer, authenticated recovery finishes the committed new
projection; before a durable intent, the old projection remains. An error after
that commit point requires recovery and does not promise rollback. Multiple
filesystem renames are not a simultaneous OS transaction. Uncoordinated readers,
including Git, can observe an intermediate mixture until recovery completes.
Participating compiler reads reject that state. Use a consistent project scope
for writers/readers; the compiler fences the selected project root, entry-file
parent and explicit library root, not arbitrary independently managed nested
projects. Precommit refusals do not publish candidate source; reserved
lock/recovery metadata is outside the tracked projection. A dry run uses the same
planning, candidate-checking and physical-precondition path without a
source-transaction lock or publication; configured store caching may still write
its disposable cache. Apply additionally requires a signing key, excludes it from
source inputs and performs authenticated recovery. A key-free dry run refuses
pending state instead of recovering it.

The protocol assumes cooperating writers keep the parent namespace stable.
Retained handles keep writes on the acquired directory objects; they do not
authenticate the continued pathname-to-parent mapping. Recovery after a crash
reacquires those parents. Arbitrary parent renames or changes by nonparticipating
processes are outside this contract. No global filesystem snapshot or stronger
multi-directory atomicity is claimed.

## Comparing checked meaning

`compare SOURCE --against OTHER_SOURCE` checks both source trees.
`--against-source-dir` selects the other source Directory with the same rules
as replay; `--against-library-dir` selects the other library closure. Default output is
two summary lines, at most 27 fact lines, and one continuation/detail line.
`--id ID` selects detail; a larger explicit `--limit` can request more facts.
The bounded summary samples authority, source declarations, representation and
instances in deterministic rounds. Generated IR names follow named facts
within their category. The final line counts every category, including omitted
facts; presentation order never changes an identity or proof. Authority facts
state the gained/lost effects and declared capability slots explicitly, plus entry
presence on both sides. Both host-grantable entries and the authenticated child
transfer profile participate; Channel, File and ReadFile parameters do not vanish
from comparison merely because the host CLI cannot create those grants.

Source signature/body/text changes are labelled claims. Absolute checkout paths
are excluded from that summary. Text equality compares exact bytes under the
same unambiguous loaded-file correspondence used by replay; transaction snapshot
digests still bind paths for stale-input protection. Checked facts
compare entry authority, physical layout, nominal type representation,
destructor binding and each monomorphic instance body. Whole-program identities
and the explicit verdict `text differs, checked IR identical` are separate
from diagnostic-metadata equality.

The checked-meaning projection erases diagnostic paths, positions and labels.
It retains operation order, literal/trap bytes, type/ownership contracts,
control flow, calls and destructors. It is an equality proof, not a general
equivalence solver. Whole-program arena ordering remains conservative: some
equivalent moves can report different checked IR. Admission and stored proof
reuse continue to use their exact domains; a review digest alone never admits
an untrusted program.

Type/layout queries expose `representation-id` in domain
`valvalia-ir-type-identity-linux-x86_64-1`. It binds canonical nominal names,
field/variant order and types, copy rules, actual target layout and cleanup
requirements. Cyclic type components are encoded once; dependency digests make
unrelated arena renumbering irrelevant. Equality is a representation contract,
not a wire codec, transfer permission or identity of a destructor's implementation.
Programs must choose and check the separate message/transfer contract.

Instance digests normalize local type IDs through type-component fingerprints
and call IDs through displayed instance identities. They compare the admitted
body itself; called-body changes appear at the called instance. Review reports
are not an assertion that arbitrary source-to-instance associations were checked.

## Closed test reuse

Fresh `authority` and `build-entries` reports include a diagnostic-preserving
checked closure digest: entry, reachable calls, referenced type graphs and owned
destructors under canonical local numbering. Unrelated declarations cannot
renumber that closure. Conservative extra references can cause misses.

The closed gate requires this digest in addition to the same exact sealed ELF,
stable runner, authority report, gate script, selected entry, case count and
fixed argument/input/output contract. The authenticated record includes all of
them. A source-body change outside the closure can reuse a freshly checked,
identical closed image. A changed compiler still checks fresh IR; no compiler
admission verdict crosses producer generations. Runtime or emitted-byte changes
still invalidate the execution proof even if the checked closure is unchanged.

### Inspecting function specifications

`query SOURCE --kind contracts --id FUNCTION` exposes checked function
preconditions and postconditions on declaration and checked-instance identities.
Facts distinguish `fragment=checked`, `enforcement=runtime` and
`truth=not-statically-proven`. Each ordered clause prints a linear graph:
`argN` names an entry parameter, `result` the normal return value, and
`nN` an earlier scalar node. Shared nodes are printed once. Existing bounded
query chunks and authenticated snapshots apply.

For a concrete implementation method, an existing `result >= Nusize` or
`result <= Nusize` clause can report `truth=statically-proven` and a `contract-proof` fact
with `rule=constant-return-lower-bound scope=checked-instance bound=N
minimum=M enforcement=runtime` or the corresponding `constant-return-upper-bound`
and `maximum=M` fields. The summary uses `truth=see-clauses` when a
proof exists. This fact addresses the checked instance, even when selected
through its concrete source declaration; the source association remains a
producer claim. It is not projected to a trait declaration, dynamic slot or
other implementation. The checker derives the minimum or maximum from the body, not
from the declared predicate. Unknown and failing bounds remain
`truth=not-statically-proven`; neither is a claim that the predicate is false.
The runtime guard stays present in both engines. Historical queries retain
the authenticated producer's facts, not a current proof.

For a concrete free `i64 -> i64` function, a checked body can prove an
existing `result >= N` or `result <= N` clause. The
`guard-refined-signed-result-range` rule follows acyclic structured edges,
refines the entry input on signed comparison edges and joins numeric values
under their respective incoming bounds. Each proof row identifies a
zero-based checked IR `return-site` and gives the requested `bound` and the
established `minimum` or `maximum` across all normal returns. Runtime
enforcement stays in place.

A caller's contracts query can also include a `contract-proof` row for an
existing callee requires clause, with `scope=checked-call-site`, the caller
instance as identity, a zero-based original IR instruction ordinal `site`,
the concrete `callee` instance, `clause`, `parameter` and `bound`. Literal and
proved-result evidence also names `producer-site`. The rules
`constant-argument-lower-bound` and `proved-result-lower-bound` use `minimum`.
Their `upper-bound` counterparts use `maximum`. Proved-result evidence also
names `evidence-callee` and `evidence-clause`. Its endpoint is the independently proved declared
ensures bound, not merely a runtime assertion. These rows are not attached
to the callee as a general precondition proof; its clause remains
`truth=not-statically-proven`. Both guards remain runtime-enforced.

Source `inline-function` refuses a function with specification clauses because
that refactor does not yet preserve entry snapshots and implicit boundary guards.
Use `{"predicate":"contracts-unchanged","id":"FUNCTION"}` in an edit request's
`require` array to preserve the checked graphs of a selected declaration.

### Checked change certificates

`certificate CANDIDATE --against PARENT` independently admits both complete
inputs and emits a review of their checked local instance bodies. Source
inputs use the same separate source/library selectors as `compare`; absolute
`.vvair` inputs are accepted as well and are independently rechecked. Neither
source-catalog associations nor a supplied assertion of validity can supply a
certificate. No source is published.
For compiler review, `tools/review-commit.sh PARENT [COMPILER [ROW_LIMIT]]`
compares committed HEAD against the selected Git revision using complete
tracked compiler and library trees, not the working tree. The same compiler
checks both revisions. The human output defaults to 27 change rows; a
nonzero exit refuses the review if either input cannot be checked.

The `checked-ir` rows use the existing compare body/type/layout/witness
projection with a review-only correspondence over admitted IR. Generic
arguments (including family-bound arguments) resolve to canonical nominal
or structural type names; generated builtin and callable instances use
these same keys. A closure type identifies its uniquely checked constructing
instance and declaration-relative site, not its root-wide declaration or
type-arena ordinal. Its wrappers retain their distinct callable roles.
Non-free declarations carry the resolved definition path, including trait
or implementation owner, at the common instance origin boundary. Family
substitution keys carry the resolved owner as well. The review projection
resolves concrete type arguments and ignores exact source owner ordinals.
For admitted raw labels without that evidence, ambiguous groups retain
exact owner discriminators on both sides. Unresolved canonical collisions,
invalid type references, cyclic keys and ambiguous construction sites refuse.
These are checked-label correspondence keys, not proof of authored visibility.
If instance keys differ but the whole checked meaning projection is equal,
`correspondence=equal-whole-projection` pairs instances by proved ordinal
correspondence. Otherwise distinct canonical keys are added/removed.
Diagnostic locations and local labels are excluded from instance equality.
Exact checked IR identities still bind exact input bytes; review names do not
grant admission or change the unit linker binding grammar. The human form lists nonzero change categories and source-level
type arguments; metadata follows the rows. JSON retains all counts and
the full canonical keys.

Separate rows compare conservative host-operation sets and entry/child grant
profiles, declared function/callable/dyn/cleanup ceilings, ordered requires and
ensures graphs (counts and SHA-256), checked positional signature contracts,
type representations, layouts and destructor bindings. The unchanged count is
an equality claim about the local instance projection, not its transitive
behavior: a called body and authority/representation changes are listed
separately. It is not a behavioral equivalence solver or an admission token.

#### Change notes

```sh
target/valvalia certificate new.vva --against old.vva --format note
target/valvalia certificate new.vva --against old.vva --format note-json --limit 10000
tools/review-commit.sh --note PARENT CANDIDATE
```

The Git command defaults to HEAD as candidate and accepts a compiler and
row limit after the candidate. For source or IR inputs both formats use
the whole-program certificate above. The note counts changed authority and ceiling rows,
promises (requires, ensures and signatures) and definitions (instances,
layouts, type identities and destructor bindings). Authority rows show
conservative operation names and positional entry or child grants before
and after. A callable, dyn slot or cleanup ceiling bounds operations.
It says nothing about arguments such as which bytes get written.

The header counts only rows the human form shows. An `operations` row
lists added and removed authority call sites per changed instance: each
call to an authority intrinsic, or to a function whose summary holds one,
names the callee and quotes immutable text arguments (`_` for any other
argument). Compare the number of occurrences of each description within
each instance. Moving a call keeps its count. Adding a second identical
open adds one site even if the authority row stays the same. The header's
`call-sites` totals additions plus removals. These are static instructions.
A path built at run time shows as `_`, and the authority row stays the bound.

The `Rows` line counts direct and layout-ripple rows and the rows folded
out of the human form: changed test functions, `std::` instances and
added or removed types. An added or removed test keeps its row
(`added "name" ... origin=test`), since its name can be the only trace
of new behaviour. Authority, ceiling, contract and unit-interface
rows never fold. An instance row tagged `edit=layout-ripple` changed but
has an equal projection when types are compared by nominal identity, so
only a changed type reached it. JSON keeps every fact and adds `origin`
(`local`, `test` or `std`) and `edit` (`direct` or `layout-ripple`) per
instance change, plus `operation_sites`.

Each candidate instance belongs to one class, in this order.

- **Affected** includes added and changed instances, users of changed
  representations and every caller that can reach a change in either
  checked graph. The parent graph retains paths to removed definitions.
  A local switching between same-shaped nominal types counts as a change
  of dependency even if its body digest matches.
- **Unknown** includes remaining instances that can reach an indirect
  `Invoke` (the caller can supply its descriptor) or a dyn interface with
  no checked witnesses. Admission or canonical correspondence failure
  refuses the entire note, so no instance earns an unaffected claim.
- **Unaffected** proves equal local projections and no path to a change or
  unresolved target under this traversal. It makes no claim about equal
  execution results, termination, resource use, host state, or inputs
  supplied by other callers.

The traversal includes all instructions, even dead branches, direct calls
(including specialized traits), callable bindings, all local and result
types and their nested types, including referents. Each type reaches its
custom destructor. Each dyn interface reaches every checked witness method
and payload, including structural cleanup. This deliberately overcounts.
Checked IR has no mutable global definitions. Shared cells, loans, process
channels and host resources can transport different values across calls.
The note tracks code dependencies and leaves this data flow open.

The human form shares `--limit` (default 27) between change rows and
affected names. JSON adds `impact` with `affected`, `unknown` and
`unaffected` lists of canonical instance keys. Each list has its own
limit, count and omitted count. Check all omissions before using the full
partition. The optional `--units` and `--against-units` selectors and
`--refactor` require the ordinary formats.
Run [the controls](../tools/change-note-test.sh) with the built compiler.
The [history regression](../tests/change-rules/history/README.md) checks
both roots of a multi-module repair and uses ordinary tests to distinguish
a verifier returning the wrong tip from one asking for extra authority.
[Historical replay](../bench/change-note-replay.py) measures one pair
before choosing all pairs or an even sample above six estimated serial hours.

#### Certificate replay

```sh
target/valvalia run old.vva --engine interpreter --record run.trace
target/valvalia certificate new.vva --against old.vva --replay run.trace --format note-json
```

Record with the entry and grants needed by the program. The certificate
requires a [trace](language.md#interpreter-capability-traces) from the exact
checked parent. It takes the entry from the trace and replays the parent
through finish and end of input without live grants. This works for whole
Linux programs, including checked IR. An explicit `--entry` must agree.
The command emits the certificate and suppresses program output.

The JSON `replay` object names the trace by its SHA-256 footer and reports
three sets of canonical parent instances. `executed` contains functions
entered on the parent, including indirect calls and implicit cleanup.
`changed` contains modified and removed instance rows, including layout
ripples. `intersection` contains instances in both. `--limit` bounds each
displayed list. The decision uses the complete sets.

- `preserved` predicts agreement from an empty intersection and skips
  candidate execution. The selected entry must still correspond and its
  grant manifest must match. Located failures, changes that can redirect
  cleanup and explicit reply requests require candidate replay.
- `matched` means the candidate consumed the same trace to completion.
- `refused` reports the first divergence in `problem` and exits 1. A bad
  trace or wrong parent fails before the certificate is issued.
- `requested` means the candidate consumed the trace with one required
  successful stdout write changed exactly as specified. Supply the following
  JSON shape with `--request FILE` alongside `--replay`. Use the literal
  expected UTF-8 strings including newlines. The report binds the request
  file by SHA-256. The trace and request each obey `--input-bytes`.

```json
{"version":1,"entry":"main","call":1,"method":"write_stdout","before":"old\n","after":"new\n"}
```

Call zero is the entry. The ordinal, method and both strings must match.
All responses, later calls, finish and end of input remain mandatory.
Replay refusal applies independently of `--policy`. The
[history gate](../tests/change-rules/history/README.md#interpreter-trace-checks)
tests the prediction against direct replay. The prediction has no general
proof. The result covers one interpreter interaction under recorded
responses. It makes no claim about other inputs, native execution, schedules
or live state transfer.

#### Unit certificates

Optionally select both `--units MANIFEST --against-units MANIFEST` and the
existing `--store`/`--store-key` options. Each manifest is independently
checked through the ordinary unit admission and authenticated current-producer
reuse path, including its final input sweep. `checked-unit-interface` rows
compare a location-independent review identity derived from those admitted
interfaces, not inferred public signatures from the whole-program input. It
erases diagnostic paths and coordinates and normalizes imported bindings using
the previously admitted dependencies' review identities. Exact interface
identities, store authentication and linker admission remain unchanged.
The public review surface includes the checked shape of private concrete
linkage needed by retained generic templates, not its source spelling.
Review-only producer evidence classifies private nongeneric free declarations
using resolved visibility and their exact lowered bindings. The selected entry
and nonprivate names retain their spelling. Private opaque bindings that are
only implementation details of concrete bodies are omitted from the review
header; those checked bodies are compared separately. Retained template
references use resolved declaration identities (templates are checked at
instantiation), in stable owner and reference order. Roles are assigned to
the corresponding checked functions and their checked private call/bind
edges; the local checked body fingerprints retain the selected binding
references and type shapes. A change to which helper supplies a retained
role or to its checked body can therefore change the unit review even if no
template is instantiated in the separately selected whole program. The role
evidence is sealed separately with the current producer and exact unit
input/dependency key; a missing or unauthenticated review record requires
fresh admission. Neither role evidence nor its digest is used to admit or link
a unit. Binding additions/removals are named in the changed unit row. This
does not claim general source-template equivalence or arbitrary graph
isomorphism; other declarations and source templates retain conservative
correspondence. The two selected
whole programs and two optional manifests are separate checked inputs; no
claim is made about an arbitrary concurrent filesystem writer or equivalence
between their selection closures. Without the manifest selectors the report
explicitly says `unit-interfaces=not-selected`.

For actual unit builds, use `certificate CANDIDATE_MANIFEST --against
PARENT_MANIFEST --unit-builds --store DIR --store-key KEY`, with separate
source/library selectors as needed. This selects only the two manifests;
it cannot be combined with the whole-program optional manifest selectors.
Counts and change identities cover unit-local instance occurrences, including
separate instantiations in consuming units; imported signature-only instances
are compared in their defining units. Both routes use the same canonical instance identity; the authenticated
unit body receipt retains it separately from exact linkage names. JSON digests identify
the admitted unit receipt set, not a whole-program IR.

Unit admission seals disposable review-only body receipts under the current
producer and exact inputs. Identical exact receipts, or identical local checked
projections plus unchanged checked dependency interfaces and retained template
projections, prove identical local meaning without reopening the bodies.
Changed dependency review or template projections force comparison of affected
units, even when their local receipt matches. Changed bodies are compared with
the checked type, layout, guard and authority facts. Missing proof requires
independent admission; receipt eviction can refuse a review, never establish
equality. Receipts do not establish checker or linker admission. Per-unit
claims state which evidence justified equality or comparison.

For a package change note, supply both manifests and their source roots.

```sh
target/valvalia certificate units.vva --against units.vva --unit-builds \
  --source-dir candidate --against-source-dir parent --store DIR --store-key KEY \
  --format note-json --limit 10000
```

Both `note` and `note-json` keep the unit certificate's change rows and
claims. They reopen authenticated bodies, including reused callers, to build
one dependency graph per revision. Only one unit pair's IR is needed at a
time. The graphs and correspondence tables span the package. An imported
slot links to its defining unit, exact interface identity and linkage name
from admission. The review body's import index sits outside the `exact`
digest and the store seal authenticates it with the body. Missing definitions
refuse the note. A changed target can affect a caller even when its local
projection is equal. Host operations
follow checked summaries, including advertised ceilings at imports. Grant
rows describe checked entry signatures, not live capabilities.

The [partition](#change-notes) covers local occurrences only. Imported
placeholders carry edges. For a change row with `unit` and `identity`, look
up `UNIT::IDENTITY` in impact lists and operation sites. This distinguishes
instances of the same template in different units. Other units can supply
indirect call targets and dyn witnesses, even when a local witness exists.
Indirect calls, all dyn uses (including implicit drops) and their callers
remain unknown unless already affected. Each impact list and the change
list have independent limits. The unit text note shows affected and unknown
names and keeps the usual unit summary. Whole-program folding and layout
ripple annotations apply only to whole programs.

The [unit gate](../tools/unit-certificate-test.sh) checks that a formatting
edit reaches the schedule entry across reused units. Its
[finite rule](../tests/change-rules/schedule.vva) compares declared promises,
authority and the workshop report on both engines. The fixture does not
establish equivalence on other schedules.

#### Certificate output and policy

Both forms include all per-kind counts, the parent/candidate instance counts
and the identical/modified/added/removed partition. The human form leads with
that summary, lists added and removed instances separately from changed ones,
uses one presence row per added or removed instance, and omits opaque digests; `--format json` includes review and exact
IR digests and per-row fingerprints. Default output includes at most 27
change rows; `--limit N` bounds rows, not the population checked. Omitted rows
are counted explicitly. Request a sufficient limit and verify `omitted=0`
before consuming the complete changed set. The JSON report is version 1. It
is a report of the current admission, not a separately signed proof artifact.

`--policy` opts into baseline-relative refusal. For each corresponding
function, a gained host operation in the checked conservative authority
closure refuses, including in functions with no declared ceiling. A new
function is compared against an empty host set. Grant metadata alone is not a
host operation; dynamic and callable dispatch charge their checked promises.

Whole-program and unit policy compare `requires` and `ensures` separately.
For each kind the **candidate must imply the baseline**. Each side is the
conjunction of its checked clauses, with an empty set meaning true.
Replacing `depth <= 8` by `depth <= 4` passes. Replacing it by `depth <= 9`
or removing it admits a new input and refuses. A postcondition proof cannot
assume a precondition.

Retaining every old positional graph, including multiplicity and ignoring
diagnostic coordinates, still passes immediately. If this fails, only a
corresponding function with no signature change can use the implication
proof. Removed functions and dyn slots with lost clauses still refuse.

The proof pushes negation through `&&` and `||`. It checks both branches of a
candidate disjunction or baseline conjunction. Either conjunct can prove a
goal and either disjunct can satisfy it. Boolean parameters are atoms.
Integer comparisons normalize to a signed sum of positional observations
against a constant. The proof compares bounds or an excluded point on the
same sum and uses single-variable type ranges. It treats scalar parameters,
`result`, view lengths, `old(v.len())` and result lengths as independent
values. Each side of a comparison admits an `i64` or `usize` operand or one
widened `usize` addition or subtraction. Four operands and a one-unit strict
bound adjustment fit in `i128`.

An `unproved` refusal names the unsupported construct or proof limit. The
built-in proof never combines arithmetic premises, even for transitivity. It checks
at most 1,048,576 pairs of normalized nodes, independent of `--limit`.
A `refuted` refusal gives a positional snapshot on which the interpreter's
clause evaluator found the candidate true and the baseline false. Labels
such as `p0:depth` give the position and, when available, the baseline name.
The diagnostic tries zero and up to 128 single-coordinate changes near
literals and type boundaries. It can miss a witness and cannot admit a
change. A snapshot need not be a reachable call or return.
The [policy controls](../tools/certificate-implication-test.sh) replay both
directions on the interpreter and native ELF and delete a bound check to
verify that the off-by-one case detects it.

**Unproved implications.** Both certificate modes print `sha256=… sequent=…`
on stderr when the implication checker cannot prove a judgment and has no
counterexample. The digest covers the exact text following `sequent=` up to
but excluding the newline. `valvalia-sequent 1` lists positional parameter
and result domains (`bool`, `i64`, `usize`, or `opaque` for other slots).
Length observations are unsigned and explicit in the nodes. Each bracketed
list under `premise` or `goal` is one admitted clause in valvalia IR node
order, without source coordinates. Each side denotes a conjunction.
Grouping identical lines by digest measures demand for proofs. A binding
or signature mismatch has no same-signature implication to log. A digest
does not authorize a change.

For `--policy`, the additional `proofs=` field lists the kernel digests
in baseline clause order. Each binds the full slot types, all candidate
clauses of this kind and its own goal. Two functions with the same
`opaque` domains in the diagnostic can have different kernel digests.
Supply [checked implications](proof.md#guard-policy) with `--proof FILE`
in whole-program or `--unit-builds` comparisons. This option excludes
`--refactor` and `--check-imports`. Guard preservation alone gives no
guarantee that a prior caller still satisfies a stronger precondition.

**Direct import upgrades.** Add `--check-imports` to the
unit certificate command with `--unit-builds`.
This option excludes `--policy` and `--refactor`. Each revision must first
pass ordinary unit admission. Each prior imported function slot must still
resolve in its consumer to the same defining unit and linkage name. Each
side uses its own exact authenticated interface. Missing or rebound imports
refuse even if the two bodies compare equal by position.

The positional signature, including return origins (a type that one names counts
by its identity, not by its number), the authority ceiling
and checked host authority must agree. The same implication checker proves
both obligations over captured entry values and normal returns.

- `old requires ⇒ new requires` keeps every previously permitted input.
- `old requires ∧ new ensures ⇒ old ensures` preserves the result promise
  for those inputs.

For example, removing a four-byte input cap while keeping the slice bound
and exact result length passes. Tightening the cap to three refuses even
when the [three-byte example](../tools/spec-contracts-units-test.sh)
prints the same result. `E_CERTIFICATE_IMPORT` identifies the prior slot and
target. JSON `direct_imports` counts checked and refused prior slots even
at `--limit 0`. New slots have no prior obligation. Indirect dispatch stays
unknown. The check preserves runtime guards and exact import admission.
It proves declared compatibility only. Trap freedom, termination and
behavioral equivalence remain open.

`--refactor` implies `--policy` and refuses changed review rows unless the
independent checked-IR equivalence checker establishes one of two narrow
witnesses:

- Adjacent fresh initializers in a straight-line prefix can commute when their
  checked local footprints are disjoint, neither performs a host operation,
  and at most one can trap. Only scalar reads, constants and arithmetic, and
  empty vector construction are supported; reverse cleanup of the two scalar
  bindings can commute as well.
- A new direct helper can be expanded into its only caller if it is not a
  host/child entry, test, bound callable, witness or destructor, has no
  contract, authority ceiling or reachable host effects, and the exact typed
  body agrees after expansion. Supported expansions are whole-body positional
  scalar forwarding and straight-line unit helpers with caller-parameter
  copies/reborrows. This is privacy within a closed checked root, not proof of
  authored source visibility, which raw IR does not encode.

Both witnesses compare complete typed operation graphs under a bijective local
renumbering and checked instance correspondence. Diagnostic coordinates and
resource exhaustion are not equivalence claims. Changed unit-interface rows and changes in primary `--unit-builds`
comparisons still refuse. Arithmetic regrouping, operand commutation, and changed
formatting lowering are not proved. Human output and the optional JSON
`equivalence` array name every witnessed function independently of row limit;
other changed rows retain the ordinary refusal. Both flags retain the normal
report on stdout (including JSON);
each refused row is named on stderr with `E_CERTIFICATE_POLICY` and status 1.
The gate considers all rows even when `--limit 0` hides them. Without either
flag, changes remain advisory and do not change the exit status.
