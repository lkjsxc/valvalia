# Clause Fall

Set VALVALIA_COMPILER to the valvalia executable. From the repository root run

```sh
"$VALVALIA_COMPILER" run examples/programs/clausefall/main.vva --engine native --grant input --grant out < examples/programs/clausefall/fixtures/pigeon4.cnf
python3 -B examples/programs/clausefall/check.py interpreter --through 1
python3 -B examples/programs/clausefall/check.py native --through 1
```

Supply UTF-8 DIMACS CNF on stdin, optionally separating problems with %.
At most 4096 variables and 100000 clauses per problem. Each result line
is SAT with one signed literal per variable in order, UNSAT, or ERROR.
