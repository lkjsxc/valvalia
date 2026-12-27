# Offer Check

Compare two offline dispatch tables under one deterministic retry policy.
Each attempt draws a fresh independent uniform row, with replacement. Repeated
rows have separate weight. A policy observes a miss or a label. Only accepting
reveals the worker and ends the run. All data here is synthetic.

From the repository root, set `VALVALIA_COMPILER` to the valvalia executable.
The only grants are standard input, standard output and a scheduling width.
The [demo](demo.txt) accepts only fast offers.

```sh
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run examples/programs/offercheck/main.vva \
  --engine interpreter --grant input --grant out --grant threads=1 \
  < examples/programs/offercheck/demo.txt
```

For the demo, workers A, B and C each win 8 sequences on the first attempt
and 5 on the second on the left. Swapping labels on rows 2 and 4
(zero-based) changes the right totals to 26, 13 and 0. Both sides have 25 failures out of 64.
The right table's first unequal subset is `fast`.

## Input

Send up to 65,536 UTF-8 bytes per batch. Each nonblank line is a separate
comparison. Split sections with `|` and fields within sections with ASCII
whitespace. The [adaptive example](adaptive.txt) starts by declining slow
offers. A miss changes the state to accept either speed.

```text
3 L 2 0 | Ada Bo | slow fast | - slow:Ada fast:Bo | slow:Bo - fast:Ada | 1 D0 A0 | 1 A1 A1
```

1. The header gives attempts (1–6), table to search (`L` or `R`), state
   count (1–8) and zero-based initial state. Use unsigned decimal numbers.
2. Declare 2–4 worker names in report order.
3. Declare 1–4 visible labels in tie-breaking order. Each list has distinct
   names of 1–24 ASCII letters, digits or underscores.
4. Give 2–16 rows for the left table. Each token is `-` for a miss or
   `label:worker` using the two declarations.
5. Give the same number of rows for the right table.
6. Supply one section per state in order starting at zero. First give the
   next state on a miss. Then give one action per declared label, in order.
   `D1` declines and moves to state 1. `A0` accepts and stops. Every target
   must exist, even the unused target on acceptance and those in unreachable
   states. Each section must be complete.

## Output and scope

Each comparison ends with a line containing only `.`. A rejected line gives
`error KIND` and the next comparison can still run. Batch errors are `Read`,
`Limit`, `Encoding` and `Empty`. [Invalid cases](invalid.txt) pair each
expected reason with its input.

- `table SIDE DENOMINATOR FAILURES` begins a block. Each
  `worker NAME TOTAL FIRST SECOND ...` gives first successes per attempt.
- `equal true` means the complete worker-by-attempt matrices and failure
  counts agree under the supplied policy. The two denominators are equal by
  construction.
- `subset SIDE LABEL ...` gives the smallest nonempty fixed set whose
  accept-only policy produces unequal worker totals on the selected table.
  Ties use lexicographic order of declaration indices. Block `S` gives its
  counts. `none SIDE` means no such subset exists among the at most 15
  candidates. The search excludes adaptive policies.

[Counting](count.vva) groups surviving prefixes by state. At attempt k of d
(numbered from 1), each success represents `rows^(d-k)` completions. After
d attempts the live counts sum to failures. Count addition and multiplication
are checked in u64 and report `Overflow` on failure. The largest denominator
is 16^6 = 16,777,216. Both tables share an immutable policy in `par`. The
[fixed subset search](search.vva) uses a separate one-state policy.

The [linear offer](dispatch.vva) owns a boxed worker index. Accept extracts it
and decline discards it explicitly. The compiler checks settlement on normal
exits. Ordinary Rust or C allows an ignored value. This obligation alone
says nothing about probability. Counts assume the stated draw law and public
observations and give no evidence about live routing or side channels.

## Reproduction

```sh
nice -n 19 ionice -c 3 python3 -B examples/programs/offercheck/check.py interpreter
nice -n 19 ionice -c 3 python3 -B examples/programs/offercheck/check.py native
```

[check.py](check.py) enumerates complete draw products and every nonempty
subset for small cases, including [six draws on two rows](cases.txt).
It checks the largest denominator by a closed form. It batches cases at
width 1 and repeats the demo at width 2. Scratch copies under `target/`
must expose 6 wins per worker and 43 of 64 outcomes when suffixes are
ignored, and `E_OBLIGATION` when a decline leaves an offer pending.
