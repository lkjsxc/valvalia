# Status — 2026-12-13

## Compiler

- The Linux compiler emits relocatable Mach-O objects for
  [Apple silicon](macos-arm64.md). All six smoke programs passed on
  macOS 27.3 with 16 KiB pages. Apple Clang linked 129 more objects.
  All 136 runs matched Linux results in each of three configurations.
  The Linux model also tests injected host failures.

- [Linux AArch64](native-targets.md) can build the compiler and reproduce
  it byte for byte under QEMU. Seven top-level examples and ten more
  programs ran on x86-64, emulated AArch64 and the interpreter. Those
  three compiler hosts emitted the same ARM64 hello image from both
  source and serialized IR.
  The published compiler and seed remain Linux x86-64. Verify on an
  AArch64 host with 4 KiB pages next.

- [Returned owners](language.md#returning-a-particular-owner) can declare
  which input supplied each linear result or one sealed payload. A
  [constructor](../tests/conformance/transport/owner_take.vva) can also
  promise which input filled each slot. The [transport controls](../tools/transport-test.sh)
  cover swapped inputs with identical output, changed routes, reminting,
  wrong-slot transfers and stale imports. A [conditional return](../tests/conformance/transport/owner_join.vva)
  can promise that every `Err` carries the original ticket. Predicate counts,
  terminal emptiness and cleanup order remain separate questions.

- [Scoped tasks](language.md#scoped-tasks) run two closures under the paired-call
  rule. The worker's result must be joined once. Both closures can read the
  same state and its owner can commit both changes. With
  [`try_update_many`](../tests/conformance/task/proposals.vva) the owner
  commits a whole batch in order or gets the first failing index and error.
  [A batch](language.md#joining-a-batch) runs indexed jobs alongside the
  caller and returns all results in input order through one required join.
  [Ordered phases](language.md#ordered-message-batches) transfer owned messages
  to the next batch. [Worker pools](language.md#worker-pools) keep state
  across rounds, reject stale replies and stream one message per worker
  per step. [Cases](../tests/conformance/task/)
  · [Rust twins](../tools/task-witness.sh)

- [Tuple comparisons](../tests/conformance/tuple_comparison/) check every
  field at any arity. The compiler also accepts [nested attributes, type
  arguments and array lengths](../tests/conformance/source_depth/) beyond
  the former depth of 64. Array `Default` still stops at 32 elements. A
  general implementation must preserve the empty array case for elements
  without `Default`.

- In the entry of a function and in `rc_take`, the native backend owns each
  register as a [linear value](../src/native/held.vva), so the checker reads
  those two sequences when the compiler is built. The entry copy of 2df676a0, a
  result kept in a register over the release call and a 32-bit write over a
  live register are [put back and refused](../tools/register-tokens-test.sh).
  The 31 rows that state what an instruction reads and writes are trusted.

- Each stack stops at a [fixed ceiling](language.md#stack-ceiling), 256 MiB by
  default, with a located R0008. `--stack-bytes` selects another. Before the
  change the deepest measured stacks were 5.5 MiB in the conformance suite and
  3.8 MiB in a self-compile. `--profile` slows deep recursion so much that endless
  recursion did not reach the ceiling within 60 seconds.

- The [standalone proof kernel](proof.md) checks transitivity and 1,988
  two-word implications. Guard policy can check
  [supplied proofs](proof.md#guard-policy) for unresolved comparisons.
  The [library cases](../tools/guard-proof-test.sh) cover three network
  helpers, Vec split length and two Boolean results.

- [Exact byte dots](ir.md#dense-slice-intrinsics) sum up to 65,536
  unsigned-by-signed or signed-by-signed products into i32. The
  [scalar witness](../tools/simd-witness.py) matched all 131,160 results
  on the interpreter and x86-64 SSE2. [Packing and tails](../tests/conformance/f32/byte_dots.vva)
- [Floating-point slice operations](language.md#dense-slice-operations) select a
  native path at Linux startup. The [gate](../tools/f32-test.sh) forces all
  eight scalar fallbacks. The [witness](../tools/simd-witness.py)
  matched all 65,536 binary16 dot inputs and 8,704 each of fused operations
  and narrowings on the interpreter and both native paths.
  [Dot benchmark](optimization-ledger.md#dense-slice-operations-2026-12-22)
- `Default::default()`, `From::from(x)` and `<_ as Trait>::f()` find the type from
  the call's surroundings, and every collection converts from an array through
  `From` and `into`. [Cases](../tests/conformance/trait_paths/)
- [`std::regex`](language.md#regular-expressions) searches in linear time with the
  syntax and results of Rust's `regex` crate. A pattern in the program is checked by
  the compiler, and its number of groups is part of its type.
- [`std::antivalue`](language.md#values-placed-before-they-are-known) places a length or
  checksum before it is known. A hole left open, filled twice or filled in another draft is refused.
- valvalia checks both the [change](structure.md#change-notes) and the program (council Post 314520).
- [Paired gate tests](../bench/gate-cost/README.md) ran all 10,538 requests
  fresh. Conformance and generated cases used 44.5% less CPU across both
  inlining policies on the matched four-worker run.
- One opcode table drives scalar-fact invalidation and Lean decoding.
  The gate checks 48 fields, loans and slots.
- Direct calls refuse provable overflow.
- [Unit laws](units.md) replay cold and warm for Reader exits, the 256-byte
  HTTP call domain and signed Quota bounds.
- Callable generic items report argument locations or lending callees.
- Free function items can name one independent input lifetime. Both engines
  check lending `Fn` and `FnMut` origins.
  [Declared regions and closures](language.md#declared-regions-and-closures)
- Trait defaults and mixed-type operators lower to checked calls.
  [Operator cases](../tests/conformance/operator_traits/)
- f64 and f32 [text conversion](language.md#floats) is exact: shortest Display
  and Debug, `{:.N}` precision and `parse` match Rust 1.97 on 5,148 randomized
  and boundary checks on both engines
  ([witness](../tools/float-text-witness.sh), seed 7). f64 gains constants, `std::f64::consts`
  and the f32 method surface; `to_string()` covers every Display value;
  `Vec::swap`, `Vec::with_capacity` and literal `expect` messages work.
- Both engines produced identical bits for all 59,651 f64 results in the
  [math witness](../tools/float-math-witness.sh) with seed 11. The source
  implementations of `ln`, `exp`, `atan2`, `sin`, `cos`, `asin`, `acos` and
  `log10` stayed within one ulp of Rust. All 3,199 `%` results matched
  exactly after NaN canonicalization.

[Refusal yield](refusal-yield.md) · [Authenticated unit refusal yield](refusal-yield-units.md)

- Both engines enforce [cross-unit guards](language.md#function-specifications).
- [Ceilings](language.md#declared-authority-ceilings) preserve callers after in-ceiling edits.
- [Arena brands](language.md#branded-arena-handles) refuse foreign handles.
- [World pipes and Unix listeners](language.md#world-and-capabilities) run on both engines.
- Borrowed and owned dyn passed five IR refusals and 24 Rust drop-order comparisons.
  [Trait objects](language.md#owned-trait-objects)
- Boxed and borrowed `dyn Fn`, `dyn FnMut` and `dyn FnOnce` matched Rust in 121 drop-order
  selections. [Closures as values](language.md#closures-as-values)
- Checked calls allow helper appends to `?Drop` batches and refuse payload
  extraction or alias escape. [IR](ir.md#linear-structs-and-containers)
- Sealed derives link from defining units. Local generics check membership.
- Private edits preserve sealed Reader, Stack and Vault clients.
  The [Rust witness](../formal/package-rule.md#optional-rust-comparison) covers
  all three plus Winner and Duo, six paired refusals and a destructor trap.
- Ordered owned packages prove integer and small fieldless-enum comparisons.
  [Package checking](ir.md#checked-owned-family-packages)
- [Compile-time records](language.md#compile-time-records) pair named types
  with machine words. [Format and the registry](../tests/conformance/universes/)
  returned 511 and 42 on both engines. The [llama cursor](../examples/llama/cursor.vva)
  groups a read width and two integer types. General record consumers
  beyond a projected cast remain open.
- [Finite families](language.md#finite-families) let two readings share a
  type when they coincide in every possible alignment. The [clock
  example](../examples/synchronise.vva) prints 42 W on both engines.
  The [album](../tests/conformance/across/README.md) proves it has one
  spare. A sale needs one item removable in every reconstruction. The
  compiler checks up to 4,096 world and candidate pairs per application.
- [Field reflection](language.md#field-reflection) lets one function read or
  write every record. `f.name`, `f.ty` and `value.(f)` work for any struct whose
  fields are in scope. [Cases](../tests/conformance/reflection/)
- [Operation loops](language.md#operations-of-a-sealed-type) list what code
  outside can do with a sealed type, free functions included. The language page
  names what the list leaves out. [Cases](../tests/conformance/operations/)
- [Traits for borrowed types](language.md#traits-for-borrowed-types) let a record
  hold `&str` and be read field by field. The
  [trades program](../examples/programs/trades.vva) does so.
  [Cases](../tests/conformance/borrowed_impls/)
- [Suspended functions](language.md#suspended-functions) pause at each call of an
  operation and go on with its reply. A turn is an owned value with a type.
  [Two uploads in one thread](../tests/conformance/suspend/uploads.vva)
  · [a recursive parser](../tests/conformance/suspend/parser.vva)
  · [all 1,365 tapes of up to five tokens over 0–3](../tests/conformance/suspend/parser_tapes.vva)
  · [helpers that take the operations](../tests/conformance/suspend/helpers.vva)
  · [turns of several functions in one list](../tests/conformance/suspend/common.vva)
  · [turns as keys of visited states](../examples/programs/explore.vva)
  · [only what one fact changed](language.md#what-one-fact-changed), with `std::turn::interfere`
- [Changes nobody may notice](language.md#changes-nobody-may-notice): a function
  that rearranges a value lists the questions that must not see it, and the
  compiler writes the test. It can draw [single questions](../tests/unnoticed/)
  or search [sequences of calls](language.md#clients-that-make-several-calls)
  shortest first. Cutting an edge and then asking about connectivity exposes
  [120 of 500 edits](../tests/unnoticed/words.txt) on four vertices. Without
  the cut, [none](../tests/unnoticed/words-find.txt) are noticed in two calls.
- [Named constants and length expressions](language.md#named-constants-and-length-expressions)
  such as `[T; N + 1]` work as array lengths, repeat counts and const arguments.
  A scalar constant can call a const fn.
  [Constants](../tests/conformance/named_constants/) ·
  [expressions](../tests/conformance/length_expressions/)
- Const nominal types and checked array products lower to [monomorphic IR](language.md#inference-generics-and-traits).
- Shared views may be stored in vectors, boxes, arrays and collections.
  [Examples and refusal cases](../tests/conformance/container_views/) cover
  borrowed map keys, boxed trees and direct calls that store shared references.
  Removing individual elements conservatively retains their loans.
  A [field borrowed through a selected reference](../tests/conformance/copied_views/selected_field.vva)
  can outlive the vector that held the reference. The referent must stay alive.
- Loops can keep a [shared view selected during iteration](../tests/conformance/loan_ancestry/header_word.vva).
  The checker replays earlier accesses when a new possible origin reaches the header.
- `split_at_mut(k)` lends both halves of a Vec, array or mutable slice.
  [Partition](../tests/conformance/disjoint_loans/split_partition.vva) ·
  [Merge sort](../tests/conformance/disjoint_loans/split_merge_sort.vva)
- `disjoint_mut(i, j)` lends Vec, array and slice elements. Affine `swap_remove`
  and `insert` use checked source.
  [Qualification](../tests/disjoint-loans/README.md)
- Fixed-array borrows use checked slots for in-bounds literals.
- Ordinary lifetimes carry disjoint mutable results from one exclusive input, also in `Option` and other enums.
  [Return contracts](../tests/transport/README.md)
- Source BinaryHeap and stable Vec sort_by_key preserve affine payloads.
  [Ordering, permutation and cleanup](../tests/collection-ordering/README.md)
- A shared borrow or range view through a stored shared reference outlives the
  holders it read through and keeps that reference's footprint. A copy of a
  shared reference stored in a local place outlives them as well. [Loans](ir.md#ownership-loans-and-control)
- Fixed arrays support consuming iteration. Cleanup refuses mixed whole and partial moves.
  [Drop and refusal controls](../tests/affine-arrays/README.md)
- Private edits [reuse units](units.md#real-compiler-checker-partition).
  [Warm replay](../bench/compiler-warm-check.md) rebuilt one definition for each called and unused Counter method edit and reused 8,141/8,142 compiler definitions.
- `contracts-unchanged` accepts moved guards and atomically refuses graph edits or deletion.
  [Checked editing](structure.md#inspecting-function-specifications)
- A [written change](structure.md#a-written-change-and-its-claims) keeps the contracts, authority
  and callers of every function it alters unless it gives one up in writing.
  [JSON requests](structure.md#preservation-claims-in-json) can opt in with
  `"claims": {}` and receive each decision as versioned JSON.
  [The change test](../tools/structure-change-test.sh) refuses a tightened precondition with the
  lost input and passes the nearby valid change.
  Before any claim the reply accounts for every function the change touched: paired, not matched
  (its claims are `UNDECIDED`) or excluded with the reason. `writers` is advice: a shadowed update
  is published with a `REFUTED` row that names its writes. The row counts writes and compares no
  values, and attacks found lost updates it reads as `PROVEN`.
- `valvalia query SOURCE` with no store [asks the source as it is](structure.md#asking-the-source-as-it-is).
  It can answer for a refused program from resolved declarations and diagnostics.
  When a library is in use, later questions can reuse a private catalog after checking
  the inputs by content. The compiler rechecks the original valvalia IR before answering
  for a checked program. On devmain the [second question](../bench/live-query-catalog.md#devmain-measurement-2026-12-26)
  on `examples/hello.vva` took 1.129 s instead of 34.438 s. All three answers matched.
  A first question still builds the full catalog. The earlier compiler-source query took
  seven minutes and 7.9 GB, so use a published index for a large program.
  [The live test](../tools/query-live-test.sh) includes cache, edit and refusal controls.
  A [direct check after a successful query](../bench/live-query-catalog.md#direct-checks-after-a-live-query)
  rechecked all four bodies in a median 0.866 s on the same example, versus
  1.491 s with reuse disabled. Entry and module edits skipped the compiler hash.
- [Certificate policy](structure.md#certificate-output-and-policy) checks
  candidate ⇒ baseline separately for `requires` and `ensures` in whole programs
  and units. The [paired controls](../tools/certificate-implication-test.sh)
  replay 17 clause pairs over 1,068 snapshots on both engines.
- [Direct import upgrades](structure.md#certificate-output-and-policy) check
  prior inputs and normal-return promises across authenticated units.
  [Cold and warm controls](../tools/spec-contracts-units-test.sh) exercise
  both directions and distinguish stale callers from rebound imports.
- [Change notes](structure.md#change-notes) count repeated operation sites.
  [Unit notes](../tools/unit-certificate-test.sh) track callers across
  authenticated imports, including reused schedule units.
  [History rules](../tests/change-rules/history/README.md) check the repair
  and reject extra grants, stale replies and a missing parent check on both engines.
- [Interpreter traces](language.md#interpreter-capability-traces) replay without grants.
  The history refactor reproduced three parent traces. Six rejected variants
  diverged at entry or the first changed output write.
  [Certificate replay](structure.md#certificate-replay) checks the exact
  parent and predicts which traces need a candidate run. A request can
  name one intentional stdout change.
- Checked cells preserve 112 objects and 7,352 item identities.
  [Pinned census](real-programs.md#checked-cells-in-the-pinned-census)
- [Sealed invariants](ir.md#mutable-sealed-invariants) check owner boundaries and discharge Reader checks.
  A predicate reads the [length of a vector it owns](language.md#mutable-sealed-invariants): a method that
  shortens the text below the position [stops where it returns](../tests/conformance/invariants/vector_cursor_trap.vva).
- A clause reads [scalar fields](language.md#function-specifications) of a parameter or of the result
  ([values](../tests/fixtures/spec_contracts_fields.vva)). Both engines guard them, and a call after an exclusive
  loan of the struct is [refused](../tests/fixtures/spec_contracts_refused/field_after_write.vva).
  The checker keeps no fact about a field, so a range check that depends on one stays in the residual report.
- [UEFI M1](uefi.md#m1-memory-and-child-route) owns page tables and runs a checked ring-3 child with affine frames.
- [HTTP header rejection](../tests/beyond-census/21-universal-http-rejection/NOTE.md)
  reaches the status caller under stated frame and allocator premises.

- [Iterator extrema](../tests/conformance/pass/iterator_extrema_key.vva)
  select the first minimum or last maximum. Source iterators support
  [`find_map`](../tests/conformance/pass/iterator_find_map.vva) and
  [`successors`](../tests/conformance/pass/iterator_successors.vva).
  Slices and Vec have [`partition_point`](../tests/conformance/pass/slice_partition_point.vva).
- [`take_while`](../tests/conformance/pass/iterator_take_while.vva) and
  [`scan`](../tests/conformance/pass/iterator_scan.vva) compose with source iterators.
  [Bounded integer ranges](../tests/conformance/pass/core_range_iteration.vva)
  support `next_back` and `rev`.
- Library slice 2 closes the Dot-probe gaps for Vec reshaping, drain/splice,
  comparator and slice sorts, String's str views, Unicode `trim`, `+`/`+=` on
  String, ParseIntError text, integer byte order and Euclidean division,
  Ordering predicates, BTreeMap entry/range and VecDeque rotation; Rust 1.97
  agrees on all 11 cases (tools/rust-value-parity.sh).
  [Cases](../tests/conformance/library_slice2/) · `chunks_exact_mut` and
  `mem::swap` of owners that hold references remain open.
- Primitive integers gain the bit family (`count_ones`, `leading_zeros`,
  `rotate_left`, `reverse_bits`, `BITS`, ...) and the arithmetic family (`abs`,
  `saturating_sub`/`_mul`, `overflowing_add`/`_sub`, `checked_shl`/`_shr`,
  `ilog2`/`ilog10`, `isqrt`, `next_power_of_two`, `wrapping_neg`/`_shl`/`_abs`,
  `saturating_neg`/`_abs`, `checked_neg`/`_abs`/`_ilog2`/`_ilog10`/`_next_power_of_two`)
  on every width as checked source providers; Rust 1.97 agrees with debug
  assertions on and off.
  [Bits](../tests/conformance/pass/integer_bits.vva) ·
  [bit places](../tests/conformance/pass/integer_bits_places.vva) ·
  [arithmetic](../tests/conformance/pass/integer_extended_signed.vva).
  [Overflowing multiplication](../tests/conformance/primitive_methods/overflowing_mul.vva)
  also uses checked library source on all twelve integer types.

- The library gains what ordinary programs reached for most in the Meeting 20
  census: iterator `cycle`, `try_fold`, `unzip`, two-type `chain` and `rev`
  through adapters; lossless `From`; slice methods on arrays; array `map` and
  `std::array::from_fn`; Unicode casing and classes; every libm-style f64 and f32
  method; `from_str_radix`; lending `iter_mut`, and `values_mut`,
  also in `for`; iterator
  `size_hint`, `fuse`, `nth_back`, `by_ref`, `is_sorted` and item-by-item comparison.
  [Cases](../tests/conformance/library_slice4/) ·
  [float witness](../tools/float-functions-witness.sh). A borrowed `iter_mut` hands its
  items on, a BTreeMap's mutable cursors reverse, and `std::iter` has its
  [constructors](../tests/conformance/library_slice6/). Adapters on the mutable map
  cursors remain open.
- [`Rc<T>`](language.md#shared-ownership) shares, compares and counts handles, and lends or
  returns its value while one handle is left. `Weak<T>` observes it without keeping it.
  Both also hold a `dyn Trait`. [Cases](../tests/conformance/rc/)
- [Let temporaries](../tests/conformance/let_temporaries/) drop when Rust drops them,
  also beside a borrow and in let else, and `let a;` infers its type.
- [Temporaries](language.md#temporary-scopes) end where Rust's 2024 edition ends them. 229 programs
  give the drop order of rustc 1.101 on both engines. [Cases](../tests/conformance/temporary_scopes/)

## Next

Group remaining unproved implications by sequent digest after bounded
search. Track caller compatibility separately from guard preservation.

Try a library-scale package with a separate Rust client.

Extend the callable input proof to bounded type parameters and multiple inputs.
[Declared regions and closures](language.md#declared-regions-and-closures)

## Programs

The [Wayland window](../examples/programs/wayland/README.md) sends one
anonymous XRGB8888 buffer over a Unix socket. Headless Weston 13 captured
all 76,800 expected pixels on both engines. Five native peer cases cover
the handshake and malformed input.

[QOI](../examples/programs/qoi/README.md) encodes and decodes RGB and RGBA with
empty authority ceilings. Both engines split 63 opaque black pixels into
runs of 62 and 1. The [external check](../examples/programs/qoi/check.py) compares
both engines with the C encoder and decoder on all eight official pictures
and 19 generated images.

Llama-2 inference: [`examples/llama`](../examples/README.md#llama-2-inference) matches llama2.c token for token at temperature 0 on stories260K and stories15M (128 tokens) natively, and on stories260K in the interpreter; four authority-free units including the [checked byte cursor](../examples/llama/README.md), suite `llama`. Native decode is about 5x slower than llama2.c `-O3` ([ledger](optimization-ledger.md#llama-example-kernels-2026-12-18)).

[puff](../examples/puff/README.md) decodes DEFLATE with an explicit output
limit or scans without retaining bytes. Its [external check](../examples/puff/check.py)
compares both engines with C puff on eight gzip files and 24 raw streams,
including damaged inputs for every negative return code.

History revisions: `examples/history/revision.vva` admits a revision to the guarded history only after its own tree passes `valvalia test --engine interpreter` under ForeignCommand ([section](../examples/README.md#history-revisions-and-the-candidate-gate), suite `history-revision`).

Authenticated `components`/`app` document: native/whole-interpreter output
parity, in-ceiling method edit rechecks only components, predicate/authority
changes reject stale authenticated imports.

<!-- numeric-evidence-v1 sha256:53c52136581be3be25a96ff0bfa4e7077207da1e8f75548cc3aaa456e746a484 -->

The numeric evidence is bound by the canonical digest. Bootstrap starts from published core128 native fd83ea00de8b306e44534b50bdee0da47464e2c096a36c2567e2699a2cb1ec86 and seed 4bbd931edf8422044cb61acfc6c3c4fba580a0d61e7283474ba624b9696f90a3. First and reproduced numeric generations are byte-identical; final acceptance accounting is bits: reused exact first-producer evidence, rhs: reused exact first-producer evidence, range: reused exact first-producer evidence. Core34/strict76 and parent CI are retained history, not fresh numeric proof.

The published [core source facade](../bench/core-facade.md) and its earlier runtime/source slices remain the parent proof at core128, with independently verified completed gate and witness CI.
The current [ordinary numeric source traits](../bench/numeric-traits.md) proof has 37/74 focused routes, 13 Rust values and 24 verdicts (20 matching refusals plus four conservative boundaries), and 200/400 prior routes. First bits/RHS/range evidence and final exact-producer reuse are counted separately.
The actual four-worker full gate passes in 1382.636 seconds with 6840 fresh case requests and zero request reuse. Its current IR artifact records 128 mutants and 0 findings. The separate real-program run passes 18 provenance controls, eight original Levenshtein tests on each engine, and 7,239 native corpus rows. Pending populations remain in their separate raw receipts; they are not added together.
Twelve unchanged-source observations across six projected roots give nom 45 -> 45 classified, 0 prior-unclassified, 0 recovery; dom 39 -> 39 classified, 0 prior-unclassified, 0 recovery; sozu 968 -> 968 classified, 34 prior-unclassified, 18 recovery. The actual changed diagnostic-stream count is 0; new unclassified identities are zero. Original source/projection bytes are unchanged. These refusals do not admit a whole foreign root or execute nom's own tests.
The ordinary numeric slice retains its declared trait/application identity and source obligations. Later receiver, regional, static-field, function-item, equality, callable and associated-implication work is not claimed by this landing. Exact-head numeric hosted CI remains a later publication observation.
