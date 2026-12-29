# Rollback Duel

From the repository root, set `VALVALIA_COMPILER` to the absolute path of a
valvalia binary with its accompanying `library` directory. Put rustc on PATH.

```sh
python3 -B examples/programs/rollbackduel/check.py interpreter --through 1
python3 -B examples/programs/rollbackduel/check.py native --through 1
```

The arena table prints the resulting A and B cells for every initial
0 ≤ A < B ≤ 6 and both actions, nested in A cell, B cell, A action, B action
order. Actions are idle, left, right, hit and guard. Movement stops at the
edges. Meeting and crossing cancel both moves.
