# Clause Fall

Set VALVALIA_COMPILER to the valvalia executable. From the repository root run

```sh
"$VALVALIA_COMPILER" run examples/programs/clausefall/main.vva --engine native --grant input --grant out < examples/programs/clausefall/fixtures/pigeon4.cnf
python3 -B examples/programs/clausefall/check.py interpreter --through 13
python3 -B examples/programs/clausefall/check.py native --through 13
```

Supply UTF-8 DIMACS CNF on stdin, optionally separating problems with %.
At most 4096 variables and 100000 clauses per problem. Each result line
begins with SAT and a signed literal per variable in order, or UNSAT.
A pipe separates conflict, decision, skipped level, restart and deletion counts.
After the second pipe each zero ends one learned RUP clause. Only UNSAT ends
with an empty clause. Malformed input yields ERROR.

Optionally prefix each problem with an @ line containing fixed for
constant restart intervals and/or negative for negative first decisions.
Defaults are Luby intervals and positive first decisions. Both save phases.

A Sudoku record starts with sudoku and a space, then 16 or 81 row-major
digits with a dot for each unknown. A model is followed by = and the grid.

## Checking an answer

Single search uses stdin and stdout. Split one record on pipes. For SAT, check
each clause against the signed model before the first pipe. For each
zero-terminated clause after the second pipe, assume its negation and apply
unit propagation to the original formula plus all earlier steps. A conflict
licenses the new clause. Keep old steps during checking even when the solver
has discarded them. The last step of an UNSAT proof has no literals, so
the conflict follows without assumptions. The valvalia verifier uses
occurrence lists and a separate queue. The Python oracle uses two watches on the
clauses to find units independently. INVALID PROOF means the internal check failed.

## Sudoku encoding

Number just the possible assignments for open cells, in row-major order,
then by ascending digit starting at one. Clues forbid the same digit in
their row, column and square. Require exactly one choice per open cell and
at most one occurrence of each digit per group. Two matching clues in the
same group emit an empty clause. For a completed grid, distinct digits
in a group of the right size imply that all digits are present.

For graph colouring enter graph N K followed by whitespace-separated vertex
pairs. Vertices and colours start at zero. Use 1 to 32 vertices, 1 to 8
colours and at most 512 undirected edges. A loop rules out all colours.
Variable 1 + vertex * K + colour denotes one assignment. The decoded answer
after = gives a colour digit per vertex. For example, graph 3 2 0 1 1 2 2 0
asks for a two-colouring of a triangle.

## Search and replay costs

The solver keeps two watches in the first two positions of each non-unit
clause. It scans just the list whose literal went false. It analyzes a
conflict backwards along the current decision level until one literal
remains there, then jumps to the highest other level. Slots in the clause
arena have stable IDs. Deletion releases literal storage and leaves holes.
The proof log retains copies independently. A large proof can exhaust
available memory well before a DIMACS size bound is reached.

For at least 20 variables the search keeps short learned clauses, gives
new clauses time to collect activity, and records the reasons visited by
analysis. The checker replays these in forward order, verifying that every
reason is an earlier clause and is unit or conflicting when used. The
hints stay internal. External readers need only the printed clauses.

There is also a bounded counting shortcut. Look for disjoint rows of
positive variables with equal width m from 5 to 10 and at most 256 variables
in total. Require a binary exclusion between every two rows in each
column. The first m + 1 rows cannot all choose distinct columns. Build a
RUP proof in subset order. For each k-column subset, the first k + 1
rows must have a choice outside the subset. Assuming that none of the
first k rows escapes, using any one column for the next row contradicts
the previously proved result for the other k - 1 columns. Learn each such
exclusion and then the escape clause. The full subset yields the empty
clause. Zero search counters on this path mean the proof preceded any
decisions. The checker has no knowledge of the counting argument.

Reproduce individual workloads including compiler startup with

```sh
python3 -B examples/programs/clausefall/benchmark.py interpreter
python3 -B examples/programs/clausefall/benchmark.py native
```

The gate includes eight pigeons into seven holes, the six-into-five
case with an exclusion removed, and 640 uniform random signed triples
over 150 variables. Use Python 3.11. Seed 422105 was chosen for a short
satisfiable run after sampling seeds in batches of 20 from 422031.
It is a regression fixture, unsuitable for estimating average search cost.
The final 9×9 grid has the most blanks of the supplied 9×9 cases.
For a larger UNSAT stress case use --seed 422030. The interpreter
exceeded five minutes on that seed. Both engines can take several
minutes on the cumulative check.

## Compiler checks

Stage 12 checks each source under mistakes against a diagnostic code
and source location, then runs its _ok twin. The twins clone a clause
before arena growth, split watch storage into disjoint halves, move a
budget into a policy, transfer model ownership beyond the solver scope,
and copy a model before moving the solver into a paired call. Only the
thread twin requests a width grant (threads=2).

## Parallel search

Use @portfolio on the options line and grant a width of four.

```sh
{ echo '@portfolio'; cat examples/programs/clausefall/fixtures/pigeon4.cnf; } |
  "$VALVALIA_COMPILER" run examples/programs/clausefall/main.vva --engine native --grant input --grant out --grant threads=4
```

Four independent searches use seeds 0 through 3. Seed zero follows the
ordinary search, the others vary initial heap scores. Odd seeds reverse
the selected initial polarity. Nested paired calls advance all four
by a propagation pass and a conflict or decision. The first round
with an answer wins. Ties go to the lower seed. Only the winning
search returns its proof or model for checking.

[Paired calls](../../../docs/language.md#paired-calls) cannot observe
scheduling or share mutable state. The parent writes the winner flag
after the join and shares it read-only for collection. Workers cannot
cancel their siblings mid-round. The parent also evaluates the boxed
policies, since paired calls cannot invoke erased interfaces. The width
is a ceiling. Sequential scheduling produces the same answer. The
portfolio uses up to four copies of the search data and may do more
work than a single search.

The final check compares verdicts on the entire input batch, validates
both sets of proofs and models, and checks that the winning search on
the small pigeonhole instance differs from the ordinary search.
