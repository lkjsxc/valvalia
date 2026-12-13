# SemByte: parameterized semantic-to-byte refinement (Rank 3, first slice)

This suite proves, in Lean 4.19.0 core with no Mathlib, that a selected
checked-i64 straight-line Velvalia function's actual x86-64 body bytes refine
its canonical IR, for **every** argument assignment and every valid initial
frame and register state. The proofs rely only on `propext` and
`Quot.sound`, checked by an exact 32-name audit.

```sh
LEAN=/absolute/path/to/lean-4.19.0/bin/lean sh formal/check-sem-byte.sh
# optional freshness check of the checked-in fixtures:
LEAN=... VELVALIA_COMPILER=target/velvalia sh formal/check-sem-byte.sh
# (the freshness check masks the whole-ELF digest, which embeds the build path)
# shared auditor regressions alone:
sh formal/check-axiom-audit-regressions.sh
```

Lean is optional. It is not part of ordinary compiler admission, builds or gates.

## What is proved

The universal theorems live in `formal/SemByteValidate.lean`. Each one assumes
that `validateIR rows functionId image plan = true`, where the plan is only a
proposal:

| Theorem | Statement (under the explicit `Entry` premise) |
| --- | --- |
| `selected_refinement` | Some actual machine trace reaches a terminal, and that terminal refines an `IRExecution` of the source. |
| `every_terminal_execution` | Every terminal machine trace refines the source. |
| `every_cutpoint` / `every_execution_at_cut` | Every source cut has a matching native position. Every live source scalar is in its proposed location, in every execution that reaches that position. |
| `normal_return` | A source return of `v` gives RAX = v. It also gives: RBX/R14/R15/R12/R13 restored, RBP = caller BP, RSP = base+16, PC = the caller's return word, and memory outside the local frame preserved. The return goes through the physical `mov rsp,rbp; pop rbp; ret`. |
| `overflow_handoff` | The first overflowing addition hands off at the independently bound trap. The handoff carries RAX = 1, R14 = the source line, R15 = the file, protected registers preserved, and memory outside the frame preserved. It is a separate contract with no normal-restoration claim. |
| `counterexample_refuses` | A concrete decoded wrong terminal trace refutes **every** plan. A semantic mutant cannot be repaired by a different mapping proposal. |

The component lemmas are:

| Lemma | What it covers |
| --- | --- |
| `checked_add_i64`, `overflow_iff` | Checked i64 addition and overflow, for all words. |
| `store_load_*`, `frame_cells_disjoint`, `track_sound` | Little-endian frame cells and storage tracking. |
| `guard_shape`, `guard_normal`, `guard_trap` | Both guard arms of the decoded ADD/JNO/cold-arm, using the actual destination register. |
| `frame_preserved` | No protected-register writes and in-frame stores only, before the epilogue. |
| `epilogue_return` | The physical three-instruction epilogue. |
| `ir_paths_cover`, `ir_path_sound`, `ir_outcome_unique` | The complete first-overflow partition, connected to `IRStepConcrete`. |

`formal/SemByteBindings.lean` covers the binding layer:

- It decodes the canonical `SEM_BYTE_1` packet.
- It checks the packet against the consumer's expected `Selection` and the separately quoted artifacts. The checks cover the exact identities, the source cut and site census, the image span, the 81-byte stack-guard/frame prologue (extent and guard size) and the trap anchor.
- `bound_refinement` produces `ProofEvidence (semByteObligation ...)`. Its claim is `BoundData` together with the selected universal statements (`SemByteStatement`), not merely `validateIR = true`.

`formal/ProofEvidence.lean` keeps three evidence types distinct:

- `InternalProved o` carries a proof.
- `ExternalAttested o` is data only. `external_not_internal` shows that no function converts it into `InternalProved`.
- `AdmissionEvidence` is never accepted for refinement or equivalence (`admission_not_accepted`).

## Fixtures

`fixtures/` holds **hand-authored, synthetic** inputs:

- `sem-byte.vva` is the source. It contains `add2`, `pick_a`, `pick_b`, `pressure` and `pressure_sum`.
- `sem-byte.vvair` is its canonical IR.
- `captures.txt` holds **untrusted local captures**. They were made with `locate-local.mjs` from ELF files built by main's `target/velvalia ... --no-opt --no-store`.
- `*.packet` holds canonical packets proposed by the untrusted `SemBytePlanner`.

These are not Astra's production capture (`capture.mjs` / `plan.mjs`). Every field is re-checked by the binder and validator. `check-sem-byte.sh` quotes them into `target/sem-byte/gen`, and the control bundles are compiled against those current-run modules.

## Trusted computing base

| Layer | Mechanically established here | Remaining trust |
| --- | --- | --- |
| Arithmetic | All-word checked-i64 add/overflow correspondence with `LowerArith` flags. | Adequacy of the modeled x86 flags versus hardware. |
| Source | Complete first-overflow paths and actual `IRStepConcrete` derivations for the supported fragment. | No proof of the production checker or source elaboration. The IR reader is the formal one. |
| Storage | Every live source scalar at every cut; frame-cell disjointness; outside-frame preservation. | The actual entry memory map and the absence of interference from outside the model. |
| Bytes | Exact coverage of the supplied body bytes; instruction boundaries; targets; guard shape; physical epilogue. | Association of the file with the quoted value, and of the selected invocation with the function. Quotation by `QuoteIR.lean` and `quote-captures.awk`. |
| Entry | `Entry` is satisfiable for every argument (`entry_satisfiable`, `bound_entry_satisfiable`). | That a caller, stack guard and frame setup actually established `Entry`. The prologue is template-checked, not executed. |
| Normal exit | Source value, saved-register restoration, modeled physical return, outside-frame preservation. | Caller, loader and physical ISA realization. |
| Overflow | Exact first failing site, trap target, code, file and line; protected registers; frame. | Execution of the platform trap, diagnostics and termination after handoff. |
| Binding | The exact supplied selection, IR, bytes and packet, applied to the typed universal claim. | Faithful identity computation (SHA-256 by the host), the trap anchor's independent selection, and host extraction. |
| Audit | Exact 32-record inventory with dependencies limited to `propext` and `Quot.sound`, from the actual captured output. | The runner, the parser, the Lean executable, the import loader and module provenance. |
| Evidence | Distinct internal, external and admission types, and their consumption rules. | Driver-side implementation of the same discipline (Astra). |

The logical base is the Lean 4.19.0 kernel and the two allowed axioms. Tactics only propose terms that the kernel checks. Finite facts use `decide +kernel` (kernel reduction), never `native_decide`.

Not claimed: optimizer equivalence, calls, loops or branches, unsigned or other arithmetic, slices, vectors, allocators, syscalls, stack growth or failure, unwinding, or profiled execution. The destination/right-operand alias fallback is not exercised by any fixture and remains outstanding.
