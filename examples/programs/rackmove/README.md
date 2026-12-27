# Rack Move

Six shards start on `AAABBC`. In shard order their allowed hosts are
`AC AB AC BC BC C`. Put two shards on each host. Each shard whose final
host changes costs its size once. Choose the alphabetically first assignment
among plans with the lowest total MiB. This computes a final placement only.

From the repository root with a built valvalia compiler, run

```sh
export VALVALIA_COMPILER="${VALVALIA_COMPILER:-target/valvalia}"
printf '9 1 7 2 5 4\n5 5 5 5 5 5\n9 1 7 2 2 4\n' |
  "$VALVALIA_COMPILER" run examples/programs/rackmove/main.vva \
    --engine interpreter --grant input --grant out --grant threads=1
```

```text
ABACBC 3
AACBBC 5
ABABCC 3
```

The first plan moves shards 1 and 3 (numbered from zero) for 1 + 2 MiB.
The cheapest single move would cost 7 MiB. In the last case `ABABCC` and
`ABACBC` both cost 3 MiB, so the fourth letter decides.

Supply a UTF-8 batch on standard input, one case per line with six
whitespace-separated decimal sizes from 1 to 999 MiB. A malformed line
prints `invalid` and processing continues. The program reads the batch into
memory and writes one result per line.

## What the check covers

The two [paired calls](../../../docs/language.md#paired-calls) share a
read-only loan of the sizes. One fixes shard 0 on A and the other on C.
Each prices the balanced placements among its 16 possibilities. The caller
joins the lists and compares (cost, assignment). Only the caller reads or
writes. The `audit` entry prints the four feasible plans before each winner.

```sh
python3 examples/programs/rackmove/check.py interpreter
python3 examples/programs/rackmove/check.py native
```

For each engine at thread widths 1 and 2, Python filters all 729 host strings
independently and checks the complete assignments and costs. The six
[fixtures](cases.txt) include both kinds of tie and a win for each plan.
Another 243 cases vary the five movable shards over 1, 2 and 999 MiB.
The check also covers seven invalid lines and requires a temporary version
that minimizes move count first to print `AACBBC 7` for the first case.

Two isolated workers must fail with `E_AUTHORITY`. One
[passes output to a worker](worker-output.vva) that writes through a helper.
The other [calls a helper with declared output authority](worker-authority.vva)
without passing a capability. The compiler checks the loans and authority.
The oracle checks optimality for the tested inputs. Thread width limits
concurrency and does not guarantee that two workers ran simultaneously.
