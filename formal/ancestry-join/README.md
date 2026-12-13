# Ancestry join, Slice 1

Run with Lean 4.19.0 only; no compiler build is needed:

```sh
LEAN=/path/to/lean sh formal/check-ancestry-join.sh
```

The script scans the proof sources for escapes (`sorry`, `admit`, `axiom`,
`native_decide`, `implemented_by`, `extern`, `unsafe`, `ofReduceBool`), with
injected-escape controls. It then elaborates every module with warnings as
errors and audits the complete `#print axioms` log. The audit uses the shared
`formal/check-axiom-log.awk` parser (only `propext` and `Quot.sound`) and
requires every listed theorem exactly once. Empty, partial, duplicated,
wrapped-forbidden, unterminated, malformed, unlisted and extra-record logs are
negative controls. Finally the script binds every capture fixture to its quoted
IR, and Lean's kernel must reduce the binder to the outcome named by the file.

## What is proved

`AncestryJoin.lean` transcribes the supported fragment of the pinned
production join (d1d80ee6, `src/check/kernel.vva` `join_parents`/`join_parent`
and the ancestry part of `merge`). It covers local roots, literal struct-field
paths, no partitions, effects, tags, calls or loops. `validateJoin` recomputes
the whole normalized candidate. `AncestryGhost.lean` defines independent
concrete states: logical cells, tokens, borrow edges, retained obligations and
the cell-wise relation `Represents`.

- `join_certificate_sound`: an accepted certificate represents every unchanged
  concrete state represented by either predecessor.
- `parent_exemption_sound`: a covered (possibly further projected) source gives
  ancestry for every actual cell it denotes.
- `incoming_restrictions_preserved`: every reachable input row, mode, widened
  source and complete parent key (including untouched retired payloads)
  survives, and every needed blocker keeps a covering restriction.
- Supporting results: `prefixB_iff`, `containsOrigin_sound`,
  `overlapsB_false_disjoint`, `covers_permit_cell`, `along_permission_sound`
  (sound only as a specialization), `vacuous_parents_sound`,
  `join_parent_left_sound`, `join_parent_right_sound`, `join_restrictions_le`,
  and `join_state_ok`, which shows the shape guard is not reject-all.

No `Classical.choice` is used. The library's `List.filter_eq_nil_iff` brings
it in, so a constructive replacement is used instead.

## Controls

`AncestryJoinControls.lean` states represented inputs, the actual weakened
output, and a refutation from the ghost history for each mutant:

| Theorem | Mutation refuted or precision kept |
| --- | --- |
| `flattening_counterexample` | Boolean-union permission across alternatives |
| `retired_footprint_counterexample` | retired payload narrowed to the child's field |
| `retired_mode_counterexample` | retired exclusivity cleared |
| `active_vacuity_counterexample` | inactivity taken from definite initialization (nested joins) |
| `retired_vacuity_counterexample` | retired guard deleted from vacuous padding |
| `weak_representation_counterexample` | one-source-witness specification instead of cell-wise |
| `genuine_vacuity_positive` | real inactive-holder vacuity stays accepted |
| `disjoint_support_positive` | qualified field-0 support kept; reject-all clearing refused |
| `operand_swap_sound`, `regrouping_sound` | safety under reversal and both nestings (not precision equality) |

Positive base states are checked by `representsB`, a Boolean checker proved
sound (`representsB_sound`). Joined states are derived only from
`join_certificate_sound`.

## File binding

`Bindings.lean` decodes the closed `ANCESTRY_JOIN_1` grammar of blueprint
Section 9.1. Lists are length-prefixed, naturals canonical, every token is
consumed, and full-line `#` comments are allowed. A capture holds one or more
packets. `encodePacket` is the reference encoder. `bindCapture ir capture`
accepts only if all of the following hold:

1. The quoted IR decodes. Rows outside `type`/`fn`/`local`/`@`/`endfn`, and
   loops or `break`/`continue`, refuse the file (`irRefused`).
2. The packet sites, in order, equal the complete census of structured `if`
   joins over all functions (`censusMismatch`). The site convention: zero-based
   function index; `instructionIndex` is the zero-based pc of the `end`;
   `leftEdge = end - 1` (current predecessor, the first `merge` operand);
   `rightEdge = else - 1`, or the `if` pc without `else` (saved state).
3. Each packet context equals `contextOf`, derived from the IR's own tables
   (`contextMismatch k`). Holders are reference leaves and origins are scalar
   leaves and struct prefixes, both in local order with struct fields
   depth-first. Sealed structs, enums, arrays, vectors and other types refuse.
4. Each packet passes `validateJoin` (`rejected k`).
5. A join whose edge is another join's `end` takes that join's candidate
   exactly (`notConsumed k`).

`bind_joins_sound` turns an accepted binding into the representation
preservation theorem at every bound site, plus the census, context and
consumption facts. It does not claim that production execution produced the
packets.

The fixtures under `fixtures/` pair four blueprint Section 8 IR files with
hand-authored normalized snapshots: flattening, nested vacuity (two joins),
retired preservation and disjoint support. Accepted captures are paired with
rejected, context, census, consumption and generated malformed or IR-refused
variants. **They are not production captures.** Binding Astra's live capture
(through Rule B in `src/check/kernel.vva`) is the follow-up step: replace or
add captures that the production encoder emitted for the same IR files.

## Trust boundary

Trusted: the Lean 4.19.0 kernel and elaborator, `propext` and `Quot.sound`,
the shell runner and `QuoteIR.lean` file reading. Assumed premises are the
predecessor `Represents` and the local-storage model (injective owners, typed
logical cells). Also outside this package: the production capture,
normalization and guard, their equivalence to these definitions, and exact
candidate consumption in the checker. Borrow creation, retirement,
activation/reuse, calls, loops, conflict-index completeness and execution
correspondence are separate obligations.
