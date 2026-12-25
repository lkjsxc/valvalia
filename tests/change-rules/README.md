# Finite change rules

The [history repair](history/README.md) checks entry effects, writer replies,
verifier tips and recovery across two real source trees. It runs in the gate.

## Workdays across a planner join

The [test library](rules.vva) asks whether each edit still adds the promised
workdays after the other edit. The [client](planner/main.vva) schedules one
Friday task and reads `Slot.workdays` after validating the project and
verifying the plan. Adding one workday can move a finish date by three days.

Run the focused pilot from the repository root on Linux x86-64 with Python 3,
a built compiler and the [history example's](../../examples/history/join.md#binding-guard)
confined compiler launch support.

```sh
python3 tests/change-rules/pilot.py target/valvalia --jobs 4
```

The [runner](pilot.py) uses private temporary directories under `target` and
`--no-store`. It copies the [planner](../../examples/schedule_units/planner.vva)
and its dependencies and wraps only the call to `effort_days` before
`finish_day`. Both helpers start as identities in O. A changes review, B
changes training, and J applies training to A. The helpers take i64 for
the binding guard. The client checks the conversions to and from usize.

### Four comparisons

1. Native history runs `put`, `submit`, `join_guarded_v1` and `verify`.
   The request lists `adjusted`, `main`, `observe`, `planner::schedule` and
   `schedules_from_friday`, the callers reached by both edits.
   Its interpreter gate runs the candidate tests. Both engines also run the
   two source tests on each tree. The fixed examples give independent
   expected O, A, B and J totals for (effort, capacity) pairs (1, 1) and (5, 4).
2. The O to J [change note](../../docs/structure.md#change-notes) must name
   only the two edits and mark the scheduler and observer affected. It
   leaves their returned values open.
3. Parameterised tests require A = O + review, B = O + training, and
   J = O + review + training.
4. The [checked client](check.vva) applies the review rule on O→A and B→J
   and the training rule on O→B and A→J. Both endpoints must return.
   The two exhaustive comparisons agree by substitution for these additions.
   The library also names each failed edge.

Every input byte indexes one of 32 efforts × 8 capacities, in that order.
The probe prints the input before scheduling. Only a located division trap
at the training helper counts as the seeded trap. The runner resumes with
the next input. The library holds a join if any stream lacks the exact
ordered domain. The pilot omits (32, 1) in a fresh run of each corner in
turn for the valid `d + 2` case. The hold belongs to the comparison.
History runs separately as a baseline and can write the disposable join.

### Results

Both `d + 2` and `2 + d` passed on both engines with both review settings.
The guard, examples and change note passed even on the two faulty bodies.
Both exhaustive comparisons found every failure below on each engine.
All 16 incomplete comparisons per exhaustive policy held.

| Review | Training on d | Effort, capacity | Expected J | Observed J |
| ---: | --- | --- | ---: | --- |
| 1 | `d + 2 - d / 33` | 32, 1 | 35 | 34 |
| 1 | `d + 2 + 0 / (33 - d)` | 32, 1 | 35 | R0002 |
| 2 | subtraction | 31, 1 | 35 | 34 |
| 2 | subtraction | 32, 1 | 36 | 35 |
| 2 | division | 31, 1 | 35 | R0002 |

Compare [first](first.json) and [repeat](repeat.json). One timed edit
per section ran from displaying the old section through saving its replacement,
including agent and tool latency. The shared review body cost one line
(3.26 s). The fixed examples cost two lines (3.53 s), the parameterised
tests one line (2.49 s) and the four rules one line (3.02 s). The source
tests and note policy needed no edit. Training stayed at two days.
These single trials measure author work, excluding execution and initial
setup. They cannot establish a speed advantage.

Keep these rules in a test library. The equal repeat edit counts cover
one scalar observation on this finite domain. They say nothing about
larger efforts, other plan fields or the cost of observing stateful callers.
