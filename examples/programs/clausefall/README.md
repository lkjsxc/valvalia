# Clause Fall

Set VALVALIA_COMPILER to the valvalia executable. From the repository root run

```sh
"$VALVALIA_COMPILER" run examples/programs/clausefall/main.vva --engine native --grant input --grant out < examples/programs/clausefall/fixtures/pigeon4.cnf
python3 -B examples/programs/clausefall/check.py interpreter --through 10
python3 -B examples/programs/clausefall/check.py native --through 10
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

Only stdin and stdout are used. Split one record on pipes. For SAT, check
each clause against the signed model before the first pipe. For each
zero-terminated clause after the second pipe, assume its negation and apply
unit propagation to the original formula plus all earlier steps. A conflict
licenses the new clause. Keep old steps during checking even when the solver
has discarded them. The last step of an UNSAT proof has no literals, so
the conflict follows without assumptions. The valvalia verifier uses
occurrence lists and a separate queue. The Python oracle searches the
clause sets for the next unit. INVALID PROOF means the internal check failed.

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
