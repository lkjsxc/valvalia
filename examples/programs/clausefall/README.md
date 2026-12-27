# Clause Fall

Set VALVALIA_COMPILER to the valvalia executable. From the repository root run

```sh
"$VALVALIA_COMPILER" run examples/programs/clausefall/main.vva --engine native --grant input --grant out < examples/programs/clausefall/fixtures/pigeon4.cnf
python3 -B examples/programs/clausefall/check.py interpreter --through 6
python3 -B examples/programs/clausefall/check.py native --through 6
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
